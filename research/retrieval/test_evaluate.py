import unittest
from evaluate import score


class MetricTests(unittest.TestCase):
    def test_two_relevant_passages(self):
        self.assertEqual(score(["a","x","b","y"], ["x","y"]), (0,0.5,0.5))

    def test_cutoff_and_empty(self):
        for ranked in ([],list("abcdef")):
            self.assertEqual(score(ranked, ["f"]), (0,0,0))

    def test_known_first_hit(self):
        self.assertEqual(score(["a","b"], ["a"]), (1,1,1))

    def test_no_duplicate_hits(self):
        with self.assertRaises(ValueError):
            score(["a","a"], ["a"])
