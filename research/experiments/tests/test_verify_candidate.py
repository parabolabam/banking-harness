import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from ledger import Ledger
import native_finance as n
import native_run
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
                record(model, judge=model["variant"], stage=stage, verdict=verdict)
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
        for _ in row["calls"]:
            self.db.settle(self.db.reserve(key, "agent", 1), 1)
        self.db.finish(self.db.reserve(key, "agent", 0), 0, row)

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
