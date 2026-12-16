"""Gate checks use only independent temporary cases and simulated approvals."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import run

ROUTE = "openai/gpt-6-luna@low:openai"


class KnowledgeRoute(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("run.freeze", side_effect=lambda root, files, cfg, seed:
                                dict(fingerprint=run.digest(run.encode(cfg)))))
        files = {}
        for stage, count in (("openrouter", 12), ("plata_holdout", 6), ("nu_gate", 6)):
            files[stage] = self.root / (stage + ".json")
            files[stage].write_text(json.dumps([dict(id=f"{stage}-{i}", query="¿Canal?",
                relevant=["azul"], required=["chat"], forbidden=["correo"]) for i in range(count)]))
        self.enterContext(patch.dict(run.SUITES, files))

    def plan(self, suite="openrouter", **kwargs):
        return run.build_plan(suite, 11, route=ROUTE, cap=100000, **kwargs)

    def test_development_route_is_frozen_and_capped(self):
        full = run.build_plan("openrouter", 11)
        plan = self.plan()
        cfg = plan["config"]
        self.assertEqual(cfg["limits"]["total"], 100000)
        self.assertEqual(cfg["limits"]["roles"], {"agent": 100000})
        self.assertEqual(cfg["settings"]["search_limit"], 5)
        self.assertEqual(cfg["retrieval"], "bm25-expanded")
        self.assertEqual(cfg["limits"]["concurrency"], 1)
        self.assertNotEqual(cfg["prompt"], full["config"]["prompt"])
        self.assertEqual(len(plan["schedule"]), 48)
        self.assertEqual(plan["schedule"], [r for r in full["schedule"] if r["size"] == ROUTE])
        self.assertEqual(run.rebuild(plan), plan)
        self.assertEqual(len(full["schedule"]), 240)
        with self.assertRaises(ValueError):
            run.execute(plan, self.root / "run", approval=full["fingerprint"])

    def test_invalid_selections_and_unapproved_gates(self):
        for route, cap in [(None, 100000), (ROUTE, None), ("unknown", 100000), (ROUTE, True),
                           (ROUTE, 1), (ROUTE, 2000001)]:
            with self.assertRaises(ValueError):
                run.build_plan("openrouter", 11, route=route, cap=cap)
        with patch("run.cases", side_effect=AssertionError("gate read before authorization")):
            for stage in ("plata_holdout", "nu_gate"):
                with self.assertRaises(ValueError):
                    self.plan(stage)

    def test_gate_requires_previous_stage_same_candidate_and_semantic_review(self):
        previous = self.root / "dev"
        previous.mkdir()
        prior = self.plan()
        (previous / "manifest.json").write_bytes(run.encode(dict(plan=prior)))
        (previous / "knowledge-review.json").write_text("{}")
        trial = dict(answer="Chat [azul]", searches=[["azul"]], stop="")
        import plata
        grade = plata.score(run.cases("openrouter")[0], trial)
        trial.update(latency_ms=1, input_tokens=80, output_tokens=12)
        card = prior["config"]["models"][0]
        call = dict(provider=card["provider"], tag=card["tag"], resolved_model=card["id"],
                    input_tokens=80, output_tokens=12, cost_usd="0.00001", cost_microusd=10)
        rows = [dict(**spec, result=trial, grade=grade, status="pass", cost=10, calls=[call],
                     latency_ms=1) for spec in prior["schedule"]]
        budget = dict(spent=480, pending=0, reserved=0)
        def seal():
            (previous / "trials.jsonl").write_bytes(b"".join(map(run.encode, rows)))
            (previous / "report.json").write_bytes(run.encode(run.summarize(prior, rows, budget)))
            (previous / "SHA256SUMS").write_bytes(run.checksums(previous))
        seal()
        self.enterContext(patch("run.check_evidence"))
        review = Mock(return_value=False)
        self.enterContext(patch.dict("sys.modules", knowledge_review=Mock(verify=review, verify_calibration=Mock(return_value=True))))
        with self.assertRaises(ValueError):
            self.plan("plata_holdout", previous=previous)
        review.return_value = True
        with self.assertRaises(ValueError):
            self.plan("nu_gate", previous=previous)
        with self.assertRaises(ValueError):
            run.build_plan("plata_holdout", 11, route=ROUTE.replace("low", "high"),
                           cap=100000, previous=previous)
        with patch("receipts.review", side_effect=ValueError("no authenticated receipts")):
            with self.assertRaisesRegex(ValueError, "no authenticated receipts"):
                self.plan("plata_holdout", previous=previous)
        self.enterContext(patch("receipts.review"))
        plan = self.plan("plata_holdout", previous=previous)
        self.assertEqual(len(plan["schedule"]), 24)
        self.assertEqual(plan, run.rebuild(plan))
        self.assertEqual(plan["config"]["prompt"], prior["config"]["prompt"])
        run.claim_gate(plan, self.root / "gate")
        run.claim_gate(plan, self.root / "gate")
        with self.assertRaises(ValueError):
            run.claim_gate(plan, self.root / "other")
        rows[0]["status"] = "fail"
        seal()
        with self.assertRaises(ValueError):
            run.rebuild(plan)
