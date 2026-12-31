"""Run the comparison end to end against a scripted local provider. No network."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from own_tasks import TUNE, tasks

HERE = Path(__file__).resolve().parent
PRICES = dict(input=1, cached_input=.5, output=2)
CASES = ["own_01", "own_07", "own_20"]


def user_actions(task):
    return [a for a in task["evaluation_criteria"]["actions"] if a["requestor"] == "user"]


class Provider(BaseHTTPRequestHandler):
    """The good agent follows the expected actions. The idle agent only talks."""
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def reply(self, body):
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        text = json.dumps(payload)
        if self.path.endswith("/v1/responses"):
            return self.agent(payload, text)
        self.client(payload)

    def agent(self, payload, text):
        self.server.efforts.add((payload["model"], payload.get("reasoning", {}).get("effort")))
        task = next(t for t in tasks(TUNE) if t["id"] in text)
        steps = [a for a in task["evaluation_criteria"]["actions"]
                 if a["requestor"] == "assistant"]
        done = sum(i.get("type") == "function_call_output" for i in payload["input"])
        if payload["model"] == "good" and done < len(steps):
            item = dict(type="function_call", call_id=f"c{done}", name=steps[done]["name"],
                        arguments=json.dumps(steps[done]["arguments"]))
        else:
            item = dict(type="message", role="assistant",
                        content=[dict(type="output_text", text="All done.")])
        self.reply(dict(output=[item], usage=dict(input_tokens=1000, output_tokens=10)))

    def client(self, payload):
        text = json.dumps(payload["messages"][0])
        task = next(t for t in tasks(TUNE)
                    if json.dumps(t["user_scenario"]["instructions"]["reason_for_call"])[1:-1] in text)
        talk = payload["messages"][1:]
        said = sum(m["role"] == "assistant" for m in talk)
        message = dict(role="assistant", content="###STOP###")
        todo = user_actions(task)
        if not said:
            message["content"] = f"Hello, this is about {task['id']}."
        elif todo and said == 1 and payload["model"].endswith("mock"):
            message = dict(role="assistant", content=None, tool_calls=[dict(
                id="u0", type="function", function=dict(
                    name=todo[0]["name"], arguments=json.dumps(todo[0]["arguments"])))])
        self.reply(dict(id="x", object="chat.completion", created=0, model="mock", choices=[dict(
            index=0, finish_reason="stop", message=message)],
            usage=dict(prompt_tokens=5, completion_tokens=5, total_tokens=10)))


@unittest.skipUnless(os.getenv("TRIAL_BINARY"), "build trial.go and set TRIAL_BINARY")
class CompareTest(unittest.TestCase):
    def test_ranks_candidates(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), Provider) as server, \
                tempfile.TemporaryDirectory() as tmp:
            server.efforts = set()
            threading.Thread(target=server.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{server.server_port}/v1"
            plan = json.loads((HERE / "probe.json").read_text())
            plan.update(endpoint=base + "/responses", candidates=dict(
                good=dict(prices=PRICES, reasoning_effort="high"), idle=dict(prices=PRICES)),
                        user_model="openai/mock", user_args=dict(api_base=base, api_key="x"),
                        tasks=CASES, max_concurrency=2)
            path, out = Path(tmp) / "plan.json", Path(tmp) / "out"
            path.write_text(json.dumps(plan))
            try:
                run = subprocess.run(
                    [sys.executable, str(HERE / "compare.py"), "--plan", str(path), "--binary",
                     os.environ["TRIAL_BINARY"], "--out", str(out), "--execute"],
                    env={k: v for k, v in os.environ.items() if k != "HARNESS_API_KEY"},
                    capture_output=True, text=True,
                    timeout=120)
            finally:
                server.shutdown()
            self.assertEqual(run.returncode, 0, run.stderr[-3000:])
            report = json.loads((out / "summary.json").read_text())
        self.assertEqual((report["good"]["solved"], report["good"]["broken"]), (3, 0), report)
        self.assertEqual((report["idle"]["solved"], report["idle"]["broken"]), (0, 0), report)
        self.assertEqual(server.efforts, {("good", "high"), ("idle", None)})
        self.assertGreater(report["good"]["agent_usd"], 0)
        self.assertGreater(report["good"]["user_usd"], 0)


if __name__ == "__main__":
    unittest.main()
