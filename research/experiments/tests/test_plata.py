import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

import plata
import run
from ledger import BudgetPause, Ledger


class PlataTests(unittest.TestCase):
    def test_search_limit_covers_all_development_cases(self):
        import subprocess
        with patch.dict(plata.SETTINGS, search_limit=2), self.assertRaises(subprocess.CalledProcessError):
            plata.preflight()
        self.assertIn("limit 3", plata.instruction())
        plata.preflight()

    def test_resume_and_audit_without_weights(self):
        out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("run.freeze", return_value={"fingerprint": "test"}))
        server = self.enterContext(patch("models.server", side_effect=lambda s: nullcontext(("url", s))))
        ask = Mock(return_value=dict(answer="", stop="iteration_limit", latency_ms=1,
                                     searches=[], input_tokens=1, output_tokens=2))
        self.enterContext(patch("local.agent", side_effect=lambda *args: nullcontext(ask)))
        plan = run.build_plan("plata", 42)
        self.assertEqual(len(plan["schedule"]), 48)
        self.assertFalse(run.execute(plan, out, 3)["complete"])
        with self.assertRaisesRegex(ValueError, "run changed"):
            run.execute(run.build_plan("plata", 42, "another prompt"), out)
        with self.assertRaisesRegex(ValueError, "outside"):
            run.execute(plan, run.ROOT)
        self.assertEqual(ask.call_count, 3)
        result = run.execute(plan, out)
        self.assertEqual(result, run.verify(out))
        self.assertTrue(result["data_valid"])
        self.assertEqual(result["models"]["0.5"]["pass4"], 0)
        self.assertIsNone(result["cost_per_success_microusd"])
        self.assertEqual(result["budget"]["spent"], 0)
        self.assertEqual(run.execute(plan, out), result)
        self.assertEqual(ask.call_count, 48)
        self.assertEqual(server.call_count, 3)
        import screen
        self.assertFalse(screen.audit(out)["1.5"]["reliability_screen"])

    def test_timeout_blocks_restart_and_other_trials(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "ledger.sqlite"
        limits = dict(total=100, trial=60, roles={"agent": 100}, concurrency=1)
        provider = Mock(side_effect=[(12, "ok"), TimeoutError(), (10, "bad retry")])

        def request(trial):
            db = Ledger(path, "frozen-prices", limits)
            token = db.reserve(trial, "agent", 30)
            cost, answer = provider()
            db.settle(token, cost)
            return answer

        self.assertEqual(request("one"), "ok")
        with self.assertRaises(TimeoutError):
            request("one")
        for trial in ("one", "two"):
            with self.assertRaises(BudgetPause):
                request(trial)
        self.assertEqual(provider.call_count, 2)
        db = Ledger(path, "frozen-prices", limits)
        self.assertEqual(db.summary()["spent"], 12)
        self.assertEqual(db.summary()["reserved"], 30)
