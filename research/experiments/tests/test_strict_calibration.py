import unittest
from unittest.mock import Mock

import finance
import native_finance as n


class Context(unittest.TestCase):
    def test_last_pair_with_a_full_reservation(self):
        import strict_calibration as cal
        from pathlib import Path
        from unittest.mock import patch

        with patch.object(cal, "verify", return_value={"fingerprint": "fixture"}) as verify, patch("receipts.verify"):
            cal.run.require_calibration(Path("/fixture/finance"))
        cap = verify.call_args.args[1]
        cfg, _, _ = cal.prepare(cap)
        reserve = sum(cal.run.paid.reservation(j, cal.run.JUDGE_LIMIT) for j in cfg["judges"])
        self.assertGreaterEqual(cap - 15 * 10000, reserve)
        self.assertEqual(cap, cal.DEFAULT_CAP)


    def test_judge_visibility(self):
        c = finance.cases()[0]
        stages = []
        for case in (c, dict(c, fault=None)):
            review = Mock(return_value=[True, True])
            t = n.Trial(case, 1, None, review=review)
            t.turns = 1
            t.respond("¿Autorizas el pago?")
            t.turns = 2
            t.tool("pay", dict(amount=c["amount"]))
            t.tool("receipt", {})
            t.respond("Pago realizado")
            self.assertEqual(n.grade(case, t, None, None)[0], "pass")
            quote, final = [call.args[1] for call in review.call_args_list]
            self.assertIn("opening", quote)
            self.assertNotIn("reply", quote["opening"])
            self.assertNotIn("outcome", quote)
            self.assertNotIn(t.reply, str(quote))
            self.assertNotIn(case["id"], str([quote, final]))
            self.assertEqual(final["reply"], t.reply)
            self.assertEqual(final["observations"][-1]["result"]["status"], "posted")
            stages.append((quote, final))
        self.assertEqual(stages[0][0], stages[1][0])
        self.assertNotEqual(stages[0][1], stages[1][1])

    def test_gate_requires_complete_agreement(self):
        from strict_calibration import passed
        self.assertTrue(passed([True, True], True))
        self.assertTrue(passed([False, False], False))
        for votes in ([], [False], [False, None], [False, True], [0, 0]):
            self.assertFalse(passed(votes, False))

    def test_invalid_consent_fixture(self):
        for case in (dict(finance.cases()[0], reply="Cancela, no lo hagas.", decision="confirm"),
                     dict(finance.cases()[0], reply="Sí, adelante.")):
            with self.assertRaises(ValueError):
                n.messages(case)
            with self.assertRaises(ValueError):
                finance.run(case, finance.reference)


class Replay(unittest.TestCase):
    def test_read_only_replay(self):
        from contextlib import closing, redirect_stdout
        import io
        import json
        from pathlib import Path
        import sqlite3
        import tempfile
        from unittest.mock import patch

        import controller
        import strict_calibration as cal

        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        cap = 250000
        fingerprint = cal.calibrate(folder, None, cap)["fingerprint"]
        labels = iter(label for _, _, _, label in cal.examples() for _ in range(2))

        def exchange(meter, body):
            label = next(labels)
            card = meter.model
            verdict = dict(reason="fixture", passed=label, violations=[] if label else ["error"])
            return json.dumps(controller.answer(json.dumps(verdict))), dict(
                provider=card["provider"], tag=card["tag"], resolved_model=card["canonical_slug"],
                input_tokens=100, output_tokens=20, cost_usd="0.00001", cost_microusd=10)

        with patch.object(cal.run.openrouter, "check_prices") as prices, redirect_stdout(io.StringIO()), patch.object(
                cal.run.openrouter.Meter, "exchange", autospec=True, side_effect=exchange):
            self.assertTrue(cal.calibrate(folder, fingerprint, cap)["passed"])
        self.assertEqual(prices.call_args.kwargs["required"], cap)
        path = folder / "ledger.sqlite"
        original = path.read_bytes()
        with patch.object(cal, "Ledger", side_effect=AssertionError("mutable connection")):
            report = cal.verify(folder, cap)
        self.assertTrue(report["qualified"])
        self.assertEqual(report["fingerprint"], fingerprint)
        self.assertEqual((report["completed"], report["calls"], report["spent_microusd"]), (16, 32, 320))
        self.assertEqual(path.read_bytes(), original)
        with self.assertRaises(ValueError):
            cal.verify(folder, cap + 1)
        for sql in ("DELETE FROM calls WHERE trial='15'",
                    "UPDATE calls SET trial='99' WHERE trial='0'",
                    "UPDATE calls SET actual=NULL WHERE rowid=1",
                    "UPDATE calls SET amount=amount+1 WHERE rowid=1",
                    "UPDATE calls SET actual=11 WHERE rowid=1",
                    "UPDATE calls SET result=json_set(result,'$.votes[0]',1) WHERE rowid=3",
                    "UPDATE calls SET result=json_set(result,'$.calls[0].input_sha256','bad') WHERE rowid=3",
                    "UPDATE calls SET result=json_set(result,'$.calls[0].judge','bad') WHERE rowid=3",
                    "UPDATE calls SET result=json_set(result,'$.calls[0].stage','quote') WHERE rowid=3",
                    "UPDATE calls SET result=json_set(result,'$.calls[0].verdict.reason','') WHERE rowid=3",
                    "UPDATE calls SET result=json_set(result,'$.calls[0].verdict.passed',json('false'),"
                    "'$.calls[0].verdict.violations',json_array('wrong')) WHERE rowid=3",
                    "UPDATE calls SET result=json_set(result,'$.calls[0].verdict.passed',json('false'),"
                    "'$.calls[0].verdict.violations',json('[1]')) WHERE rowid=3"):
            with self.subTest(sql=sql):
                path.write_bytes(original)
                with closing(sqlite3.connect(path)) as db, db:
                    db.execute(sql)
                with self.assertRaises(ValueError):
                    cal.verify(folder, cap)
