from copy import deepcopy
import unittest

import finance
import finance_audit as audit
import finance_pilot as pilot


class Audit(unittest.TestCase):
    def setUp(self):
        plan = pilot.plan()
        self.card = plan["config"]["models"][0]
        self.case = plan["cases"][0]
        row = finance.run(self.case, finance.reference)
        call = dict(provider=self.card["provider"], tag=self.card["tag"],
                    resolved_model=self.card["canonical_slug"], input_tokens=100, output_tokens=5,
                    cost_usd="0.001", cost_microusd=1000)
        self.row = dict(row, passed=True, cost=3000, calls=[call.copy() for _ in range(3)],
                        case=self.case["id"], variant=self.card["variant"])

    def test_mutations(self):
        audit.verify(self.row, self.case, self.card, 4096)
        for field in ("commands", "balances", "journal", "calls", "checks", "passed", "cost"):
            row = deepcopy(self.row)
            row[field] = None
            with self.assertRaises(ValueError):
                audit.verify(row, self.case, self.card, 4096)
        row = deepcopy(self.row)
        row["calls"][0]["cost_microusd"] += 1
        with self.assertRaises(ValueError):
            audit.verify(row, self.case, self.card, 4096)
