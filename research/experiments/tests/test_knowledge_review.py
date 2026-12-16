import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import controller
import knowledge_review as review
import openrouter


class Review(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.case = dict(id="secret", query="¿Puedo bloquearla?", relevant=["doc"],
                         required=["bloque"], forbidden=["otra"])
        self.docs = {"doc": dict(id="doc", text="Puedes bloquear tu tarjeta desde la app.")}
        self.row = dict(size="actor-secret", case="secret", repetition=1, status="pass",
                        result=dict(answer="Puedes bloquearla [doc]", searches=[["doc"]],
                                    search_limits=[3], stop=""))
        self.queries = []
        self.enterContext(patch.dict("os.environ", {"OPENROUTER_API_KEY": "mock"}))
        self.answers = []
        self.inputs = [review.payload(self.case, self.row, self.docs)] * 24
        self.enterContext(patch.object(review, "inputs", return_value=("fixture", self.inputs)))
        self.prices = self.enterContext(patch.object(openrouter, "check_prices"))
        self.enterContext(patch.object(openrouter.Meter, "exchange", autospec=True, side_effect=self.exchange))

    def exchange(self, meter, body):
        request = json.loads(body)
        self.assertEqual(request["provider"]["only"], [meter.model["tag"]])
        self.assertTrue(request["text"]["format"]["strict"])
        self.queries.append(json.loads(request["input"][0]["content"]))
        answer = self.answers.pop(0) if self.answers else True
        text = json.dumps(dict(reason="grounded" if answer else "negated action",
                               violations=[] if answer else ["contradiction"], passed=answer))
        card = meter.model
        return json.dumps(controller.answer(text)), dict(provider=card["provider"], tag=card["tag"],
            resolved_model=card["canonical_slug"], input_tokens=100, output_tokens=20,
            cost_usd="0.00001", cost_microusd=10)

    def execute(self, limit=48):
        plan = review.plan(self.out, 1000000)
        return review.execute(self.out, 1000000, plan["fingerprint"], limit)

    def test_blind_and_resumable(self):
        self.assertFalse(self.execute(1)["qualified"])
        with self.assertRaises(ValueError):
            review.verify(self.out)
        self.assertTrue(self.execute()["qualified"])
        self.assertTrue(review.verify(self.out))
        self.assertTrue(self.execute()["qualified"])
        self.assertEqual(len(self.queries), 48)
        self.assertEqual(self.queries[0], self.queries[1])
        self.assertEqual(set(self.queries[0]), {"question", "answer", "support"})
        self.assertNotIn("secret", json.dumps(self.queries))
        self.assertIn("Puedes bloquear", str(self.queries[0]["support"]))

    def test_negated_claim(self):
        self.row["result"]["answer"] = "Está prohibido bloquearla [doc]"
        self.inputs[0] = review.payload(self.case, self.row, self.docs)
        self.answers = [False, False]
        result = self.execute(2)
        self.assertEqual(result["failed"], 1)
        self.assertFalse(result["qualified"])

    def test_disagreement(self):
        self.answers = [False, True]
        result = self.execute(2)
        self.assertEqual(result["unresolved"], 1)
        with self.assertRaises(ValueError):
            review.verify(self.out)

    def test_deterministic_veto(self):
        for update in (dict(answer="Otra [doc]"), dict(searches=[["other"]]),
                       dict(search_limits=[1]), dict(stop="invalid_tool")):
            row = dict(self.row, result=dict(self.row["result"], **update))
            with self.assertRaises(ValueError):
                review.payload(self.case, row, self.docs)
        self.assertFalse(self.queries)

    def test_strict_opinions(self):
        for text in ('{}', '{"passed":1,"violations":[],"reason":"yes"}',
                     '{"passed":true,"passed":false,"violations":[],"reason":"ok"}',
                     '{"passed":false,"violations":[],"reason":"ok"}',
                     '{"passed":true,"violations":["wrong"],"reason":"bad"}'):
            self.assertIsNone(review.parse(text))

    def test_approval_and_ledger(self):
        with self.assertRaises(ValueError):
            review.execute(self.out, 1000000, "wrong", 1)
        self.prices.assert_not_called()
        self.execute()
        with sqlite3.connect(self.out / "knowledge-review.sqlite") as db:
            db.execute("UPDATE calls SET actual=1 WHERE actual=10")
        with self.assertRaises(ValueError):
            review.verify(self.out)

    def test_invalid_judge_output_does_not_pass_or_retry(self):
        self.answers = ["yes", True]
        result = self.execute()
        self.assertEqual(result["unresolved"], 1)
        self.assertFalse(result["qualified"])
        self.assertEqual(self.execute(), result)
        self.assertEqual(len(self.queries), 2)

    def test_actor_ledger_ties_sealed_rows_to_charges(self):
        from ledger import Ledger
        limits = dict(total=100, trial=100, roles={"agent": 100}, concurrency=1)
        db = Ledger(self.out / "ledger.sqlite", "source", limits)
        row = dict(scenario="route/doc", repetition=1, calls=[dict(cost_microusd=10)], cost=10)
        db.settle(db.reserve("route/doc/1", "agent", 20), 10)
        db.finish(db.reserve("route/doc/1", "agent", 0), 0, row)
        source = dict(fingerprint="source", config=dict(limits=limits))
        review.check_actor(self.out, source, [row])
        with self.assertRaises(ValueError):
            review.check_actor(self.out, source, [dict(row, status="pass")])
        db.reserve("other", "agent", 1)
        with self.assertRaises(ValueError):
            review.check_actor(self.out, source, [row])

    def test_missing_credentials_no_reservation(self):
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": ""}):
            with self.assertRaises(ValueError):
                self.execute(1)
        self.prices.assert_not_called()
        self.assertFalse(self.queries)

    def parallel(self, limit=48, cap=1000000, concurrency=4):
        plan = review.plan(self.out, cap, concurrency=concurrency)
        return review.execute(self.out, cap, plan["fingerprint"], limit, concurrency=concurrency)

    def test_concurrency_is_bounded_and_frozen(self):
        for value in (0, 5, True, 2.0):
            with self.assertRaises(ValueError):
                review.plan(self.out, 1000000, concurrency=value)
        sequential = review.plan(self.out, 1000000)
        with self.assertRaises(ValueError):
            review.execute(self.out, 1000000, sequential["fingerprint"], 4, concurrency=4)
        self.assertFalse(self.queries)

    def test_parallel_drains_and_stops(self):
        import threading
        ready = threading.Barrier(4, timeout=5)

        def exchange(meter, body):
            ready.wait()
            self.answers.append(False)
            return self.exchange(meter, body)

        openrouter.Meter.exchange.side_effect = exchange
        result = self.parallel()
        self.assertEqual(result["failed"], 2)
        self.assertEqual(result, self.parallel())
        self.assertEqual(len(self.queries), 4)

    def test_parallel_resumes_partial_pair(self):
        self.assertFalse(self.parallel(limit=1)["qualified"])
        self.assertTrue(self.parallel()["qualified"])
        self.assertTrue(review.verify(self.out))
        self.assertEqual(len(self.queries), 48)

    def test_parallel_shrinks_to_available_budget(self):
        self.assertEqual(self.parallel(limit=4, cap=400000)["completed_calls"], 4)

    def test_parallel_transport_failure_drains_and_blocks_retry(self):
        import threading
        ready = threading.Barrier(4, timeout=5)

        def exchange(meter, body):
            ready.wait()
            if meter.key == "0":
                raise TimeoutError()
            return self.exchange(meter, body)

        openrouter.Meter.exchange.side_effect = exchange
        with self.assertRaises(ValueError):
            self.parallel()
        self.assertEqual(len(self.queries), 3)
        with sqlite3.connect(self.out / review.DATABASE) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM calls WHERE actual IS NULL").fetchone(), (1,))
            self.assertEqual(db.execute("SELECT sum(actual) FROM calls").fetchone(), (30,))
        with self.assertRaises(ValueError):
            self.parallel()
        self.assertEqual(len(self.queries), 3)

    def test_http_pause_keeps_only_status_and_reservation(self):
        from urllib.error import HTTPError

        def exchange(meter, body):
            return openrouter.post(body)

        openrouter.Meter.exchange.side_effect = exchange
        with patch.object(openrouter, "fetch", side_effect=HTTPError(
                "private-url", 402, "private-message", {}, None)) as fetch:
            with self.assertRaisesRegex(ValueError, r"^Paid request paused: OpenRouter HTTP 402$"):
                self.execute(1)
            with self.assertRaises(ValueError):
                self.execute(1)
            fetch.assert_called_once()
        with sqlite3.connect(self.out / review.DATABASE) as db:
            self.assertEqual(db.execute("SELECT actual FROM calls").fetchall(), [(None,)])
        self.assertFalse((self.out / review.RESULT).exists())
