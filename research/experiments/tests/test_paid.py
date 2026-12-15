import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import run
from ledger import BudgetPause, Ledger


class PaidTests(unittest.TestCase):
    def setUp(self):
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("run.freeze", return_value={"fingerprint": "approved"}))
        self.enterContext(patch.dict(os.environ, OPENAI_API_KEY="fake-secret"))
        self.plan = run.build_plan("paid", 42)
        self.post = self.enterContext(patch("paid.post", side_effect=self.respond))
        self.db = lambda: Ledger(self.out / "ledger.sqlite", "approved", self.plan["config"]["limits"])

    def respond(self, body):
        assert self.db().summary()["reserved"] > 0
        req = json.loads(body)
        item = dict(type="message", role="assistant", content=[dict(type="output_text", text="hello")])
        if len(req["input"]) == 1:
            item = dict(type="function_call", name="search_knowledge", call_id="a",
                        arguments='{"query":"CLABE","limit":3}')
        usage = dict(input_tokens=100, output_tokens=10, input_tokens_details={"cached_tokens": 20})
        return json.dumps(dict(model=req["model"], service_tier="default", status="completed",
                               output=[item], usage=usage)).encode()

    def execute(self):
        return run.execute(self.plan, self.out, 1, approval="approved")

    def test_approval_and_continuation(self):
        self.assertEqual(len(self.plan["schedule"]), 72)
        with self.assertRaises(ValueError):
            run.execute(self.plan, self.out, 1, approval="stale")
        self.post.assert_not_called()
        report = self.execute()
        self.assertEqual(self.post.call_count, 2)
        self.assertEqual(report["budget"]["spent"], 710)
        self.assertEqual(report, run.verify(self.out))
        self.assertEqual(self.execute()["budget"]["spent"], 1420)
        for f in self.out.iterdir():
            self.assertNotIn(b"fake-secret", f.read_bytes())

    def test_missing_usage_blocks_restart(self):
        self.post.side_effect = lambda body: json.dumps(
            {"model": json.loads(body)["model"], "service_tier": "default"}).encode()
        for _ in range(2):
            with self.assertRaises(BudgetPause):
                self.execute()
        self.assertEqual(self.post.call_count, 1)
        self.assertEqual(self.db().summary()["pending"], 1)

    def test_timeout_stops_all_calls(self):
        self.post.side_effect = TimeoutError
        for _ in range(2):
            with self.assertRaises(BudgetPause):
                self.execute()
        self.assertEqual(self.post.call_count, 1)

    def test_followup_exhaustion_and_no_repeat_of_settled_request(self):
        import paid
        cfg = paid.settings()
        cfg["limits"]["total"] = 179200  # One full reservation at the reference price.
        with patch("paid.settings", return_value=cfg):
            self.plan = run.build_plan("paid", 42)
            for _ in range(2):
                with self.assertRaises(BudgetPause):
                    self.execute()
        self.assertEqual(self.db().summary()["spent"], 355)
        self.assertEqual(self.post.call_count, 1)

    def test_complete_comparison(self):
        import screen
        report = run.execute(self.plan, self.out, approval="approved")
        self.assertEqual(report, run.verify(self.out))
        self.assertEqual(self.post.call_count, 144)
        self.assertEqual(len(report["paired"]), 2)
        self.assertEqual(len(screen.audit(self.out)), 3)
        self.assertEqual(report["cost_microusd"], report["budget"]["spent"])
        self.assertEqual(report["budget"]["pending"], 0)


class TransportTests(unittest.TestCase):
    @patch.dict(os.environ, OPENAI_API_KEY="fake-secret")
    def test_fixed_https_destination_no_redirects(self):
        import paid
        with patch("paid.http.client.HTTPSConnection") as connect:
            conn = connect.return_value
            response = conn.getresponse.return_value.__enter__.return_value
            response.status = 307
            response.read.return_value = b""
            with self.assertRaises(BudgetPause):
                paid.post(b"{}")
            connect.assert_called_once_with("api.openai.com", timeout=60)
            self.assertEqual(conn.request.call_count, 1)
            self.assertEqual(conn.request.call_args.args[1], "/v1/responses")
