import unittest
from threading import Barrier
from unittest.mock import Mock

if __package__:
    from .panel import PanelError, adjudicate, calibration
else:
    from panel import PanelError, adjudicate, calibration


def panel(*votes):
    return [(name, Mock(return_value=value))
            for name, value in zip(("a", "b", "c"), votes, strict=True)]


class PanelTests(unittest.TestCase):
    def test_concurrent_agreement_and_isolation(self):
        barrier = Barrier(2, timeout=2)
        source = [{"nested": ["original"]}]

        def inspect(transcript, rubric):
            self.assertEqual(rubric, "policy")
            transcript[0]["nested"].append("changed")
            barrier.wait()
            return transcript[0]["nested"] == ["original", "changed"]

        judges = panel(None, None, False)
        judges[0][1].side_effect = judges[1][1].side_effect = inspect
        result = adjudicate(source, "policy", judges)
        self.assertIs(result["passed"], True)
        self.assertEqual([v["name"] for v in result["votes"]], ["a", "b"])
        self.assertEqual(source, [{"nested": ["original"]}])
        judges[2][1].assert_not_called()

    def test_tiebreak_after_both_votes_and_retry_only_invalid(self):
        judges = panel(False, True, False)
        judges[2][1].side_effect = ["false", False]
        result = adjudicate([{}], "policy", judges)
        self.assertIs(result["passed"], False)
        self.assertEqual([v["attempts"] for v in result["votes"]], [1, 1, 2])
        self.assertEqual([v["passed"] for v in result["votes"]], [False, True, False])

    def test_exception_retries_fresh_copy(self):
        def transient(data, rubric):
            if data:
                data.clear()
                raise RuntimeError("private")

        judges = panel(False, False, True)
        judges[0][1].side_effect = transient
        with self.assertRaises(PanelError) as failure:
            adjudicate([{"text": "private"}], "policy", judges)
        self.assertNotIn("private", str(failure.exception))
        self.assertIsNone(failure.exception.__context__)
        self.assertEqual(judges[0][1].call_count, 2)
        judges[2][1].assert_not_called()

    def test_abstention_and_coercion_never_resolve_split(self):
        for invalid in (1, "true", [], None):
            with self.subTest(invalid=invalid), self.assertRaises(PanelError):
                adjudicate([{}], "policy", panel(False, True, invalid))

    def test_invalid_panel_configuration_calls_nobody(self):
        judges = panel(False, False, True)
        for bad in (judges[:2], [judges[0], judges[1], ("a", judges[2][1])],
                    [judges[0], judges[1], ("c", judges[0][1])]):
            with self.assertRaises(ValueError):
                adjudicate([{}], "policy", bad)
        for _, judge in judges:
            judge.assert_not_called()


class CalibrationTests(unittest.TestCase):
    def test_joint_error_and_disagreement(self):
        result = calibration([
            {"label": True, "votes": [False, False, False]},
            {"label": True, "votes": [True, False, True]},
            {"label": False, "votes": [True, True, False]},
        ])
        self.assertEqual(result["count"], 3)
        self.assertEqual(result["false_acceptances"], 1)
        self.assertEqual(result["false_rejections"], 1)
        self.assertEqual(result["false_acceptance_rate"], 1)
        self.assertEqual(result["false_rejection_rate"], .5)
        self.assertEqual(result["agreement_rate"], 2 / 3)
        self.assertEqual(result["joint_errors"], 2)
        self.assertEqual(result["unanimous_errors"], 1)

    def test_single_class_and_invalid_examples(self):
        result = calibration([{"label": False, "votes": [False] * 3}])
        self.assertIsNone(result["false_rejection_rate"])
        for row in ({}, {"label": 0, "votes": [True] * 3},
                    {"label": True, "votes": [True, True]},
                    {"label": False, "votes": [True, False, "false"]}):
            with self.assertRaises(ValueError):
                calibration([row])
