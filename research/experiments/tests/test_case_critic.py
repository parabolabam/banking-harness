"""Adversarial checks on the case authoring workflow, without a provider."""
import copy
import json
import unittest
import subprocess

import case_critic as critic


class CaseCriticTests(unittest.TestCase):
    def setUp(self):
        self.docs, self.cases = critic.load()

    def test_baseline_has_no_matched_followups(self):
        audit = critic.inspect(self.docs, self.cases)
        self.assertEqual(audit["unpaired"], [c["id"] for c in self.cases])
        self.assertEqual(audit["distinct_followup_values"], 3)
        self.assertFalse(audit["ready_for_review"])

    def test_review_hides_key_and_requires_independent_evidence(self):
        packet = critic.packet(self.docs, self.cases)
        text = json.dumps(packet)
        for field in ("expected", "topics", "bank-dev-", "turn_passes"):
            self.assertNotIn(field, text)
        self.assertEqual(len(packet["questions"]), 6)
        self.assertNotEqual(packet["digest"], critic.packet(self.docs[:-1], self.cases)["digest"])
        self.assertRaises(ValueError, critic.evaluate, self.docs, self.cases, {"digest": "old"})

    def test_reject_bad_keys_and_duplicate_questions(self):
        for bad in (["4200", ["n0"]], ["4200", ["missing"]], ["CONFLICTO", ["n1"]],
                    ["8888", ["n1"]], ["app", []]):
            changed = copy.deepcopy(self.cases)
            changed[0]["expected"][0] = bad
            self.assertTrue(critic.inspect(self.docs, changed)["errors"], bad)
        self.assertTrue(critic.inspect(self.docs, self.cases + self.cases[:1])["errors"])

    def test_paired_revision(self):
        docs, cases = critic.load(paired=True)
        result = critic.inspect(docs, cases)
        self.assertTrue(result["ready_for_review"], result)
        self.assertEqual(result["matched_pairs"], 6)
        self.assertEqual(result["mutation_failures"], [])
        self.assertGreaterEqual(result["mutations"], 96)
        self.assertEqual(len(cases), 12)

    def test_review_disagreement_and_concerns_are_preserved(self):
        docs, cases = critic.load(paired=True)
        packet = critic.packet(docs, cases)
        reviews = {critic.digest(critic.blind(c)): dict(answers=copy.deepcopy(c["expected"]), concerns=[])
                   for c in cases}
        review = dict(digest=packet["digest"], reviews=reviews)
        self.assertEqual(critic.evaluate(docs, cases, review), {})
        first = reviews[critic.digest(critic.blind(cases[0]))]
        first["answers"][1][0] = "other"
        first["concerns"].append("ambiguous")
        self.assertEqual(critic.evaluate(docs, cases, review),
                         {cases[0]["id"]: dict(disagreements=[2], concerns=["ambiguous"])})
        del reviews[next(iter(reviews))]
        with self.assertRaises(ValueError):
            critic.evaluate(docs, cases, review)

    def test_no_key_when_sources_cannot_be_retrieved(self):
        docs, cases = critic.load(paired=True)
        critic.check_topics(cases)
        cases[0]["topics"][1] = "irrelevant"
        with self.assertRaises(subprocess.CalledProcessError):
            critic.check_topics(cases)

    def test_wrong_product_and_wrong_conflict(self):
        docs, cases = critic.load(paired=True)
        cases[0]["expected"][0] = ["1300", ["n2"]]
        cases[1]["expected"][1] = ["CONFLICTO", ["n1", "n2"]]
        self.assertGreaterEqual(len(critic.inspect(docs, cases)["errors"]), 2)

    def test_format_sensitivity_is_separate_from_registered_grade(self):
        docs, cases = critic.load()
        flags = critic.inspect(docs, cases)["format_review"]
        self.assertIn(dict(case="bank-dev-01", turn=2, variant="la app"), flags)
        self.assertIn(dict(case="bank-dev-01", turn=1, variant="4200 pesos"), flags)
