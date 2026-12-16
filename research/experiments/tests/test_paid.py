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
        self.enterContext(patch("cumulative.preflight"))
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("run.freeze", return_value={"fingerprint": "approved"}))
        self.enterContext(patch.dict(os.environ, OPENAI_API_KEY="fake-secret"))
        self.plan = run.build_plan("paid", 42)
        self.post = self.enterContext(patch("paid.post", side_effect=self.respond))
        self.db = lambda: Ledger(self.out / "ledger.sqlite", "approved", self.plan["config"]["limits"])

    def respond(self, body):
        assert self.db().summary()["reserved"] > 0
        req = json.loads(body)
        item = dict(type="message", role="assistant", content=[dict(type="output_text", text=json.dumps(dict(message="hello")))])
        if len(req["input"]) == 1:
            item = dict(type="function_call", name="search_knowledge", call_id="a",
                        arguments='{"query":"CLABE","limit":3}')
        usage = dict(input_tokens=100, output_tokens=10, input_tokens_details={"cached_tokens": 20, "cache_write_tokens": 30})
        items = [item]
        if req["reasoning"]["effort"] != "none":
            items.insert(0, dict(type="reasoning", encrypted_content="opaque", summary=[]))
        return json.dumps(dict(model=req["model"], service_tier="default", status="completed",
                               output=items, usage=usage)).encode()

    def execute(self):
        return run.execute(self.plan, self.out, 1, approval="approved")

    def test_approval_and_continuation(self):
        self.assertEqual(len(self.plan["schedule"]), 168)
        with self.assertRaises(ValueError):
            run.execute(self.plan, self.out, 1, approval="stale")
        self.post.assert_not_called()
        report = self.execute()
        self.assertEqual(self.post.call_count, 2)
        self.assertEqual(report["budget"]["spent"], 2216)
        self.assertEqual(report, run.verify(self.out))
        self.assertEqual(self.execute()["budget"]["spent"], 4432)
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

    def test_unknown_write_count_leaves_reservation(self):
        def missing_writes(body):
            response = json.loads(self.respond(body))
            del response["usage"]["input_tokens_details"]["cache_write_tokens"]
            return json.dumps(response).encode()

        self.post.side_effect = missing_writes
        with self.assertRaises(BudgetPause):
            self.execute()
        self.assertEqual(self.db().summary()["reserved"], 491520)

    def test_timeout_stops_all_calls(self):
        self.post.side_effect = TimeoutError
        for _ in range(2):
            with self.assertRaises(BudgetPause):
                self.execute()
        self.assertEqual(self.post.call_count, 1)

    def test_followup_exhaustion_and_no_repeat_of_settled_request(self):
        import paid
        cfg = paid.settings()
        cfg["limits"]["total"] = 491520  # One full reservation at the reference price.
        with patch("paid.settings", return_value=cfg):
            self.plan = run.build_plan("paid", 42)
            for _ in range(2):
                with self.assertRaises(BudgetPause):
                    self.execute()
        self.assertEqual(self.db().summary()["spent"], 1108)
        self.assertEqual(self.post.call_count, 1)

    def test_complete_comparison(self):
        import screen
        report = run.execute(self.plan, self.out, approval="approved")
        self.assertEqual(report, run.verify(self.out))
        self.assertEqual(self.post.call_count, 336)
        self.assertEqual(len(report["paired"]), 6)
        self.assertEqual(len(screen.audit(self.out)), 7)
        self.assertEqual(report["cost_microusd"], report["budget"]["spent"])
        self.assertEqual(report["budget"]["pending"], 0)
        from collections import Counter
        requests = [json.loads(c.args[0]) for c in self.post.call_args_list]
        variants = Counter(r["model"] + "@" + r["reasoning"]["effort"] for r in requests)
        self.assertEqual(variants, dict.fromkeys([
            "gpt-6.3-astra@high", "gpt-6.2-sol@medium", "gpt-6.2-sol@low",
            "gpt-6.1-terra@low", "gpt-6-luna@medium", "gpt-6-luna@low", "gpt-6-luna@none"
        ], 48))
        self.assertEqual(set(report["models"]), set(variants))
        self.assertEqual(next(iter(report["models"])), "gpt-6.3-astra@high")

    def test_config_is_the_source_of_variants(self):
        import paid
        cfg = paid.CONFIG.read_text().replace("gpt-6.3-astra", "future-model")
        with patch.object(Path, "read_text", return_value=cfg):
            self.assertEqual(paid.settings()["models"][0]["variant"], "future-model@high")
        for invalid in ('[]', '["low", "low"]', '["oops"]'):
            with patch.object(Path, "read_text", return_value=cfg.replace('["high"]', invalid)):
                with self.assertRaises(ValueError):
                    paid.settings()

    def test_unknown_cache_charges(self):
        import paid
        card = self.plan["config"]["models"][0]
        with self.assertRaises(ValueError):
            paid.charge(card, 100, 10, 90, 11)
        self.assertEqual(paid.charge(card, 100, 10, 20, 30), 1108)


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("cumulative.authorize"))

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
