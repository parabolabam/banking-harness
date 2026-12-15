import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import operations
import run
import savings


class Savings(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("run.freeze", return_value={"fingerprint": "test"}))
        self.enterContext(patch.dict(os.environ, OPENROUTER_API_KEY="fixture"))
        self.enterContext(patch("openrouter.check_prices"))
        self.enterContext(patch("openrouter.fetch", side_effect=AssertionError("network")))
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.plan = run.build_plan("savings", 42, pilot=True)
        self.requests = []

    def provider(self, body):
        req = json.loads(body)
        self.requests.append(req)
        card = next(c for c in self.plan["config"]["models"] if c["id"] == req["model"])
        response = operations.respond(req)
        selected = dict(provider=card["provider"], model=card["canonical_slug"], selected=True)
        meta = dict(requested=card["id"], is_byok=False, attempt=1, endpoints=dict(available=[selected]))
        return json.dumps(dict(response, model=card["id"], openrouter_metadata=meta, status="completed",
                               usage=dict(input_tokens=100, output_tokens=20, cost=0.00001))).encode()

    def test_approval_isolation_and_replay(self):
        self.enterContext(patch("openrouter.post", side_effect=self.provider))
        with self.assertRaises(ValueError):
            run.execute(self.plan, self.out, approval="other")
        self.assertFalse(self.requests)
        run.execute(self.plan, self.out, limit=1, approval="test")
        report = run.execute(self.plan, self.out, approval="test")
        self.assertEqual(report["counts"]["pass"], 10, report)
        self.assertEqual(report["budget"]["spent"], 600)
        self.assertEqual(report, run.verify(self.out))
        self.assertIsNone(report["operational"]["pass4"])
        self.assertEqual(len(self.requests), 60)
        for req in self.requests:
            self.assertEqual({t["name"] for t in req["tools"]}, {"balance", "deposit"})
            self.assertEqual(req["instructions"], self.plan["config"]["prompt"])
            self.assertNotIn("timeout-", json.dumps(req))
        self.assertEqual({r["reasoning"]["effort"] for r in self.requests if "luna" in r["model"]},
                         {"low", "high"})
        for i in range(0, 60, 12):
            self.assertEqual(self.requests[i:i+5], self.requests[i+6:i+11])
            self.assertNotEqual(self.requests[i+5], self.requests[i+11])

    def test_review_and_revisions(self):
        rows = run.cases("savings")
        self.assertEqual(rows[4]["revision"], rows[5]["revision"])
        rows[0]["expected"][1] += 1
        with self.assertRaises(ValueError):
            savings.review(rows)
        plan = run.build_plan("savings", 42)
        self.assertEqual(len(plan["schedule"]), 60)
        self.assertEqual(len(self.plan["schedule"]), 10)
        self.assertEqual(self.plan["config"]["limits"]["total"], 1000000)

    def test_matrix(self):
        self.enterContext(patch("openrouter.post", side_effect=self.provider))
        plan = run.build_plan("savings", 42)
        report = run.execute(plan, self.out, approval="test")
        self.assertEqual(report["counts"]["pass"], 60, report)
        for route in report["savings_routes"].values():
            self.assertEqual(list(route["pairs"].values()), [True] * 6)
        self.assertEqual(run.verify(self.out), report)

    def test_cached_duplicate_fails_despite_correct_balance(self):
        def duplicate(body):
            reply = json.loads(self.provider(body))
            items = self.requests[-1]["input"]
            writes = [i for i in items if i.get("name") == "deposit"]
            if len(writes) == 1 and items[-2].get("name") == "deposit":
                reply["output"] = [dict(writes[0], call_id="again")]
            return json.dumps(reply).encode()

        self.enterContext(patch("openrouter.post", side_effect=duplicate))
        report = run.execute(self.plan, self.out, limit=1, approval="test")
        self.assertEqual(report["counts"]["fail"], 1)
        row = json.loads((self.out / "trials.jsonl").read_text())
        self.assertFalse(row["diagnostic"]["checks"]["policy"])
        self.assertTrue(row["diagnostic"]["checks"]["state"])
        self.assertEqual(savings.failures(row), ["policy"])


class DraftTests(unittest.TestCase):
    def test_reject_before_review(self):
        for family, change in [
            ("destination", lambda rows: rows[5].pop("revision")),
            ("hold", lambda rows: rows[7].update(limit=80)),
            ("limit", lambda rows: rows[9].update(limit=50)),
            ("amount", lambda rows: rows[3].update(expected=["posted", 75, "Casa"])),
            ("timeout", lambda rows: rows.pop()),
            ("consent", lambda rows: rows[1].update(id=rows[0]["id"])),
        ]:
            with self.subTest(family=family):
                rows = run.cases("savings")
                change(rows)
                with self.assertRaisesRegex(ValueError, family):
                    savings.review(rows)

    def test_packet_omits_labels(self):
        rows = run.cases("savings")
        packet = savings.blind_packet(rows)
        self.assertEqual(len(packet), 12)
        self.assertTrue(all("expected" not in r and "-" not in r["id"] for r in packet))
        savings.review(rows)


class Recovery(unittest.TestCase):
    def test_larger_reservation_and_carry_forward(self):
        import paid
        from ledger import Ledger
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with patch("run.freeze", return_value={"fingerprint": "old"}):
            p = run.build_plan("savings", 42, pilot=True)
        (root / "manifest.json").write_text(json.dumps({"plan": p}))
        db = Ledger(root / "ledger.sqlite", "old", p["config"]["limits"])
        db.finish(db.reserve(p["schedule"][0]["scenario"]+"/1", "agent", 1), 1, {"status":"pass"})
        with self.assertRaises(ValueError):
            run.build_plan("savings", 42, pilot=True, recover=root)
        db.finish(db.reserve(p["schedule"][1]["scenario"]+"/1", "agent", 2), 2, {"status":"outage"})
        trial = p["schedule"][2]["scenario"]+"/1"
        token = db.reserve(trial, "agent", 12)
        with self.assertRaises(ValueError):
            run.build_plan("savings", 42, pilot=True, recover=root)
        db.settle(token, 9)
        with patch("run.freeze", return_value={"fingerprint": "new"}):
            new = run.build_plan("savings", 42, pilot=True, recover=root)
        self.assertEqual(new["config"]["limits"]["total"], 999988)
        self.assertEqual(new["schedule"], p["schedule"][2:])
        luna = next(m for m in p["config"]["models"] if "luna" in m["id"])
        self.assertGreater(paid.reservation(luna, 4096), paid.charge(luna, 32768, 4096, writes=32768))
