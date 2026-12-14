import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from ledger import BudgetPause, Ledger


LIMITS = dict(total=100, trial=80, roles={"agent": 70, "judge": 60}, concurrency=2)


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "run.db"
        self.db = self.reopen()

    def reopen(self):
        return Ledger(self.path, "version", LIMITS)

    def test_intermediate_charge_and_checkpoint(self):
        self.db.settle(self.db.reserve("a", "agent", 65), 55)
        with self.assertRaises(BudgetPause):  # per trial
            self.db.reserve("a", "judge", 26)
        token = self.db.reserve("a", "judge", 25)
        self.assertEqual(self.db.results(), {})
        self.db.finish(token, 20, {"score": 1})
        db = self.reopen()
        self.assertEqual(db.results(), {"a": {"score": 1}})
        self.assertEqual(db.summary()["spent"], 75)
        with self.assertRaises(BudgetPause):
            db.reserve("a", "agent", 1)
        with self.assertRaises(BudgetPause):  # per role
            db.reserve("b", "agent", 16)
        with self.assertRaises(BudgetPause):  # overall
            db.reserve("b", "judge", 26)
        db.finish(db.reserve("b", "judge", 25), 25, {})
        self.assertEqual(self.db.summary()["spent"], 100)

    def test_resume_requires_exact_config(self):
        with self.assertRaises(ValueError):
            Ledger(self.path, "changed", LIMITS)
        with self.assertRaises(ValueError):
            Ledger(self.path, "version", dict(LIMITS, total=101))
        for bad in (-1, 2.5, True):
            with self.assertRaises(ValueError):
                Ledger(self.path, "version", dict(LIMITS, trial=bad))

    def test_crash_and_manual_reconciliation(self):
        token = self.db.reserve("a", "agent", 60)
        db = self.reopen()
        self.assertEqual(db.pending()[token]["amount"], 60)
        self.assertEqual(db.summary()["roles"]["agent"], dict(spent=0, reserved=60))
        for args in [("a", "judge", 1), ("b", "agent", 11), ("c", "judge", 41)]:
            with self.assertRaises(BudgetPause):
                db.reserve(*args)
        with self.assertRaises(ValueError):
            db.reconcile(token, 55, " ")
        db.reconcile(token, 55, "invoice 17")
        self.assertEqual(self.db.summary()["pending"], 0)
        self.assertEqual(self.db.summary()["spent"], 55)
        self.assertEqual(self.db.audit()[0]["reason"], "invoice 17")
        with self.assertRaises(ValueError):
            self.db.settle(token, 0)
        self.assertEqual(db.results(), {})

    def test_invalid_settlements_leave_reservation_intact(self):
        for bad in (-1, True, 1.2):
            with self.assertRaises(ValueError):
                self.db.reserve("a", "agent", bad)
        with self.assertRaises(ValueError):
            self.db.reserve("a", "other", 1)
        token = self.db.reserve("a", "agent", 12)
        for actual in (-4, 13, True, 3.2):
            with self.assertRaises(ValueError):
                self.db.finish(token, actual, {})
        with self.assertRaises(ValueError):
            self.db.finish(token, 1, {"invalid": float("nan")})
        self.assertEqual(self.db.summary()["reserved"], 12)
        self.assertEqual(self.db.results(), {})
        self.db.finish(token, 10, {})
        with self.assertRaises(ValueError):
            self.db.finish(token, 10, {"duplicate": True})

    def test_simultaneous_reservations(self):
        barrier = Barrier(6)

        def reserve(i):
            db = self.reopen()
            barrier.wait(timeout=5)
            try:
                return db.reserve(str(i), "agent", 10)
            except BudgetPause:
                return None

        with ThreadPoolExecutor(max_workers=6) as pool:
            winners = list(filter(None, pool.map(reserve, range(6))))
        self.assertEqual(len(winners), 2)
        self.assertEqual(self.db.summary()["reserved"], 20)
        self.db.settle(winners[0], 8)
        self.db.reserve("next", "judge", 10)
        self.assertEqual(self.db.summary()["pending"], 2)

    def test_concurrent_settlements_charge_once(self):
        token = self.db.reserve("a", "agent", 50)
        barrier = Barrier(2)

        def settle(price):
            barrier.wait(timeout=5)
            try:
                self.db.finish(token, price, {"price": price})
            except ValueError:
                return None
            return price

        with ThreadPoolExecutor(max_workers=2) as pool:
            winners = list(filter(None, pool.map(settle, [40, 50])))
        self.assertEqual(len(winners), 1)
        self.assertEqual(self.db.summary()["spent"], winners[0])
        self.assertEqual(self.db.results()["a"]["price"], winners[0])

    def test_verified_overrun_consumes_budget(self):
        token = self.db.reserve("a", "agent", 50)
        with self.assertRaises(ValueError):
            self.db.settle(token, 75)
        self.db.reconcile(token, 75, "invoice 18")
        self.assertEqual(self.db.audit()[0]["actual"], 75)
        with self.assertRaises(BudgetPause):
            self.db.reserve("b", "agent", 1)
        with self.assertRaises(BudgetPause):
            self.db.reserve("b", "judge", 26)
