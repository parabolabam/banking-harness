"""Black-box comparison via the running Go service, without live inference."""

import json
import os
import selectors
import statistics
import subprocess
import sys
import tempfile
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import grpc
from grpc_tools import protoc

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]


def score(ranked, relevant):
    gold = set(relevant)
    if not gold or len(ranked) != len(set(ranked)):
        raise ValueError("Empty labels or duplicate results")
    hit = int(bool(gold.intersection(ranked[:1])))
    recall = len(gold.intersection(ranked[:3])) / len(gold)
    rr = next((1 / i for i, doc in enumerate(ranked[:5], 1) if doc in gold), 0)
    return hit, recall, rr


class Fixture(BaseHTTPRequestHandler):
    """Replay local embeddings and force a single identical search per question."""

    def log_message(self, *_):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/v1/embeddings":
            payload = {"data": [
                {"index": i, "embedding": self.server.vectors[text]}
                for i, text in enumerate(body["input"])
            ]}
        elif self.path == "/v1/responses":
            item = body["input"][-1]
            if item.get("type") == "function_call_output":
                if item["call_id"] != "search":
                    raise ValueError("Mismatched call")
                output = {"type": "message", "role": "assistant", "content": [
                    {"type": "output_text", "text": json.dumps(dict(message=item["output"]))}
                ]}
            else:
                if [tool["name"] for tool in body["tools"]] != ["search_knowledge"]:
                    raise ValueError("Expected the registered search tool")
                output = {"type": "function_call", "name": "search_knowledge",
                          "call_id": "search", "arguments": json.dumps(
                              {"query": item["content"], "limit": 5})}
            payload = {"output": [output]}
        else:
            self.send_error(404)
            return
        data = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@contextmanager
def harness(binary, endpoint, mode, sessions):
    # Do not inherit credentials, live URLs or instructions.
    env = {k: v for k, v in os.environ.items() if not k.startswith("HARNESS_")}
    env.update(HARNESS_MAX_SESSIONS=str(sessions), HARNESS_MODEL="scripted", HARNESS_ENDPOINT=endpoint + "/responses",
               HARNESS_LISTEN="127.0.0.1:0", HARNESS_RETRIEVAL_MODE=mode,
               HARNESS_EMBEDDING_MODEL="local", HARNESS_EMBEDDING_ENDPOINT=endpoint + "/embeddings",
               HARNESS_KNOWLEDGE_FILE=str(ROOT / "plata.json"))
    with subprocess.Popen([binary], env=env, stderr=subprocess.PIPE, text=True) as proc:
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(proc.stderr, selectors.EVENT_READ)
                if not selector.select(40):
                    raise TimeoutError("Harness startup timed out")
            line = proc.stderr.readline().strip()
            address = line.partition("gRPC listening on ")[2]
            if not address.startswith("127.0.0.1:"):
                raise RuntimeError(f"Unexpected startup response: {line}")
            with grpc.insecure_channel(address) as channel:
                grpc.channel_ready_future(channel).result(timeout=5)
                yield channel
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()


def compare(binary, endpoint, queries):
    from harness.v1.agent_pb2 import StepRequest
    from harness.v1.agent_pb2_grpc import AgentStub

    sources = {d["id"]: d["url"] for d in json.loads((ROOT / "plata.json").read_text())}
    if not queries or len({q["query"] for q in queries}) != len(queries):
        raise ValueError("Need unique queries")
    results = {}
    for mode in ("bm25", "dense", "hybrid"):
        rows = []
        with harness(binary, endpoint, mode, len(queries)) as channel:
            client = AgentStub(channel)
            for example in queries:
                query, gold = example["query"], example["relevant"]
                if not set(gold).issubset(sources):
                    raise ValueError(f"Unknown label: {gold}")
                response = client.Step(StepRequest(message=query), timeout=10)
                if response.WhichOneof("outcome") != "answer":
                    raise RuntimeError(f"Search failed: {response.stop.reason}")
                hits = json.loads(response.answer)
                if len(hits) > 5 or any(sources[h["id"]] != h["url"] for h in hits):
                    raise ValueError("Invalid search results")
                ranked = [h["id"] for h in hits]
                rows.append({"ranked": ranked, "scores": score(ranked, gold)})
        metrics = [round(statistics.mean(column), 6) for column in zip(*(r["scores"] for r in rows))]
        print(mode, "Hit@1, Recall@3, MRR@5", metrics)
        results[mode] = {"hit_at_1": metrics[0], "recall_at_3": metrics[1],
                         "mrr_at_5": metrics[2], "ranked": {q["query"]: r["ranked"] for q, r in zip(queries, rows)}}
    return results


def run(vectors):
    with tempfile.TemporaryDirectory() as tmp, HTTPServer(("127.0.0.1", 0), Fixture) as server:
        server.vectors = json.loads(vectors.read_text())
        proto = REPO / "protocols"
        if protoc.main(["protoc", f"-I{proto}", f"--python_out={tmp}",
                        f"--grpc_python_out={tmp}", str(proto / "harness/v1/agent.proto")]):
            raise RuntimeError("Client generation failed")
        sys.path.insert(0, tmp)
        binary = Path(tmp) / "harness-server"
        subprocess.run(["go", "build", "-mod=readonly", "-o", binary, "./cmd/harness"],
                       cwd=REPO / "core", check=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            queries = json.loads((ROOT / "queries.json").read_text())
            return compare(binary, f"http://127.0.0.1:{server.server_port}/v1", queries)
        finally:
            server.shutdown()


if __name__ == "__main__":
    metrics = run(Path(sys.argv[1]))
    Path(sys.argv[2]).write_text(json.dumps(metrics, indent=2) + "\n")
