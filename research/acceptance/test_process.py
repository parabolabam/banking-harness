"""Exercise the real gRPC, process and HTTP boundaries with independent data."""
import json
import os
from pathlib import Path
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import patch

from harness.v1 import agent_pb2 as pb, agent_pb2_grpc as client
from adapter import Bridge
from runner import agent_service


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.inputs.append(payload["input"])
        if len(payload["input"]) == 2:
            item = dict(type="function_call", name="lookup", call_id="a", arguments="{}")
        else:
            item = dict(type="message", role="assistant",
                        content=[dict(type="output_text", text=json.dumps(dict(message="done")))])
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(dict(output=[item], usage=dict(
            input_tokens=8, output_tokens=2))).encode())


class ProcessTest(unittest.TestCase):
    @patch.dict(os.environ, {}, clear=True)
    def exercise(self, binary):
        tool = Obj(openai_schema=dict(type="function", function=dict(
            name="lookup", description="Read", parameters=dict(type="object"))))
        with HTTPServer(("127.0.0.1", 0), Fixture) as server:
            server.inputs = []
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            endpoint = f"http://127.0.0.1:{server.server_port}/v1/responses"
            ids = set()
            try:
                with agent_service(binary, endpoint, "fixture", "fixed", client, ["lookup"]) as start:
                    for question in ("alpha", "beta"):
                        bridge = Bridge([tool], "policy", start, pb)
                        state = bridge.begin([Obj(role="assistant", content="hey", tool_calls=None)])
                        call, state = bridge.step(Obj(role="user", content=question, tool_calls=None), state)
                        self.assertEqual(call["tool_calls"][0]["id"], "a")
                        answer, state = bridge.step(Obj(role="tool", requestor="assistant",
                                                       id="a", content="example", error=False), state)
                        ids.add(state.conversation)
                        self.assertEqual(answer["content"], "done")
                        self.assertEqual(answer["usage"]["prompt_tokens"], 8)
                        self.assertEqual(server.inputs[-1][-1]["output"], "example")
                        self.assertEqual([x["content"] for x in server.inputs[-2]], ["hey", question])
                    self.assertEqual(len(ids), 2)
            finally:
                server.shutdown()
                worker.join(timeout=5)

    @unittest.skipUnless(os.getenv("TRIAL_BINARY"), "build trial.go and set TRIAL_BINARY")
    def test_isolation(self):
        self.exercise(Path(os.environ["TRIAL_BINARY"]).resolve())
