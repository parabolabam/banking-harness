"""Use temporary accounts and a synthetic transport. Never contact a provider."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import cumulative
from ledger import BudgetPause, Ledger


class CumulativeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(cumulative, "ACCOUNT", self.root / "account.db"))
        self.limits = dict(total=200, trial=200, roles={"agent": 200}, concurrency=2)

    def account(self, credit=500):
        cumulative.initialize(24_999_800, 100, credit, "a" * 64)

    def ledger(self, name):
        return Ledger(self.root / name, name * 64, self.limits)

    @staticmethod
    def send(body):
        cumulative.authorize()
        return b"{}", {"cost_microusd": 20}

    def test_no_implicit_account_or_duplicate_initialization(self):
        with self.assertRaises(BudgetPause):
            cumulative.authorize()
        self.assertFalse(cumulative.ACCOUNT.exists())
        self.account()
        with self.assertRaises(FileExistsError):
            self.account()
        self.assertEqual(cumulative.available(), 100)

    def test_invalid_reconciliation(self):
        for prior, held, credit, proof in [(True, 0, 100, "a"*64), (0, -1, 100, "a"*64),
                (25_000_000, 1, 20, "a"*64), (0, 0, 0, "a"*64), (0, 0, 100, "")]:
            with self.assertRaises(ValueError):
                cumulative.initialize(prior, held, credit, proof)
        self.assertFalse(cumulative.ACCOUNT.exists())

    def test_concurrent_plans_share_ceiling(self):
        self.account()
        def issue(name):
            db = self.ledger(name)
            cumulative.preflight(db)
            token = db.reserve("one", "agent", 100)
            try:
                db.dispatch(token, self.send, b"{}")
                return True
            except BudgetPause:
                return False
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(issue, "ab")), 1)
        self.assertEqual(cumulative.available(), 80)

    def test_failed_request_retains_full_hold(self):
        self.account(70)
        db = self.ledger("a")
        cumulative.preflight(db)
        token = db.reserve("one", "agent", 50)
        def fail(body):
            cumulative.authorize()
            raise TimeoutError
        with self.assertRaises(TimeoutError):
            db.dispatch(token, fail, b"{}")
        self.assertEqual(cumulative.available(), 20)
        self.assertIn(token, db.pending())
        with self.assertRaises(BudgetPause):
            db.dispatch(token, self.send, b"{}")

    def test_unregistered_or_reused_plan_cannot_send(self):
        self.account()
        db = self.ledger("a")
        token = db.reserve("one", "agent", 20)
        with self.assertRaises(BudgetPause):
            db.dispatch(token, self.send, b"{}")
        with self.assertRaises(BudgetPause):
            cumulative.preflight(db)
        self.assertEqual(cumulative.available(), 100)

    def test_double_dispatch_blocked(self):
        self.account()
        db = self.ledger("b")
        cumulative.preflight(db)
        token = db.reserve("one", "agent", 30)
        db.dispatch(token, self.send, b"{}")
        with self.assertRaises(BudgetPause):
            db.dispatch(token, self.send, b"{}")
        self.assertEqual(cumulative.available(), 80)

    def test_replaced_local_ledger_is_not_a_new_budget(self):
        self.account()
        db = self.ledger("c")
        cumulative.preflight(db)
        db.dispatch(db.reserve("one", "agent", 50), self.send, b"{}")
        (self.root / "c").rename(self.root / "saved")
        replacement = self.ledger("c")
        with self.assertRaises(BudgetPause):
            replacement.dispatch(replacement.reserve("two", "agent", 50), self.send, b"{}")

    def test_preflight_requires_account_before_first_reservation(self):
        db = self.ledger("d")
        with self.assertRaises(BudgetPause):
            cumulative.preflight(db)
        self.assertFalse(db.pending())
        self.account()
        cumulative.preflight(db)
        db.dispatch(db.reserve("one", "agent", 50), self.send, b"{}")
        cumulative.preflight(db)
        self.assertEqual(cumulative.available(), 80)

    def test_both_network_boundaries_require_a_permit(self):
        import openrouter
        import paid
        with patch("openrouter.build_opener") as router, patch("paid.http.client.HTTPSConnection") as direct:
            for post in (openrouter.post, paid.post):
                with self.assertRaises(BudgetPause):
                    post(b"{}")
            router.assert_not_called()
            direct.assert_not_called()

    def test_insufficient_credit_before_sealed_claim(self):
        import openrouter
        db = self.ledger("a")
        self.account()
        with patch("openrouter.snapshot") as snapshot:
            with self.assertRaises(BudgetPause):
                openrouter.check_prices([], account=db, required=200)
            snapshot.assert_not_called()

    def test_missing_key_does_not_consume_a_reservation(self):
        import openrouter
        with patch.dict("os.environ", OPENROUTER_API_KEY=""), patch("cumulative.authorize") as authorize, \
                patch("openrouter.build_opener") as router:
            with self.assertRaises(BudgetPause):
                openrouter.post(b"{}")
            authorize.assert_not_called()
            router.assert_not_called()
