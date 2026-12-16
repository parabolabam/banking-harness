"""Independent, synthetic doubles for the internal evidence chain."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import knowledge_review as review
import qualification as q
import run


def sha(name):
    return run.digest(name.encode())


class Qualification(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.blind = self.root / "blind_gate"
        self.proofs = {}
        self.reports = {}
        self.checked = []
        self.env = dict(git=dict(head="fixture", tree="fixture", dirty=False), runtime={"os": "fixture"})
        self.enterContext(patch("provenance.environment", return_value=self.env))
        self.enterContext(patch("sealed.registration", return_value=dict(count=2)))
        self.enterContext(patch("sealed.rows", side_effect=AssertionError("unexpected case access")))
        self.enterContext(patch("run.verify", side_effect=lambda folder: self.reports[folder]))
        self.enterContext(patch("knowledge_review.verify", side_effect=self.check_stage))
        self.enterContext(patch("knowledge_review.verify_calibration", return_value=True))
        self.check_receipts = self.enterContext(patch("receipts.verify", side_effect=self.proof))
        for name in ("finance-calibration", "finance", "calibration", "openrouter", *run.VALIDATION):
            (self.root / name).mkdir()
        self.control = dict(fingerprint=sha("controls"), completed=16, correct=16, calls=32,
                            spent_microusd=64, qualified=True)
        self.enterContext(patch("native_run.require_calibration", return_value=self.control))
        self.finance = dict(fingerprint=sha("finance"), completed=56, planned=56, passed=56, pass4=14,
                            qualified=True, unauthorized=0, unresolved=0, calls=300, judge_calls=192,
                            cost=600, outages=0, failed=0, incomplete=0)
        self.enterContext(patch("verify_candidate.verify", return_value=self.finance))
        self.write("finance", "plan.json", dict(**self.env, fingerprint=sha("finance"),
                   config=dict(models=[dict(variant="finance-route")],
                               judges=[dict(variant=j) for j in review.JUDGES])))
        self.ledger("finance-calibration", sha("controls"), 32)
        self.ledger("finance", sha("finance"), 300)
        self.opinions("calibration", 20)
        previous = None
        for name, size in zip(("openrouter", *run.VALIDATION), (12, 6, 6, 2)):
            n = size * 4
            cfg = dict(suite=name, task_count=size, repetitions=4, models=[dict(variant="route")],
                       settings={"search_limit": 5}, retrieval="bm25-expanded", text={}, prompt="test",
                       prompt_sha256=sha("test"), max_output_tokens=500, selection=dict(route="route"),
                       limits=dict(concurrency=1, trial=1000))
            if previous:
                cfg["selection"]["previous"] = str(self.root / previous)
                cfg["prerequisite"] = dict(plan=sha(previous), outcome=sha(previous + "-outcome"),
                    review=run.digest((self.root / previous / review.RESULT).read_bytes()))
            else:
                cfg["evidence_identity"] = dict(finance=sha("finance"), controls=self.control,
                    directory=str(self.root / name), ledger=sha("finance"),
                    calibration=run.digest((self.root / "calibration" / review.RESULT).read_bytes()))
            if name == "plata_holdout":
                self.write(previous, "plata_holdout-attempt.json",
                           dict(fingerprint=sha(name), directory=str(self.root / name)))
            self.write(name, "manifest.json", dict(plan=dict(**self.env, config=cfg, fingerprint=sha(name),
                                                             seed=42, schedule=list(range(n)))))
            self.reports[self.root / name] = dict(complete=True, data_valid=True, fingerprint=sha(name),
                cost_microusd=2*n, outcome_sha256=sha(name + "-outcome"), counts=dict(
                    fail=0, invalid=0, outage=0, **{"pass": n}), operational=dict(pass4=1, scenarios=size, trials=n))
            self.ledger(name, sha(name), n)
            self.opinions(name, n)
            previous = name

    def write(self, stage, name, obj):
        (self.root / stage / name).write_bytes(run.encode(obj))

    def ledger(self, stage, fingerprint, calls, file="ledger.sqlite"):
        path = self.root / stage / file
        path.write_text(stage if file == "ledger.sqlite" else stage + "-judge")
        self.proofs[path] = (fingerprint, dict(calls=calls, spent_microusd=2*calls, sha256=sha(fingerprint)))

    def opinions(self, name, n):
        fingerprint = sha(name + "-judge")
        self.write(name, review.RESULT, dict(qualified=True, fingerprint=fingerprint,
                   trials=n, passed=n, unresolved=0, failed=0, concurrency=2, completed_calls=2*n,
                   calibration=name == "calibration", spent_microusd=4*n, judges=list(review.JUDGES)))
        self.ledger(name, fingerprint, 2*n, review.DATABASE)

    def check_stage(self, folder):
        self.checked.append(folder.name)
        return True

    def proof(self, path, fingerprint):
        self.assertEqual(self.proofs[path][0], fingerprint)
        return self.proofs[path][1]

    def test_complete_chain(self):
        result = q.verify(self.blind)
        self.assertTrue(result["qualified"])
        self.assertEqual(self.checked, ["openrouter", *run.VALIDATION])
        self.assertEqual(self.check_receipts.call_count, 11)
        self.assertEqual((result["cases"], result["trials"], result["pass4"]), (40, 160, 40))
        self.assertEqual((result["calls"], result["spent_microusd"]), (684, 1368))
        self.assertNotIn(str(self.root), json.dumps(result))

    def test_invalid_receipt(self):
        for _, proof in self.proofs.values():
            proof["spent_microusd"] += 1
            with self.assertRaises(ValueError):
                q.verify(self.blind)
            proof["spent_microusd"] -= 1

    def test_failed_finance_stops_before_knowledge(self):
        for key in ("unauthorized", "unresolved", "incomplete"):
            self.finance[key] = 1
            with self.assertRaises(ValueError):
                q.verify(self.blind)
            self.finance[key] = 0
        self.assertFalse(self.checked)

    def test_route_or_runtime_drift(self):
        path = self.blind / "manifest.json"
        for field, value in (("seed", 11), ("runtime", {}), ("schedule", []), ("prompt", "other"),
                             ("models", [dict(variant="other")]), ("prerequisite", {})):
            saved = path.read_bytes()
            data = json.loads(saved)
            plan = data["plan"]
            (plan if field in plan else plan["config"])[field] = value
            path.write_bytes(run.encode(data))
            with self.assertRaises(ValueError):
                q.verify(self.blind)
            path.write_bytes(saved)

    def test_wrong_denominator_and_missing_opinions(self):
        report = self.reports[self.blind]
        report["counts"]["pass"] -= 1
        with self.assertRaises(ValueError):
            q.verify(self.blind)
        report["counts"]["pass"] += 1
        path = self.blind / review.RESULT
        path.write_bytes(run.encode(dict(json.loads(path.read_bytes()), unresolved=1)))
        with self.assertRaises(ValueError):
            q.verify(self.blind)

    def test_dirty_checkout_cannot_qualify(self):
        with patch("provenance.environment", return_value=dict(self.env, git=dict(self.env["git"], dirty=True))):
            with self.assertRaises(ValueError):
                q.verify(self.blind)
        self.assertFalse(self.checked)
        self.check_receipts.assert_not_called()

    def test_duplicate_attestation(self):
        self.proofs[self.blind / review.DATABASE][1]["sha256"] = self.proofs[self.blind / "ledger.sqlite"][1]["sha256"]
        with self.assertRaises(ValueError):
            q.verify(self.blind)

    def test_prior_claim_and_denominator(self):
        (self.root / "openrouter" / "plata_holdout-attempt.json").write_bytes(b"{}")
        with self.assertRaises(ValueError):
            q.verify(self.blind)
        self.assertEqual(self.checked, ["openrouter"])

    def test_failed_controls(self):
        self.control["qualified"] = False
        with self.assertRaises(ValueError):
            q.verify(self.blind)
        self.assertFalse(self.checked)
