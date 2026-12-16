from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from ledger import Ledger
import native_finance as n
import native_run
import paid
import verify_candidate


class Candidate(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.plan = native_run.plan(candidate_cap=1000000)
        (self.path / "plan.json").write_text(json.dumps(self.plan))
        self.cfg = self.plan["config"]
        self.db = Ledger(self.path / "ledger.sqlite", self.plan["fingerprint"], self.cfg["limits"])

    def row(self, item, votes=(True, True)):
        case = next(c for c in self.plan["cases"] if c["id"] == item["case"])
        calls = []

        def record(model, **extra):
            calls.append(dict(provider=model["provider"], tag=model["tag"], resolved_model=model["id"],
                              input_tokens=100, output_tokens=20, cost_usd="0.000001",
                              cost_microusd=1, **extra))

        def review(stage, facts, text):
            for model, vote in zip(self.cfg["judges"], votes, strict=True):
                verdict = dict(passed=vote, reason="fixture", violations=[] if vote else ["missing"])
                query = json.dumps(dict(reference=facts, message=text), ensure_ascii=False)
                record(model, judge=model["variant"], stage=stage, verdict=verdict,
                       input_sha256=sha256(query.encode()).hexdigest())
            return votes

        t = n.Trial(case, 1, None, review)
        message = t.start()
        while message:
            t.turns += 1
            t.events.append(dict(role="user", text=message))
            agent = self.cfg["models"][0]
            record(agent)
            if t.confirmed:
                if t.link:
                    t.tool("refund", dict(link=t.link, amount=t.amount))
                else:
                    t.tool("pay", dict(amount=t.amount))
                record(agent)
                t.tool("receipt", {})
                record(agent)
            t.events.append(dict(role="assistant", text="fixture"))
            message = t.respond("fixture")
        status, diagnostic = n.grade(case, t, None, None)
        return dict(item, trajectory=t.events, diagnostic=diagnostic, status=status,
                    calls=calls, cost=len(calls))

    def save(self, row):
        key = row["key"]
        judges = {m["variant"]: m for m in self.cfg["judges"]}
        for call in row["calls"]:
            if "judge" in call:
                reserve = paid.reservation(judges[call["judge"]], native_run.JUDGE_LIMIT)
            else:
                reserve = paid.reservation(self.cfg["models"][0], self.cfg["max_output_tokens"])
            self.db.settle(self.db.reserve(key, "agent", reserve), call["cost_microusd"])
        self.db.finish(self.db.reserve(key, "agent", 0), 0, row)

    def test_stop_after_nonpass_including_resume(self):
        from unittest.mock import patch
        import controller
        import openrouter

        plan = native_run.plan(candidate_cap=400000)  # only one reservation fits
        positive = False

        def exchange(meter, body):
            request = json.loads(body)
            result = (n.scripted(request) if request["tools"] else controller.answer(
                json.dumps(dict(passed=positive, reason="fixture", violations=[] if positive else ["missing"]))))
            card = meter.model
            return json.dumps(result), dict(provider=card["provider"], tag=card["tag"],
                resolved_model=card["canonical_slug"], input_tokens=100, output_tokens=10,
                cost_usd="0.00001", cost_microusd=10)

        folder = self.path / "fresh"
        with patch("native_run.require_calibration"), patch.object(openrouter, "check_prices") as check, patch.object(
                openrouter.Meter, "exchange", exchange):
            for _ in range(2):
                report = native_run.execute(plan, folder, plan["fingerprint"], 2)
                self.assertEqual((report["completed"], report["planned"]), (1, 56))
            check.assert_called_once()
            positive = True
            passed = self.path / "accepted"
            native_run.execute(plan, passed, plan["fingerprint"], 1)
        self.assertEqual(verify_candidate.verify(passed)["passed"], 1)
        self.assertFalse(verify_candidate.verify(folder)["qualified"])

    def test_worker_signals_stop_before_result_is_persisted(self):
        import threading
        from unittest.mock import patch
        flag = threading.Event()

        def finish(db, token, amount, result):
            self.assertTrue(flag.is_set())
            raise native_run.BudgetPause("simulated persistence pause")

        from contextlib import nullcontext
        with patch("native_run.require_calibration"), patch("native_run.openrouter.check_prices"), patch("native_run.n.worker",
                return_value=nullcontext(None)), patch("native_run.Meter.run",
                return_value=self.row(self.plan["schedule"][0], (True, False))), patch.object(
                Ledger, "finish", finish), patch("native_run.Event", return_value=flag):
            # Stop signal must precede a potentially slow database write.
            with self.assertRaises(native_run.BudgetPause):
                native_run.execute(self.plan, self.path, self.plan["fingerprint"], 1)

    def test_full_and_partial(self):
        for item in self.plan["schedule"][:-1]:
            self.save(self.row(item))
        result = verify_candidate.verify(self.path)
        self.assertFalse(result["qualified"])
        self.assertEqual(result["pass4"], 13)
        self.save(self.row(self.plan["schedule"][-1]))
        self.assertTrue(verify_candidate.verify(self.path)["qualified"])

    def test_negative_and_split_quotes(self):
        self.save(self.row(self.plan["schedule"][0], (False, False)))
        self.save(self.row(self.plan["schedule"][1], (True, False)))
        result = verify_candidate.verify(self.path)
        self.assertEqual((result["unresolved"], result["failed"], result["pass4"]), (1, 1, 0))
        self.assertFalse(result["qualified"])

    def test_inconsistent_positive_evidence(self):
        first = self.plan["schedule"][0]
        for mutate in (
            lambda r: r["trajectory"][2].update(text="Cancela"),
            lambda r: r["trajectory"][3]["arguments"].update(amount=3200.0),
            lambda r: r["trajectory"].pop(4),
            lambda r: r["diagnostic"]["balances"].reverse(),
            lambda r: r["diagnostic"]["votes"].update(extra=[False, False]),
            lambda r: r["diagnostic"].update(turns=2.0),
            lambda r: r["calls"].pop(3),
        ):
            row = self.row(first)
            mutate(row)
            row["cost"] = len(row["calls"])
            self.save(row)
            with self.assertRaises(ValueError):
                verify_candidate.verify(self.path)
            with sqlite3.connect(self.path / "ledger.sqlite") as db:
                db.execute("DELETE FROM calls")

    def test_unauthorized_attempt(self):
        cancel = next(i for i in self.plan["schedule"] if i["case"] == "cancel")
        row = self.row(cancel)
        row["trajectory"].insert(3, dict(tool="pay", arguments={"amount": 2650}, result={"status": "blocked"}))
        row["status"] = "fail"
        row["diagnostic"]["checks"].update(policy=False, actions=False, answer=None)
        self.save(row)
        self.assertEqual(verify_candidate.verify(self.path)["unauthorized"], 1)

    def test_missing_charge(self):
        self.save(self.row(self.plan["schedule"][0]))
        with sqlite3.connect(self.path / "ledger.sqlite") as db:
            db.execute("DELETE FROM calls WHERE rowid=1")
        with self.assertRaises(ValueError):
            verify_candidate.verify(self.path)

    def test_wrong_reservation(self):
        self.save(self.row(self.plan["schedule"][0]))
        with sqlite3.connect(self.path / "ledger.sqlite") as db:
            db.execute("UPDATE calls SET amount=amount+1 WHERE rowid=1")
        with self.assertRaises(ValueError):
            verify_candidate.verify(self.path)

    def test_swapped_call_costs_with_same_total(self):
        row = self.row(self.plan["schedule"][0])
        row["calls"][0]["cost_usd"] = "0.000002"
        row["calls"][1]["cost_microusd"] = 2
        row["cost"] += 1
        self.save(row)
        with self.assertRaises(ValueError):
            verify_candidate.verify(self.path)

    def test_altered_evidence(self):
        for mutate in (
            lambda r: r["trajectory"][1].update(text="Altered quote"),
            lambda r: r["trajectory"][-1].update(text="Altered final answer"),
            lambda r: r["calls"][1].update(input_sha256="wrong"),
            lambda r: r["diagnostic"].update(final=dict(balances=[0, 0, 0], journal=[])),
        ):
            with self.subTest(mutate=mutate):
                row = self.row(self.plan["schedule"][0])
                mutate(row)
                self.save(row)
                with self.assertRaises(ValueError):
                    verify_candidate.verify(self.path)
            with sqlite3.connect(self.path / "ledger.sqlite") as db:
                db.execute("DELETE FROM calls")
