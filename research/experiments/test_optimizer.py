import json
import tempfile
import unittest
from pathlib import Path

if __package__:
    from .optimizer import optimize
else:
    from optimizer import optimize


class OptimizerTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)
        self.calls = []
        self.reflections = []

    def run_search(self, budget, improve=True):
        def evaluate(prompt, example):
            self.calls.append((prompt, example))
            return float(prompt == "improved"), example["id"]

        def reflect(prompt):
            self.reflections.append(prompt)
            return "improved" if improve else "wrong"

        return optimize([{"id": "train-only"}], [{"id": "val-private"}],
                        "start", evaluate, reflect, budget, 4, self.path)

    def test_evolution(self):
        result = self.run_search(4)
        self.assertEqual(result["best_prompt"], "improved")
        self.assertEqual(result["parents"][1], [0])
        self.assertEqual(result["val_scores"], [0.0, 1.0])
        self.assertEqual(len(self.calls), result["metric_calls"])
        self.assertEqual(len(self.calls), 4)
        self.assertIn("train-only", self.reflections[0])
        self.assertNotIn("val-private", self.reflections[0])
        self.assertEqual(result, json.loads((self.path / "optimization.json").read_text()))

    def test_reject_weak_candidates_within_budget(self):
        result = self.run_search(6, False)
        self.assertEqual(result["best_prompt"], "start")
        self.assertLessEqual(len(self.calls), 6)

    def test_budget_rejected_before_scoring(self):
        with self.assertRaises(ValueError):
            self.run_search(0)
        self.assertFalse(self.calls)

    def test_disjoint(self):
        with self.assertRaisesRegex(ValueError, "disjoint"):
            optimize([{"id": 1}], [{"id": 1}], "start", None, None, 6, 1, self.path)

    def test_seed_only_budget(self):
        result = self.run_search(1)
        self.assertEqual(result["best_prompt"], "start")
        self.assertEqual(result["metric_calls"], 1)
        self.assertFalse(self.reflections)
