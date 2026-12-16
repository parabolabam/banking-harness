"""Observe Responses replay in a single serial local experiment worker."""
import http.client
import json
import re
import secrets
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer


def searches(items):
    """Keep only ranked IDs paired to actual calls. Ignore message content."""
    calls, history = set(), []
    for item in items:
        if item.get("type") == "function_call" and item["name"] == "search_knowledge":
            calls.add(item["call_id"])
        elif item.get("type") == "function_call_output":
            if item["call_id"] not in calls:
                raise ValueError("Unmatched result")
            calls.remove(item["call_id"])
            hits = json.loads(item["output"])
            if not isinstance(hits, list):
                raise ValueError("Invalid search result")
            history.append([hit["id"] for hit in hits])
    if calls:
        raise ValueError("Incomplete replay")
    return history


def requested_limits(items):
    limits = []
    for item in items:
        if item.get("type") != "function_call" or item.get("name") != "search_knowledge":
            continue
        try:
            value = json.loads(item["arguments"]).get("limit")
        except (AttributeError, KeyError, ValueError, TypeError):
            value = None
        limits.append(value if type(value) is int else None)
    return limits


def raw(answer):
    return bool(re.search(r'</?tool_(?:response|call)|"(?:id|lexical_rank|dense_rank)"\s*:', answer, re.I))


def check(answer, relevant, history):
    if not history or len(history) != 1 or raw(answer):
        return False
    cited = set(re.findall(r"\[([^\[\]]+)\]", answer))
    return bool(cited) and cited == set(relevant) and cited <= set(history[0])


@contextmanager
def observe(host, port, forward=None, *, limits=None):
    """Use a private path for the metered callback. Never forward client headers."""
    path = ("/" + secrets.token_hex(24) if forward else "") + "/v1/responses"
    history = []
    limit = 4 << 20

    class Relay(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            client = None
            try:
                size = int(self.headers.get("Content-Length", "-1"))
                if self.path != path or not 0 < size <= limit:
                    self.send_error(400)
                    return
                body = self.rfile.read(size)
                request = json.loads(body)
                items = request["input"]
                start = max((i for i, item in enumerate(items) if item.get("role") == "user"), default=0)
                history[:] = searches(items[start:])
                if limits is not None:
                    limits[:] = requested_limits(items[start:])
                if forward:
                    data = forward(request)
                else:
                    client = http.client.HTTPConnection(host, port, timeout=85)
                    client.request("POST", self.path, body, {"Content-Type": "application/json"})
                    with client.getresponse() as response:
                        data = response.read(limit + 1)
                        if response.status != 200 or len(data) > limit:
                            self.send_error(502)
                            return
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
                self.send_error(502)
            finally:
                if client:
                    client.close()

    with HTTPServer(("127.0.0.1", 0), Relay) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}{path}", history
        finally:
            server.shutdown()
            worker.join(timeout=5)
