import copy
import unittest

import case_critic as critic
from review_pairs import decide


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.docs, self.cases = critic.load(paired=True)
        self.key = critic.digest(critic.blind(self.cases[0]))
        packet = critic.packet(self.docs, self.cases)
        self.vote = dict(digest=packet["digest"], reviews={
            critic.digest(critic.blind(c)): dict(answers=copy.deepcopy(c["expected"]), concerns=[])
            for c in self.cases})
        self.attack = copy.deepcopy(self.vote)

    def run_panel(self):
        return decide(self.docs, self.cases, self.vote, self.attack)

    def test_clean(self):
        report = self.run_panel()
        self.assertEqual(len(report["cleared_pairs"]), 6)
        self.assertTrue(report["ready_for_human_signoff"])
        self.assertFalse(report["promotion_eligible"])

    def test_concern_holds_both_members(self):
        self.attack["reviews"][self.key]["concerns"] = ["unclear"]
        report = self.run_panel()
        self.assertFalse(report["ready_for_human_signoff"])
        self.assertEqual(report["held_pairs"], [["paired-01", "paired-02"]])
        self.assertEqual(len(report["cleared_pairs"]), 5)

    def test_dissent_and_stale_reviews(self):
        self.vote["reviews"][self.key]["answers"][0][0] = "2500"
        self.assertEqual(self.run_panel()["findings"]["blind"]["paired-01"]["disagreements"], [1])
        self.attack["digest"] = "stale"
        with self.assertRaises(ValueError):
            self.run_panel()

    def test_incomplete_or_malformed(self):
        for change in (dict(answers=[]), dict(concerns=[""]), dict(answers=[["a","id"],["b",["n1"]]])):
            self.attack = copy.deepcopy(self.vote)
            self.attack["reviews"][self.key].update(change)
            with self.assertRaises(ValueError):
                self.run_panel()

    def test_author_key_bound_to_report(self):
        old = self.run_panel()
        self.cases[0]["expected"][0][0] = "2500"
        new = self.run_panel()
        self.assertNotEqual(old["draft_digest"], new["draft_digest"])
        self.assertFalse(new["ready_for_human_signoff"])
        self.assertEqual(new["cleared_pairs"], [])

    def test_reviews_are_bound_to_separate_draft_documents(self):
        original, _ = critic.load()
        self.assertNotEqual(original, self.docs)
        self.assertEqual(critic.banking.DOCS.name, "banking_docs.json")
        with self.assertRaises(ValueError):
            decide(original, self.cases, self.vote, self.attack)
