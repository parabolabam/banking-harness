"""Deterministic Hit@1 experiment through the Go service and one forced BM25 call."""

import json
import os
import selectors
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from http.server import HTTPServer
from pathlib import Path

import grpc
from grpc_tools import protoc


def _clients(root, tmp):
    proto = root / "protocols"
    if protoc.main(["protoc", f"-I{proto}", f"--python_out={tmp}",
                    f"--grpc_python_out={tmp}", str(proto / "harness/v1/agent.proto")]):
        raise RuntimeError("Failed to generate gRPC client")
    sys.path[:0] = [tmp, str(root)]
    try:
        from harness.v1.agent_pb2 import StepRequest
        from harness.v1.agent_pb2_grpc import AgentStub
        from research.retrieval.evaluate import Fixture
        return StepRequest, AgentStub, Fixture
    finally:
        del sys.path[:2]


@contextmanager
def _channel(binary, env):
    with subprocess.Popen([binary], env=env, stderr=subprocess.PIPE, text=True) as proc:
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(proc.stderr, selectors.EVENT_READ)
                if not selector.select(15):
                    raise TimeoutError("Harness startup timed out")
            address = proc.stderr.readline().strip().partition("gRPC listening on ")[2]
            if not address.startswith("127.0.0.1:"):
                raise RuntimeError("Failed to start local harness")
            with grpc.insecure_channel(address, options=[("grpc.enable_http_proxy", 0)]) as channel:
                grpc.channel_ready_future(channel).result(timeout=5)
                yield channel
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()


def _trial(step, case, sources):
    query, gold = case.get("query"), case.get("relevant")
    if (not isinstance(query, str) or not query.strip() or not isinstance(gold, list)
            or not gold or any(not isinstance(k, str) or k not in sources for k in gold)):
        return "invalid", {"reason": "invalid_case"}, []
    try:
        response = step(query)
    except grpc.RpcError:
        return "outage", {"reason": "rpc_error"}, []
    if response.WhichOneof("outcome") != "answer":
        return "outage", {"reason": "incomplete_step"}, []
    try:
        hits = json.loads(response.answer)
        if not isinstance(hits, list) or len(hits) > 5:
            raise ValueError
        ranked = [hit["id"] for hit in hits]
        if len(set(ranked)) != len(ranked) or any(sources[h["id"]] != h["url"] for h in hits):
            raise ValueError
    except (KeyError, ValueError, TypeError):
        return "invalid", {"reason": "invalid_hits"}, []
    top = ranked[0] if ranked else None
    return ("pass" if top in gold else "fail"), {"top_id": top}, [
        {"tool": "search_knowledge", "ranked": ranked}
    ]


@contextmanager
def offline(root: Path, cases: list[dict]):
    """Build once, then start a fresh conversation for each deterministic trial."""
    root = root.resolve()
    corpus = root / "research/retrieval/plata.json"
    sources = {doc["id"]: doc["url"] for doc in json.loads(corpus.read_text())}
    with tempfile.TemporaryDirectory() as tmp:
        request, stub, fixture = _clients(root, tmp)
        binary = Path(tmp) / "harness-server"
        build_env = {k: os.environ[k] for k in ("PATH", "HOME", "GOCACHE", "GOPATH", "GOMODCACHE")
                     if k in os.environ}
        subprocess.run(["go", "build", "-mod=readonly", "-o", binary, "./cmd/harness"],
                       cwd=root / "core", check=True, timeout=180,
                       env={**build_env, "GOPROXY": "off", "GOTOOLCHAIN": "local"})
        with HTTPServer(("127.0.0.1", 0), fixture) as server:
            # No inherited credentials, provider endpoints, tracing or instructions.
            env = {
                "HARNESS_LISTEN": "127.0.0.1:0",
                "HARNESS_ENDPOINT": f"http://127.0.0.1:{server.server_port}/v1/responses",
                "HARNESS_MODEL": "scripted",
                "HARNESS_KNOWLEDGE_FILE": str(corpus),
                "HARNESS_RETRIEVAL_MODE": "bm25",
                "HARNESS_MAX_SESSIONS": str(max(100, len(cases) * 4)),
                "HARNESS_MAX_TOOL_CALLS": "1",
                "HARNESS_MAX_ITERATIONS": "2",
            }
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with _channel(binary, env) as channel:
                    client = stub(channel)

                    def step(query):
                        return client.Step(request(message=query), timeout=10)

                    def run(case: dict, seed: int):
                        # BM25 and the forced model are deterministic for every seed.
                        start = time.perf_counter()
                        status, diagnostic, trajectory = _trial(step, case, sources)
                        return {"status": status, "cost": 0,
                                "latency_ms": (time.perf_counter() - start) * 1000,
                                "diagnostic": diagnostic, "trajectory": trajectory}

                    yield run
            finally:
                server.shutdown()
                thread.join()
