"""A simulated transport exercises the real Go worker and a private billing ledger."""
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import patch

from harness.v1 import agent_pb2 as pb, agent_pb2_grpc as client
from adapter import Bridge
import actor_meter as m
from runner import agent_service


class MeterTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.route = "openai/gpt-6-luna@high:openai"
        self.plan = m.plan(self.route, 500000, 100000)
        self.card = self.plan["models"][0]
        self.tool = Obj(openai_schema=dict(type="function", function=dict(
            name="lookup", description="Read", parameters=dict(type="object"))))
        self.price = self.enterContext(patch.object(m.openrouter, "check_prices"))
        self.post = self.enterContext(patch.object(m.openrouter, "post"))
        self.post.side_effect = self.reply

    def reply(self, body):
        request = json.loads(body)
        self.assertEqual(request["provider"]["only"], [self.card["tag"]])
        self.assertFalse(request["provider"]["allow_fallbacks"])
        self.assertEqual(request["reasoning"]["effort"], "high")
        self.assertTrue(request["text"]["format"]["strict"])
        self.assertEqual(request["max_output_tokens"], self.plan["max_output_tokens"])
        if len(request["input"]) == 1:
            item = dict(type="function_call", name="lookup", call_id="a", arguments="{}")
        else:
            self.assertEqual(request["input"][-1]["output"], "example")
            item = dict(type="message", role="assistant", content=[dict(type="output_text", text=json.dumps(dict(message="ok")))])
        return json.dumps(dict(model=self.card["id"], output=[item],
            usage=dict(input_tokens=10, output_tokens=3, cost=0.0000025),
            openrouter_metadata=dict(attempt=1, requested=self.card["id"], is_byok=False,
                endpoints=dict(available=[dict(selected=True, model=self.card["id"],
                                               provider=self.card["provider"])])))).encode()

    def test_dynamic_trials(self):
        binary = Path(os.environ["TRIAL_BINARY"])
        with m.relay(self.plan, self.root, "fixture", "fixed", ["lookup"]) as gateway:
            with agent_service(binary, gateway.url, self.card["id"], "fixed", client, ["lookup"]) as start:
                for text in ("first", "second"):
                    bridge = Bridge([self.tool], "policy", gateway.wrap(start), pb)
                    state = bridge.begin()
                    msg, next_state = bridge.step(Obj(role="user", content=text, tool_calls=None), state)
                    self.assertEqual(msg["tool_calls"][0]["id"], "a")
                    msg, _ = bridge.step(Obj(role="tool", requestor="assistant", id="a", content="example", error=False), next_state)
                    self.assertEqual(msg["content"], "ok")
        self.assertEqual(gateway.db.summary()["spent"], 12)
        self.assertEqual(len(gateway.db.results()), 2)
        self.assertNotIn("first", json.dumps(gateway.db.results()))
        with self.assertRaises(FileExistsError):
            with m.relay(self.plan, self.root, "fixture", "fixed", ["lookup"]):
                pass

    def test_drift_and_budget(self):
        for total, trial in [(True, 1), (1, 2), (1000, 0), (1000, 1000)]:
            with self.assertRaises(ValueError):
                m.plan(self.route, total, trial)
        self.plan["models"][0]["tag"] = "other"
        with self.assertRaises(ValueError):
            with m.relay(self.plan, self.root, "fixture", "fixed", ["lookup"]):
                pass
        self.post.assert_not_called()

    @patch('runner.environment', return_value={})
    @patch('runner.subprocess.check_output')
    def test_meter_is_mandatory_for_openrouter(self, git, env):
        import runner
        git.side_effect = [runner.PIN, ''] * 4
        binary = Path(os.environ['TRIAL_BINARY'])
        cfg = dict(model=self.card['id'], upstream_commit=runner.PIN, seed=3, user_model='user',
                   read_only_tools=['lookup'], prompt='fixed', retrieval_config='bm25',
                   binary_sha256=runner.digest(binary), endpoint=m.openrouter.BASE + '/responses')
        with self.assertRaises(ValueError):
            runner.preflight(cfg, binary, self.root)
        cfg['actor_meter'] = self.plan
        _, first = runner.preflight(cfg, binary, self.root)
        cfg['actor_meter'] = m.plan(self.route, 499999, 100000)
        _, second = runner.preflight(cfg, binary, self.root)
        self.assertNotEqual(first, second)
        with self.assertRaises(ValueError):
            runner.preflight(dict(cfg, model='other'), binary, self.root)

    def test_usage_ceiling(self):
        card = self.card
        call = dict(provider=card["provider"], tag=card["tag"], resolved_model=card["id"],
                    input_tokens=10, output_tokens=3, cost_usd="0.00000276")
        with self.assertRaises(ValueError):
            m.openrouter.billed(card, call, 4096)
