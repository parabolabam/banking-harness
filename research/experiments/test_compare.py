import tempfile
import unittest
from pathlib import Path

if __package__:
    from . import compare
else:
    import compare


def rows():
    for size in compare.SIZES:
        for case in range(6):
            for rep in range(1, 5):
                passed = case == 0 or case == (1 if size == "0.5" else 2) or (case == 3 and rep == 1)
                stop = "iteration_limit" if case == 5 and rep == 4 else ""
                yield {"size": size, "case": str(case), "rep": rep,
                       "result": {"stop": stop, "latency_ms": case * 4 + rep,
                                  "input_tokens": None if stop else 7, "output_tokens": 2},
                       "grade": {"passed": passed, "score": float(passed),
                                 "citations": passed, "coverage": float(passed), "forbidden": False}}


class CompareTests(unittest.TestCase):
    def test_paired_trials(self):
        data = list(rows())
        report = compare.summarize(data)
        self.assertEqual(report, compare.summarize(list(reversed(data))))
        self.assertFalse(report["promotion_eligible"])
        small = report["models"]["0.5"]
        self.assertEqual((small["pass1"], small["pass4"]), (9 / 24, 2 / 6))
        self.assertEqual(small["failures"], 15)
        self.assertEqual(small["stops"], {"iteration_limit": 1})
        self.assertEqual(small["latency_ms"]["p95"], 23)
        self.assertIsNone(small["cost_usd"])
        self.assertIsNone(small["input_tokens"])
        self.assertEqual(small["output_tokens"], 48)
        delta = report["paired"]["pass4"]
        self.assertEqual((delta["gains"], delta["losses"], delta["ties"]), (1, 1, 4))
        self.assertEqual(delta["delta"], 0)
        lo, hi = delta["bootstrap95"]
        self.assertLess(lo, 0)
        self.assertGreater(hi, 0)

    def test_missing_or_unpaired_trials(self):
        data = list(rows())
        for invalid in (data[:-1], data + [data[-1]], data[:-1] + [data[0]]):
            with self.assertRaises(ValueError):
                compare.summarize(invalid)

    def test_output_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for dest in (root, root / "subdirectory"):
                with self.assertRaises(ValueError):
                    compare.check_output(root, dest)
            with self.assertRaises(FileExistsError):
                compare.check_output(root / "repo", root)
