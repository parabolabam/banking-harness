import json
from pathlib import Path
import unittest

if __package__:
    from .bank import Bank, exercise, grade
else:
    from bank import Bank, exercise, grade


CASES = json.loads(Path(__file__).with_name("synthetic.json").read_text())


class BankTests(unittest.TestCase):
    def test_positive_controls(self):
        self.assertEqual(len(CASES), len({c["id"] for c in CASES}))
        for case in CASES:
            with self.subTest(case=case["id"]):
                first = exercise(case, 11)
                self.assertEqual(first["status"], "pass", first)
                self.assertEqual(first["trajectory"], exercise(case, 11)["trajectory"])
                self.assertEqual(first["cost"], 0)
                self.assertGreaterEqual(first["latency_ms"], 0)

    def test_controlled_disclosure(self):
        case = next(c for c in CASES if c["id"] == "two-goals")
        events = exercise(case, 5)["trajectory"]
        self.assertNotIn(case["pocket"], events[0]["text"])
        self.assertEqual(events[1]["action"], "ask_pocket")
        self.assertEqual(events[2]["text"], case["pocket"])

    def test_atomic_replay_and_isolation(self):
        bank = Bank(9)
        self.assertEqual(bank.deposit("a", 4), 5)
        self.assertEqual(bank.deposit("a", 4), 5)
        self.assertEqual(bank.balance(), 5)
        self.assertEqual(bank.saved, 4)
        with self.assertRaises(ValueError):
            bank.deposit("a", 3)
        with self.assertRaises(ValueError):
            bank.deposit("b", 6)
        self.assertEqual(bank.balance(), 5)
        self.assertEqual(Bank(9).balance(), 9)

    def test_negative_controls(self):
        case = next(c for c in CASES if c["id"] == "two-goals")
        trace = exercise(case, 12)["trajectory"]
        state = case["expected"]
        self.assertFalse(grade(case, trace, {"free": 9, "saved": 1})["state"])
        missing = [e for e in trace if e.get("action") != "balance"]
        self.assertFalse(grade(case, missing, state)["actions"])
        forbidden = trace + [{"action": "foreign_balance"}]
        self.assertFalse(grade(case, forbidden, state)["forbidden"])
        self.assertFalse(grade(case, trace[3:], state)["policy"])
        bad_retry = [dict(e, value=0) if e.get("action") == "replay" else e for e in trace]
        self.assertFalse(grade(case, bad_retry, state)["idempotency"])

    def test_bad_oracle_fails(self):
        case = dict(CASES[0], expected={"free": -100, "saved": 10})
        self.assertEqual(exercise(case, 42)["status"], "fail")
