"""Independent controls for the second evaluation protocol."""
from pathlib import Path
from unittest.mock import patch
import unittest

import requalification as q


class Protocol(unittest.TestCase):
    def test_original_groups_and_two_distinct_new_cohorts(self):
        self.assertEqual(q.ORDER, ("calibration", "dev", "plata_holdout", "nu_gate",
                                  "validation_v2", "blind_gate"))
        self.assertEqual(sum(q.SIZES[s] for s in q.ORDER[1:]), 36)
        for key in ("cases", "docs"):
            self.assertEqual(len({r[key] for r in (q.VALIDATION, q.sealed.NU, q.sealed.BLIND)}), 3)

    def test_all_controls_blind_and_balanced(self):
        samples = q.controls()
        self.assertEqual(len(samples), 24)
        self.assertEqual(sum(v for _, v in samples), 12)
        for request, expected in samples:
            self.assertEqual(set(request), {"answer", "support", "question"})
            self.assertIs(type(expected), bool)
        self.assertTrue(set(q.run.digest(q.run.encode(r)) for r in q.review.controls())
                        <= set(q.run.digest(q.run.encode(r)) for r in samples))

    def test_denial_still_needs_both_votes(self):
        labels = [True, False]
        self.assertTrue(q.unanimous(labels, [True, True, False, False]))
        for votes in ([True, False, False, False], [True, True, False], [True, True, False, None],
                      [True, True, False, 0], [True, True, True, True]):
            self.assertFalse(q.unanimous(labels, votes))

    def test_invalid_legacy_row_does_not_get_a_general_exception(self):
        row = dict(status="invalid", grade={"needs_review": True}, result={"stop": ""})
        with patch("evidence_grade.score", return_value=dict(passed=True, source_denial=False)):
            with self.assertRaises(ValueError):
                q.checked_request({}, row, {})
        for status in ("fail", "outage"):
            with patch("evidence_grade.score", return_value=dict(passed=True, source_denial=True)):
                with self.assertRaises(ValueError):
                    q.checked_request({}, dict(row,status=status), {})

    def test_no_access_before_prior_proof(self):
        with patch.object(q, "baseline", side_effect=ValueError("prior proof")), \
             patch.object(q, "cohort", side_effect=AssertionError("sealed read")):
            with self.assertRaisesRegex(ValueError, "prior proof"):
                q.advance(Path("/old"), Path("/new"), "blind_gate")

    def test_independent_vote_replay_and_tamper(self):
        import json
        import sqlite3
        import tempfile
        import controller
        samples = q.controls()
        cfg, fp = q.judge_plan("calibration", "fixture", samples)
        labels = iter(label for _,label in samples for _ in range(2))

        def exchange(meter, body):
            request = json.loads(body)
            self.assertEqual(request["instructions"], q.PROMPT)
            self.assertEqual(set(json.loads(request["input"][0]["content"])), {"answer","support","question"})
            label = next(labels)
            card = meter.model
            vote = dict(passed=label, reason="fixture", violations=[] if label else ["fixture"])
            return json.dumps(controller.answer(json.dumps(vote))).encode(), dict(
                provider=card["provider"], tag=card["tag"], resolved_model=card["id"],
                input_tokens=50, output_tokens=5, cost_usd="0.000002", cost_microusd=2)

        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))/"test"
        with patch("cumulative.available", return_value=2000000), patch("cumulative.preflight"), \
             patch("openrouter.check_prices"), patch.object(q.openrouter.Meter, "exchange", autospec=True,
                                                          side_effect=exchange):
            q.judge(folder, cfg, fp, samples)
        self.assertEqual(q.opinions(folder, cfg, fp, samples), 96)
        with self.assertRaises(ValueError):
            q.opinions(folder, cfg, fp, samples[::-1])
        with self.assertRaises(FileExistsError):
            q.judge(folder, cfg, fp, samples)
        with sqlite3.connect(folder/q.review.DATABASE) as db:
            db.execute("DELETE FROM calls WHERE trial='47'")
        with self.assertRaises(ValueError):
            q.opinions(folder, cfg, fp, samples)

    def test_no_partial_approval_or_early_actor(self):
        import tempfile
        parent = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        (parent/"old").mkdir()
        with patch.object(q, "baseline", return_value={}), patch.object(q, "cohort") as cohort, \
             patch.object(q, "judge") as judge:
            with self.assertRaises(ValueError):
                q.advance(parent/"old", parent/"new", "nu_gate", approval="a"*64)
            with self.assertRaises(ValueError):
                q.advance(parent/"old", parent/"new", "calibration", approval="a"*64)
            cohort.assert_not_called()
            judge.assert_not_called()
