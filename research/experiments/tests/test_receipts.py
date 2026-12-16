"""Independent synthetic charges, with no provider access."""
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import cumulative
from ledger import Ledger
import receipts


class Receipts(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(cumulative, "ACCOUNT", self.root / "account.sqlite"))
        cumulative.initialize(0, 0, 1000, "a" * 64)
        self.path = self.root / "ledger.sqlite"
        self.key = "1" * 64
        self.db = Ledger(self.path, self.key, dict(total=500, trial=200, roles={"agent": 500}, concurrency=2))
        cumulative.preflight(self.db)
        self.call = dict(provider="Example", resolved_model="example/model", cost_usd="0.000010",
                         input_tokens=23, output_tokens=8, cost_microusd=10)
        self.lookup = self.enterContext(patch("provider_receipts.generation", side_effect=self.generation))

    def generation(self, identifier):
        from decimal import Decimal
        return dict(id=identifier, model="example/model", provider_name="Example", total_cost=Decimal("0.000010"),
                    native_tokens_prompt=23, native_tokens_completion=8, is_byok=False, cancelled=False)

    def trial(self, name, identifier):
        def exchange(body):
            cumulative.authorize()
            if identifier:
                cumulative.capture(identifier)
            return b"{}", self.call
        self.db.dispatch(self.db.reserve(name, "agent", 20), exchange, b"{}")
        self.db.finish(self.db.reserve(name, "agent", 0), 0, dict(calls=[self.call], cost=10))

    def test_no_mock_promotion(self):
        self.trial("one", None)
        for check in [receipts.verify, receipts.refresh]:
            with self.assertRaises(ValueError):
                check(self.path, self.key)
        self.lookup.assert_not_called()

    def test_full_replay_and_tamper(self):
        self.trial("one", "gen-123456789012345")
        self.trial("two", "gen-987654321012345")
        with self.assertRaises(ValueError):
            receipts.verify(self.path, self.key)
        result = receipts.refresh(self.path, self.key)
        self.assertEqual(result["calls"], 2)
        self.assertEqual(result["spent_microusd"], 20)
        self.assertNotIn("gen-", json.dumps(result))
        self.assertEqual(result, receipts.verify(self.path, self.key))
        self.assertEqual(self.lookup.call_count, 2)
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE calls SET result=json_set(result,'$.status','pass') WHERE trial='one' AND amount=0")
        with self.assertRaises(ValueError):
            receipts.verify(self.path, self.key)

    def test_no_partial_attestation(self):
        self.trial("one", "gen-123456789012345")
        self.trial("two", "gen-987654321012345")
        self.lookup.side_effect = [self.generation("gen-123456789012345"), self.generation("gen-123456789012345")]
        with self.assertRaises(ValueError):
            receipts.refresh(self.path, self.key)
        with self.assertRaises(ValueError):
            receipts.verify(self.path, self.key)

    def test_duplicate_generation(self):
        self.trial("one", "gen-123456789012345")
        with self.assertRaises(ValueError):
            self.trial("two", "gen-123456789012345")

    def test_wrong_plan_and_changed_charge(self):
        self.trial("one", "gen-123456789012345")
        with self.assertRaises(ValueError):
            receipts.refresh(self.path, "2" * 64)
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE calls SET actual=9 WHERE amount>0")
        with self.assertRaises(ValueError):
            receipts.refresh(self.path, self.key)
        self.lookup.assert_not_called()

    def test_finance_controls_cannot_advance_on_local_results_alone(self):
        import native_run
        with patch("strict_calibration.verify", return_value=dict(fingerprint=self.key, qualified=True)), \
                patch("receipts.verify", side_effect=ValueError("no provider check")):
            with self.assertRaisesRegex(ValueError, "no provider check"):
                native_run.require_calibration(self.root / "finance")

    def test_first_check_cannot_certify_an_edited_answer(self):
        self.trial("one", "gen-test-100")
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE calls SET result=json_set(result,'$.answer','edited') WHERE amount=0")
        with self.assertRaises(ValueError):
            receipts.refresh(self.path, self.key)
        self.lookup.assert_not_called()

    def test_refresh_cannot_replace_a_previous_digest(self):
        self.trial("one", "gen-test-101")
        receipts.refresh(self.path, self.key)
        with sqlite3.connect(cumulative.ACCOUNT) as db:
            db.execute("UPDATE attestations SET digest=?", ("0"*64,))
        with self.assertRaises(ValueError):
            receipts.refresh(self.path, self.key)

    def test_ambiguous_generation_headers(self):
        import openrouter
        from email.message import Message
        with patch.dict("os.environ", OPENROUTER_API_KEY="fixture"), patch("cumulative.authorize"), \
                patch("cumulative.capture") as capture, patch("openrouter.build_opener") as opener:
            response = opener.return_value.open.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = b'{"id":"gen-test-2"}'
            response.headers = Message()
            response.headers.add_header("X-Generation-Id", "gen-test-1")
            with self.assertRaises(ValueError):
                openrouter.post(b"{}")
            response.headers.add_header("X-Generation-Id", "gen-test-2")
            with self.assertRaises(ValueError):
                openrouter.post(b"{}")
            capture.assert_not_called()
