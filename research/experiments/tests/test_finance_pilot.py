import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import finance_pilot as pilot
import finance
import ledger


class Pilot(unittest.TestCase):
    def test_blind(self):
        a,b = finance.cases()[:2]
        self.assertEqual(pilot.request(finance.start(a), "model"), pilot.request(finance.start(b), "model"))
        for c in finance.cases():
            body = pilot.request(finance.start(c), "model")["input"][0]["content"]
            for private in ('"expected"', '"fault"', json.dumps(c["id"])):
                self.assertNotIn(private, body)

    def test_resume(self):
        plan = pilot.plan()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            with self.assertRaises(ValueError):
                pilot.execute(plan, path, "wrong", 1)
            with patch.object(pilot.openrouter, "check_prices"), patch.object(
                    pilot.openrouter.Meter, "exchange",
                    return_value=(json.dumps({"output":[{"type":"message","role":"assistant",
                        "content":[{"type":"output_text","text":"DONE posted 1"}]}]}),
                                  {"cost_microusd": 11})) as exchange:
                pilot.execute(plan, path, plan["fingerprint"], 1)
                status = pilot.execute(plan, path, plan["fingerprint"], 1)
                self.assertEqual(exchange.call_count, 2)
                self.assertEqual(status["budget"]["spent"], 22)
                self.assertEqual(len(status["rows"]), 2)
                self.assertTrue(all(not r["passed"] for r in status["rows"]))

    def test_unsettled(self):
        plan = pilot.plan()
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(pilot.openrouter, "check_prices"), patch.object(
                    pilot.openrouter.Meter, "exchange", side_effect=TimeoutError) as exchange:
                for _ in range(2):
                    with self.assertRaises(ledger.BudgetPause):
                        pilot.execute(plan, Path(folder), plan["fingerprint"], 1)
                self.assertEqual(exchange.call_count, 1)
