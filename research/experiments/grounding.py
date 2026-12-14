"""Observe Responses replay in a single serial local experiment worker."""
import http.client
import json
import re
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


def raw(answer):
    return bool(re.search(r'</?tool_(?:response|call)|"(?:id|lexical_rank|dense_rank)"\s*:', answer, re.I))


def check(answer, relevant, history):
    if not history or len(history) != 1 or raw(answer):
        return False
    cited = set(re.findall(r"\[([^\[\]]+)\]", answer))
    return bool(cited) and cited == set(relevant) and cited <= set(history[0])


@contextmanager
def observe(host, port):
    """Relay only to a prevalidated loopback server. No forwarding of headers."""
    history = []
    limit = 4 << 20

    class Relay(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            client = http.client.HTTPConnection(host, port, timeout=85)
            try:
                size = int(self.headers.get("Content-Length", "-1"))
                if self.path != "/v1/responses" or not 0 < size <= limit:
                    self.send_error(400)
                    return
                body = self.rfile.read(size)
                history[:] = searches(json.loads(body)["input"])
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
                client.close()

    with HTTPServer(("127.0.0.1", 0), Relay) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1/responses", history
        finally:
            server.shutdown()
            worker.join(timeout=5)
