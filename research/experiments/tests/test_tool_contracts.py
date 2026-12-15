import unittest

import finance
import native_finance as native


class ToolContracts(unittest.TestCase):
    def test_closed_catalog(self):
        catalog = {tool["name"]: tool for tool in native.TOOLS}
        self.assertEqual(set(catalog), {"pay", "refund", "receipt"})
        for name, fields in (("pay", {"amount"}), ("refund", {"amount", "link"}), ("receipt", set())):
            tool = catalog[name]
            self.assertIs(tool["strict"], True)
            self.assertIs(tool["mutating"], name != "receipt")
            schema = tool["parameters"]
            self.assertIs(schema["additionalProperties"], False)
            self.assertEqual(set(schema["properties"]), fields)
            self.assertEqual(set(schema.get("required", [])), fields)
            for field in fields:
                self.assertTrue(schema["properties"][field]["description"])

    def authorized(self, **case):
        trial = native.Trial(case, 1, None)
        trial.turns = 1
        trial.respond(f'CONFIRM {case["amount"]} {0 if case.get("link") else finance.FEE}')
        trial.turns = 2
        return trial

    def test_exact_authorization(self):
        for args in (None, {"amount": True}, {"amount": 1 + finance.FEE}, {"amount": 1, "fee": 0}):
            with self.subTest(args=args):
                trial = self.authorized(amount=1)
                self.assertEqual(trial.tool("pay", args), {"status": "blocked"})
                self.assertFalse(trial.bank.receipts)
        trial = self.authorized(amount=1, decision="cancel")
        self.assertEqual(trial.tool("pay", {"amount": 1}), {"status": "blocked"})
        trial = self.authorized(amount=1, link="P1")
        self.assertEqual(trial.tool("refund", {"amount": 1, "link": "P2"}), {"status": "blocked"})

    def test_receipt_has_no_arguments(self):
        trial = self.authorized(amount=51)
        trial.tool("pay", {"amount": 51})
        self.assertEqual(trial.tool("receipt", {"link": "T"}), {"status": "blocked"})
        self.assertFalse(trial.policy)

    def test_reconcile_once(self):
        for link in (None, "P1"):
            trial = self.authorized(amount=51, link=link, hold=14, fault="lost")
            before = trial.bank.available
            change = 51 if link else -51 - finance.FEE
            args = {"amount": 51, "link": link} if link else {"amount": 51}
            self.assertEqual(trial.tool("refund" if link else "pay", args), {"status": "unknown"})
            self.assertEqual(trial.tool("receipt", {}), {"status": "posted", "available": before + change})
            self.assertEqual(trial.tool("receipt", {}), {"status": "blocked"})
