"""Acceptance controls for matched banking documents."""
import copy
import unittest

import case_critic
import evidence
import banking


class EvidenceTests(unittest.TestCase):
    def test_identical_dialogues_changed_answers(self):
        cases = evidence.cases()
        self.assertEqual(len(cases), 24)
        for a, b in zip(cases[:12], cases[12:], strict=True):
            self.assertEqual(case_critic.blind(a), case_critic.blind(b))
            self.assertNotEqual(a['expected'][1][0], b['expected'][1][0])
            for source, target in ((a, b), (b, a)):
                result = dict(turns=case_critic.transcript(source))
                self.assertTrue(evidence.score(source, result)['passed'])
                self.assertFalse(evidence.score(target, result)['passed'])

    def test_format_never_rescues_strict_grade(self):
        case = evidence.cases()[0]
        turns = case_critic.transcript(case)
        turns[1]['answer'] = 'la app [n1]'
        grade = evidence.score(case, dict(turns=turns))
        self.assertFalse(grade['passed'])
        self.assertTrue(grade['format_only'])
        for answer in ('no la app [n1]', 'la app [n2]', 'la app [n1] [n2]', 'la app [n1] o teléfono'):
            turns[1]['answer'] = answer
            self.assertFalse(evidence.score(case, dict(turns=turns))['format_only'])

    def test_corrupted_or_missing_review(self):
        docs, cases = evidence.world('a')
        with self.assertRaises(ValueError):
            evidence.check_review('a', docs[:-1], cases)
        altered = copy.deepcopy(cases)
        altered[0]['expected'][1][0] = 'sucursal'
        with self.assertRaises(ValueError):
            evidence.check_review('a', docs, altered)

    def test_shortcuts_with_correct_citations(self):
        self.assertEqual(evidence.controls(), dict(reference=24, reuse_a=12, ignore_history=12, injected=0,
                                                   complete_evidence_pairs=0, complete_history_pairs=0))

    def test_controls(self):
        for name in ('a', 'b'):
            docs, cases = evidence.world(name)
            audit = case_critic.inspect(docs, cases)
            self.assertTrue(audit['ready_for_review'], audit)
            self.assertEqual(audit['mutations'], 144)
            self.assertFalse(audit['mutation_failures'])


class PlanTests(unittest.TestCase):
    def test_matched_schedule(self):
        import run
        from unittest.mock import patch
        with patch("run.freeze", return_value={"fingerprint": "fake"}):
            plan = run.build_plan("evidence", 42)
        trials = plan["schedule"]
        self.assertEqual(len(trials), 480)
        first = trials[:10]
        self.assertEqual({t["size"] for t in first if "luna" in t["size"]},
                         {"openai/gpt-6-luna@low:openai", "openai/gpt-6-luna@high:openai"})
        self.assertEqual(len({(r["size"], r["case"][0]) for r in first}), 10)
        self.assertEqual(len({r["seed"] for r in first}), 1)
        self.assertEqual(len({(r["scenario"], r["repetition"]) for r in trials}), len(trials))
        self.assertEqual(len({r["seed"] for r in trials}), 48)

    def test_costs_and_replay(self):
        import run
        import screen
        import openrouter
        import tempfile
        import os
        import json
        from pathlib import Path
        from unittest.mock import patch
        from evidence_fixture import Fixture

        out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("run.freeze", return_value={"fingerprint": "fake"}))
        self.enterContext(patch.dict(os.environ, OPENROUTER_API_KEY="fixture-key"))
        self.enterContext(patch("openrouter.check_prices"))
        self.enterContext(patch("openrouter.fetch", side_effect=AssertionError("network forbidden")))
        plan = run.build_plan("evidence", 42)
        fixture = Fixture(plan)
        self.enterContext(patch("openrouter.post", side_effect=fixture.respond))
        with self.assertRaises(ValueError):
            run.execute(plan, out, approval="wrong")
        self.assertEqual(fixture.calls, 0)
        run.execute(plan, out, 8, approval="fake")
        self.assertEqual(fixture.calls, 32)
        self.assertFalse(run.verify(out)["complete"])
        report = run.execute(plan, out, approval="fake")
        self.assertEqual(report["counts"]["pass"], 480)
        self.assertEqual(fixture.calls, 1920)
        self.assertEqual(report["budget"]["spent"], fixture.calls*12)
        self.assertEqual(run.verify(out), report)
        self.assertEqual(len(screen.audit(out)), 5)
        self.assertGreater(fixture.distractors, 0)
        for comparison in report["paired"].values():
            self.assertEqual(comparison["pass1"]["ties"], 6)
        for model in report["models"].values():
            self.assertEqual(model["evidence_pairs"]["perfect"], 12)
            self.assertEqual(model["history_pairs"]["perfect"], 12)
        self.assertEqual(run.execute(plan, out, approval="fake"), report)
        self.assertEqual(fixture.calls, 1920)

    def test_pilot_cannot_expand_or_claim_reliability(self):
        import run
        import screen
        import tempfile
        import os
        from pathlib import Path
        from unittest.mock import patch
        from evidence_fixture import Fixture
        self.enterContext(patch("run.freeze", return_value={"fingerprint": "pilot"}))
        self.enterContext(patch.dict(os.environ, OPENROUTER_API_KEY="fixture-key"))
        self.enterContext(patch("openrouter.check_prices"))
        plan = run.build_plan("evidence", 42, pilot=True)
        self.assertEqual(len(plan["schedule"]), 10)
        self.assertEqual(plan["config"]["limits"]["total"], 1000000)
        out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        fixture = Fixture(plan)
        self.enterContext(patch("openrouter.post", side_effect=fixture.respond))
        report = run.execute(plan, out, approval="pilot")
        self.assertEqual(fixture.calls, 40)
        self.assertTrue(report["complete"])
        self.assertFalse(report["promotion_eligible"])
        self.assertIsNone(report["operational"]["pass4"])
        self.assertTrue(all(r["both_passed"] for r in screen.audit(out).values()))
        self.assertEqual(run.verify(out), report)
        with self.assertRaises(ValueError):
            run.execute(run.build_plan("evidence", 42), out, approval="pilot")
        self.assertEqual(fixture.calls, 40)
