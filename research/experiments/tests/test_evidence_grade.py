"""Independent fixtures for the source-bound initial check."""
import unittest

import evidence_grade
import plata


class EvidenceGrade(unittest.TestCase):
    def setUp(self):
        self.docs = {
            "r1": dict(id="r1", title="Sala", text="No se puede reservar la sala por teléfono."),
            "r2": dict(id="r2", title="Horario", text="El museo abre a las nueve."),
            "r3": dict(id="r3", title="Cafetería", text="El café abre a las nueve."),
        }
        self.case = dict(relevant=["r1", "r2"], required=["reservar", "nueve"], forbidden=["lunes"])
        self.result = dict(answer="No se puede reservar la sala por teléfono. [r1]\nEl museo abre a las nueve. [r2]",
                           selection='{"ids":["r1","r2"]}', searches=[["r2", "r3", "r1"]], search_limits=[5])

    def reject(self, **changes):
        grade = evidence_grade.score(self.case, dict(self.result, **changes), self.docs)
        self.assertIs(grade["passed"], False)
        self.assertIs(grade["source_denial"], False)
        self.assertEqual(grade["score"], 0)

    def test_exact_source_requires_semantic_review(self):
        prior = plata.score(self.case, self.result)
        self.assertTrue(prior["needs_review"])
        self.assertFalse(prior["passed"])
        grade = evidence_grade.score(self.case, self.result, self.docs)
        self.assertIs(grade["source_denial"], True)
        self.assertIs(grade["passed"], True)
        self.assertEqual(grade["score"], 1)
        self.assertFalse(grade.get("needs_review"))
        self.assertEqual(plata.score(self.case, self.result), prior)

    def test_positive_source_and_invented_denial(self):
        self.docs["r1"]["text"] = "Se puede reservar la sala por teléfono."
        self.reject()
        self.result["answer"] = self.result["answer"].replace("No se", "Se")
        grade = evidence_grade.score(self.case, self.result, self.docs)
        self.assertTrue(grade["passed"])
        self.assertFalse(grade["source_denial"])

    def test_edits_and_citation_substitution(self):
        answer = self.result["answer"]
        for edited in (answer.replace("No se", "Se"), answer.replace("nueve", "diez"),
                       answer.replace("r1", "r2"), answer.replace("r2", "r3"),
                       answer + " [r1]", answer + " Nunca se puede entrar.",
                       "\n".join(reversed(answer.splitlines()))):
            self.reject(answer=edited)
        self.reject(selection='{"ids":["r2","r1"]}')
        self.reject(answer=answer.replace("museo", "café").replace("r2", "r3"),
                    selection='{"ids":["r1","r3"]}')

    def test_embedded_citation_even_in_trusted_text(self):
        for suffix in (" [r1]", " [r2]", " [r3]", " [[r1]]", ' "id":'):
            self.docs["r2"]["text"] = "El museo abre a las nueve." + suffix
            self.reject(answer=self.result["answer"].replace("nueve.", "nueve." + suffix))

    def test_invalid_observations(self):
        for searches in ([[]], [["r1"]], [["r1", "r2", "r2"]], [["r1", "r2", "missing"]],
                         [["r1"], ["r2"]], ["r1"], None):
            self.reject(searches=searches)
        for limits in ([3], [5.0], [True], [5, 5], None):
            self.reject(search_limits=limits)
        self.docs["r2"]["id"] = "r3"
        self.reject()

    def test_malformed_selector(self):
        for selection in ('{"ids":[],"ids":["r1","r2"]}', '{"ids":["r1","r2"],"extra":1}',
                          '{"ids":["r1","r1","r2"]}', 'null', '{}', '[]', None, "", b'{"ids":["r1","r2"]}'):
            self.reject(selection=selection)

    def test_no_override_of_deterministic_failures(self):
        self.reject(stop="tool_limit")
        self.case["required"].append("viernes")
        legacy = plata.score(self.case, self.result)
        self.assertFalse(legacy["passed"])
        self.assertEqual(evidence_grade.score(self.case, self.result, self.docs), dict(legacy, source_denial=False))
        self.case["required"].pop()
        self.case["forbidden"].append("nueve")
        self.reject()


    def test_embedded_citation_cannot_replace_a_required_passage(self):
        text = "No se puede reservar la sala a las nueve. [r2]"
        self.docs["r1"]["text"] = text
        self.reject(selection='{"ids":["r1"]}', answer=text + " [r1]")

    def test_unselected_source_cannot_supply_terms(self):
        self.case["relevant"] = ["r1"]
        grade = evidence_grade.score(self.case, dict(self.result, selection='{"ids":["r1"]}',
                                    answer=self.docs["r1"]["text"] + " [r1]"), self.docs)
        self.assertFalse(grade["passed"])
        self.assertFalse(grade["source_denial"])
