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
        if "tools" in request:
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
        self.assertEqual(gateway.report(2), 12)
        self.tamper(gateway.db)
        with self.assertRaises(ValueError):
            gateway.report(2)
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

    def test_support_receipts(self):
        import support_meter as support
        cfg = support.plan(self.route, self.route, 200000, 200000, 200000)
        meter = support.Meter(self.root, "demo", cfg)
        for role in ("simulator", "grader"):
            meter.send(1, role, [dict(role="user", content="private fixture")])
        self.assertEqual(meter.report(1), {"simulator": 3, "grader": 3})
        self.assertNotIn("private fixture", json.dumps(meter.db.results()))
        with self.assertRaises(ValueError):
            meter.report(2)
        with self.assertRaises(FileExistsError):
            support.Meter(self.root, "demo", cfg)

    def test_support_interruption(self):
        import support_meter as support
        cfg = support.plan(self.route, self.route, 200000, 200000, 200000)
        meter = support.Meter(self.root, "demo", cfg)
        self.post.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            meter.send(1, "simulator", [dict(role="user", content="x")])
        with self.assertRaises(m.BudgetPause):
            meter.send(2, "grader", [dict(role="user", content="y")])
        with self.assertRaises(m.BudgetPause):
            meter.report(1)
        self.post.assert_called_once()
        self.assertGreater(meter.db.summary()["reserved"], 0)

    @patch('runner.environment', return_value={})
    @patch('runner.subprocess.check_output', side_effect=[__import__("runner").PIN, ""] * 3)
    def test_support_freeze(self, git, env):
        import runner
        import support_meter as support
        binary = Path(os.environ["TRIAL_BINARY"])
        cfg = dict(model=self.card["id"], upstream_commit=runner.PIN, seed=3,
                   user_model=self.card["id"], read_only_tools=["lookup"], prompt="fixed",
                   retrieval_config="bm25", binary_sha256=runner.digest(binary),
                   endpoint=m.openrouter.BASE + "/responses", actor_meter=self.plan,
                   support_meter=support.plan(self.route, self.route, 200000, 200000, 200000),
                   remaining_microusd=900000)
        runner.preflight(cfg, binary, self.root)
        for change in [dict(remaining_microusd=899999), dict(user_model="other"),
                       dict(retrieval_config="unmetered")]:
            with self.assertRaises(ValueError):
                runner.preflight(dict(cfg, **change), binary, self.root)
        cfg["support_meter"]["simulator"]["models"][0]["provider"] = "other"
        with self.assertRaises(ValueError):
            runner.preflight(cfg, binary, self.root)

    def test_support_missing_role_and_closed_meter(self):
        import support_meter as support
        reserve = m.paid.reservation(self.card, self.plan["max_output_tokens"])
        cfg = support.plan(self.route, self.route, reserve * 2, reserve * 2, reserve * 2)
        meter = support.Meter(self.root, "demo", cfg)
        message = [dict(role="user", content="x")]
        meter.send(1, "simulator", message)
        with self.assertRaises(ValueError):
            meter.report(1)
        meter.send(1, "grader", message)
        self.assertEqual(meter.report(1), {"simulator": 3, "grader": 3})
        with self.assertRaises(m.BudgetPause):
            meter.send(2, "simulator", message)
        self.assertEqual(self.post.call_count, 2)

    def tamper(self, db):
        # Both trial costs change. The total for each role stays constant.
        with db._transaction(write=True) as conn:
            conn.execute("""UPDATE calls SET actual=actual+CASE trial WHEN '1' THEN 1 ELSE -1 END
                            WHERE amount>0 AND role!='grader'""")

    def test_support_slot_drift(self):
        import support_meter as support
        cfg = support.plan(self.route, self.route, 200000, 200000, 200000)
        meter = support.Meter(self.root, "demo", cfg)
        for trial in (1, 2):
            for role in support.ROLES:
                meter.send(trial, role, [dict(role="user", content="fixture")])
        self.assertEqual(meter.report(2), {"simulator": 6, "grader": 6})
        self.tamper(meter.db)
        with self.assertRaises(ValueError):
            meter.report(2)
