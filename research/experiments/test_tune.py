import json
import tempfile
import unittest
from pathlib import Path

if __package__:
    from . import tune
else:
    import tune


class TuneTests(unittest.TestCase):
    case = {"required": ["límite", "mensual"], "forbidden": ["diario"], "relevant": ["limite-mensual"]}

    def test_exact_citations_and_partial_credit(self):
        def check(text):
            return tune.score(self.case, {"answer": text, "stop": "", "searches": [["limite-mensual"]]})
        self.assertTrue(check("Límite mensual [limite-mensual].")["passed"])
        self.assertFalse(check("Límite mensual [limite-mensual-bis]")["citations"])
        self.assertFalse(check("Límite mensual [limite-mensual] [invented-xyz]")["passed"])
        partial = check("Límite [limite-mensual]")
        self.assertFalse(partial["passed"])
        self.assertEqual(partial["coverage"], .5)
        self.assertGreater(partial["score"], 0)
        self.assertNotIn("mensual", partial["feedback"])
        self.assertEqual(check("Límite mensual y diario [limite-mensual]")["score"], 0)

    def test_corpus_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            for split in ("plata_train", "plata_dev"):
                path = tune.corpus(split, Path(tmp) / "active.json")
                rows = json.loads(path.read_text())
                self.assertEqual([r["id"] for r in rows], tune.read("corpora.json")[split])

    def test_reflection_boundary(self):
        self.assertEqual(tune.candidate("base", "Banco Ejemplo cobra $12."), "base")
        self.assertIn(tune.OPTIONS["A"], tune.candidate("base", "A"))

    def test_model_failures_are_scored_but_outages_are_not_earned(self):
        for reason in ("tool_limit", "iteration_limit", "invalid_tool"):
            grade = tune.score(self.case, {"answer": "", "stop": reason})
            self.assertFalse(grade["passed"])
            self.assertEqual(grade["score"], 0)
            self.assertIn(reason, grade["feedback"])
        self.assertNotIn("provider_error", tune.EARNED_FAILURES)
        self.assertNotIn("rpc_unavailable", tune.EARNED_FAILURES)
