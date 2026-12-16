import unicodedata
import unittest

import banking
import plata


class KnowledgeContract(unittest.TestCase):
    case = dict(required=["activ", "aplicación"], forbidden=["solo en tienda"], relevant=["azul"])

    def result(self, text):
        return dict(answer=text + " [azul]", searches=[["azul"]], stop="")

    def test_accented_imperative_preserves_historical_grade(self):
        result = self.result("Actívala desde la aplicación.")
        self.assertFalse(plata.original_score(self.case, result)["passed"])
        self.assertTrue(plata.score(self.case, result)["passed"])
        self.assertTrue(plata.score(self.case, self.result(
            unicodedata.normalize("NFD", "Actívala desde la aplicación.")))["passed"])
        for text in ("Actívala desde la aplicación solo en tienda.", "Actívala desde la aplicación [otra]."):
            self.assertFalse(plata.score(self.case, self.result(text))["passed"])

    def test_negated_capability_needs_review(self):
        for text in ("La activación desde la aplicación es imposible.",
                     "Es imposible activarla desde la aplicación.",
                     "No la puedes activar desde la aplicación.",
                     "No podrás activar la tarjeta desde la aplicación.",
                     "No es posible, por ahora, activarla desde la aplicación.",
                     "La activación no es posible desde la aplicación."):
            with self.subTest(text=text):
                grade = plata.score(self.case, self.result(text))
                self.assertFalse(grade["passed"])
                self.assertTrue(grade["needs_review"])
        text = "Si no es posible entrar, pide ayuda. Activa la tarjeta desde la aplicación."
        self.assertTrue(plata.score(self.case, self.result(text))["passed"])

    def test_paired_answers_compare_canonically_but_keep_exact_evidence(self):
        case = dict(expected=[("móvil", ["azul"]), ("12", ["azul"])])
        turns = [self.result("mo\u0301vil"), self.result("12")]
        self.assertTrue(banking.score(case, dict(turns=turns))["passed"])
        turns[0]["searches"] = [["otro"]]
        self.assertFalse(banking.score(case, dict(turns=turns))["passed"])
        turns[0] = self.result("movil")
        self.assertFalse(banking.score(case, dict(turns=turns))["passed"])

    def test_native_search_precedes_final_message(self):
        for prompt in (plata.instruction(), banking.instruction()):
            self.assertIn("search_knowledge exactly once", prompt)
            self.assertIn("message", prompt)

    def test_plan_fingerprints_transport_and_reviewed_policy(self):
        import run
        from unittest.mock import patch

        with patch("run.freeze", return_value={"fingerprint": "offline"}):
            config = run.build_plan("banking", 19)["config"]
        self.assertTrue(config["prompt"].startswith(banking.PROMPT.read_text().strip()))
        self.assertEqual(config["prompt"], banking.instruction())
        self.assertEqual(config["prompt_sha256"], run.digest(banking.instruction().encode()))
