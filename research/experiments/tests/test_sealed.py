"""Use independent fixtures for both validation gates."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import plata
import run
import sealed


class SealedTests(unittest.TestCase):
    def test_order_and_absent_registration(self):
        self.assertEqual(run.VALIDATION["blind_gate"], "nu_gate")
        with patch.object(sealed, "BLIND", None), self.assertRaises(ValueError):
            run.cases("blind_gate")

    def test_independent_registration_without_content_access(self):
        record = sealed.registration("blind_gate")
        self.assertEqual(record["version"], "blind-v2")
        self.assertGreaterEqual(record["count"], 6)
        for kind in ("cases", "docs"):
            self.assertRegex(record[kind], r"^[0-9a-f]{64}$")
            self.assertNotEqual(record[kind], sealed.NU[kind])

    def test_each_read_requires_a_matching_hash(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict("os.environ", BANKING_BLIND_DIR=str(root)))
        cases = [{"id": "q"}]
        docs = [{"id": "doc", "text": "fixture"}]
        hashes = {}
        for name, rows in (("cases", cases), ("docs", docs)):
            data = json.dumps(rows).encode()
            (root / (name + ".json")).write_bytes(data)
            hashes[name] = hashlib.sha256(data).hexdigest()
        self.enterContext(patch.object(sealed, "BLIND", dict(version="fixture", count=1, **hashes)))
        self.assertEqual(run.cases("blind_gate"), cases)
        self.assertEqual(json.loads(plata.corpus("blind_gate", root / "copy").read_bytes()), docs)
        (root / "docs.json").write_text("[]")
        with self.assertRaises(ValueError):
            plata.corpus("blind_gate", root / "copy")
        (root / "cases.json").write_text("[]")
        with self.assertRaises(ValueError):
            run.cases("blind_gate")

    def test_incomplete_finance_blocks_development(self):
        with patch("verify_candidate.verify", return_value={"qualified": False}):
            with self.assertRaises(ValueError):
                sealed.finance(Path("/fixture"))

    def test_nu_registration_without_content_access(self):
        for kind in ("cases", "docs"):
            self.assertRegex(sealed.registration("nu_gate")[kind], r"^[0-9a-f]{64}$")

    def test_substitute_evidence_fails(self):
        with patch("run.prerequisites", return_value={"finance": "different"}):
            with self.assertRaises(ValueError):
                run.check_evidence({"evidence_identity": {"finance": "original"}}, Path("/fixture"))

    def test_failed_calibration_blocks_development(self):
        with patch("native_run.require_calibration"), patch("sealed.finance"), patch("knowledge_review.verify_calibration", return_value=False):
            with self.assertRaises(ValueError):
                run.prerequisites(Path("/fixture/dev"))

    def test_blind_before_nu_never_reads_cases(self):
        with patch("sealed.rows", side_effect=AssertionError("early access")):
            with self.assertRaisesRegex(ValueError, "preceding"):
                run.build_plan("blind_gate", 11, route="openai/gpt-6-luna@low:openai", cap=100000)

    def test_single_claim_across_copied_predecessors(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(sealed, "REGISTRY", root / "registry"))
        cfg = dict(suite="nu_gate", cohort=dict(cases="a" * 64),
                   selection=dict(previous=str(root)))
        plan = dict(config=cfg, fingerprint="test")
        out = root / "out"
        with self.assertRaises(ValueError):
            sealed.claim(plan, out, verify=True)
        run.claim_gate(plan, out)
        sealed.claim(plan, out, verify=True)
        with self.assertRaises(ValueError):
            run.claim_gate(plan, out)
        cfg["selection"]["previous"] = str(root / "copy")
        with self.assertRaises(ValueError):
            run.claim_gate(plan, root / "second")
        with self.assertRaises(ValueError):
            sealed.claim(plan, root / "second", verify=True)

    def test_unselected_batch_also_requires_finance(self):
        plan = dict(config=dict(suite="openrouter"), fingerprint="fixture")
        with patch("run.rebuild", return_value=plan), patch("run.prerequisites", side_effect=ValueError("finance")):
            with self.assertRaisesRegex(ValueError, "finance"):
                run.execute(plan, Path("/fixture"), approval="fixture")

    def test_insufficient_one_shot_budget_never_opens_predecessor(self):
        with patch("sealed.rows", side_effect=AssertionError("early access")):
            with self.assertRaisesRegex(ValueError, "all four"):
                run.build_plan("nu_gate", 11, route="openai/gpt-6-luna@low:openai",
                               cap=100000, previous="/unavailable-predecessor")

    def test_judge_concurrency_follows_calibration_and_each_review(self):
        import knowledge_review as review
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for config, directory in [
                (dict(suite="openrouter"), root / "calibration"),
                (dict(suite="nu_gate", selection=dict(previous=str(root / "regression"))), root / "regression")]:
            directory.mkdir()
            (directory / review.RESULT).write_text('{"concurrency": 2}')
            review.check_workers(root / "dev", config, 2)
            with self.assertRaises(ValueError):
                review.check_workers(root / "dev", config, 3)
