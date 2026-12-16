"""Run the same Go agent against a credential-free, loopback Responses server."""

import http.client
import ipaddress
import json
import os
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

import grpc

from bridge import _channel, _clients
from grounding import observe
from models import SETTINGS


def _loopback(endpoint):
    url = urlsplit(endpoint)
    host = ipaddress.ip_address(url.hostname or "")
    if (not host.is_loopback or "%" in str(host) or not url.port
            or endpoint != f"http://{url.netloc}/v1/responses" or url.username is not None
            or url.netloc != (f"[{host}]:{url.port}" if host.version == 6 else f"{host}:{url.port}")):
        raise ValueError("Expected a loopback HTTP IP:port with path /v1/responses")
    return str(host), url.port


@contextmanager
def agent(root: Path, endpoint: str, model: str, corpus: Path, prompt: str, *, meter=None, search_limit=None):
    """Each call to ask starts a fresh gRPC conversation. No inherited model credentials."""
    host, port = _loopback(endpoint) if meter is None else (None, None)
    root = root.resolve()
    limits = []
    with tempfile.TemporaryDirectory() as tmp, observe(host, port, meter, limits=limits) as (relay, history):
        request, stub, _ = _clients(root, tmp)
        binary = Path(tmp) / "harness-server"
        build = {k: os.environ[k] for k in ("PATH", "HOME", "GOCACHE", "GOPATH", "GOMODCACHE")
                 if k in os.environ}
        subprocess.run(["go", "build", "-mod=readonly", "-o", binary, "./cmd/harness"],
                       cwd=root / "core", check=True, timeout=180,
                       env={**build, "GOPROXY": "off", "GOTOOLCHAIN": "local"})
        env = {
            "HARNESS_LISTEN": "127.0.0.1:0",
            "HARNESS_ENDPOINT": relay,
            "HARNESS_MODEL": model,
            "HARNESS_INSTRUCTIONS": prompt,
            "HARNESS_KNOWLEDGE_FILE": str(corpus.resolve()),
            "HARNESS_RETRIEVAL_MODE": "bm25",
            "HARNESS_MAX_ITERATIONS": str(SETTINGS["max_iterations"]),
            "HARNESS_MAX_TOOL_CALLS": str(SETTINGS["max_tool_calls"]),
            "HARNESS_MAX_OUTPUT_TOKENS": str(meter.maximum if meter else SETTINGS["max_output_tokens"]),
            "HARNESS_TIMEOUT": str(SETTINGS["timeout_seconds"]) + "s",
        }
        with _channel(binary, env) as channel:
            client = stub(channel)

            conversation_id = ""

            def ask(query: str, *, followup=False) -> dict:
                nonlocal conversation_id
                if not followup:
                    conversation_id = ""
                elif not conversation_id:
                    raise ValueError("Missing conversation for follow-up")
                history.clear()
                limits.clear()
                start = time.perf_counter()
                answer, reason, usage = "", "", None
                try:
                    response = client.Step(request(message=query, conversation_id=conversation_id),
                                           timeout=SETTINGS["timeout_seconds"])
                    conversation_id = response.conversation_id
                    if response.HasField("usage") and not response.usage.incomplete:
                        usage = response.usage
                    if response.HasField("answer"):
                        answer = response.answer
                    elif response.HasField("stop"):
                        reason = response.stop.reason
                    else:
                        reason = "unexpected_outcome"
                except grpc.RpcError as err:
                    reason = "rpc_" + err.code().name.lower()
                if not reason and any(k != (search_limit or SETTINGS["search_limit"]) for k in limits):
                    reason = "invalid_tool"
                return {"answer": answer, "stop": reason, "searches": list(history),
                        "search_limits": list(limits),
                        "input_tokens": usage.input_tokens if usage else None,
                        "output_tokens": usage.output_tokens if usage else None,
                        "latency_ms": (time.perf_counter() - start) * 1000}

            yield ask


def reflect(endpoint: str, model: str, request: str) -> str:
    """One direct HTTP request. No proxies, credentials, tool calls or redirects."""
    host, port = _loopback(endpoint)
    data = json.dumps({"model": model, "input": [{"role": "user", "content": request}],
                       "store": False, "max_output_tokens": 128, "temperature": 0}).encode()
    limit = 1 << 20
    if len(data) > limit:
        raise ValueError("Reflection request exceeds 1 MiB")
    client = http.client.HTTPConnection(host, port, timeout=SETTINGS["timeout_seconds"])
    try:
        client.request("POST", "/v1/responses", data, {"Content-Type": "application/json"})
        with client.getresponse() as response:
            if response.status != 200:
                raise RuntimeError(f"Reflection HTTP status {response.status}")
            raw = response.read(limit + 1)
        if len(raw) > limit:
            raise RuntimeError("Reflection response exceeds 1 MiB")
        body = json.loads(raw)
        item, = body["output"]
        if (body.get("status", "completed") != "completed" or body.get("error")
                or item["type"] != "message" or item["role"] != "assistant"
                or any(part["type"] != "output_text" for part in item["content"])):
            raise ValueError
        text = "".join(part["text"] for part in item["content"]).strip()
        if not text:
            raise ValueError
        return text
    except (KeyError, TypeError, ValueError, AttributeError, OSError, http.client.HTTPException):
        raise RuntimeError("Local reflection failed") from None
    finally:
        client.close()
