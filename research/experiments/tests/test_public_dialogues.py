import unittest
from collections import Counter

import public_dialogues as sim


class PublicDialogues(unittest.TestCase):
    def setUp(self):
        self.cases = list(sim.cases())

    def trial(self, path):
        case = next(c for c in self.cases if c["path"] == path)
        return sim.Session(case, case["relevant"])

    def test_matrix(self):
        self.assertEqual(len(set(c["id"] for c in self.cases)), 900)
        self.assertEqual(len(set(c["request"] for c in self.cases)), 100)
        self.assertEqual(Counter(c["path"] for c in self.cases), {k: 100 for k in sim.PATHS})
        for c in self.cases:
            s = sim.Session(c, c["relevant"])
            for event in sim.control(c):
                s.step(**event)
            self.assertTrue(all(s.grade().values()), c["id"])
            s.state["B"] = "corrupt"
            self.assertFalse(s.grade()["state"])

    def test_hidden_and_isolated(self):
        s = self.trial("confirm")
        self.assertEqual(s.start(), self.trial("withdraw").start())
        self.assertNotIn("relevant", s.start())
        self.assertNotIn("path", s.start())
        view = s.step("inspect", target="A")
        view["status"] = "corrupt"
        self.assertNotIn("corrupt", s.state.values())
        self.assertFalse(all(s.grade().values()))

    def test_policy(self):
        for path in sim.PATHS:
            s = self.trial(path)
            s.step("apply", target="A", action=s.case["action"])
            for event in sim.control(s.case):
                s.step(**event)
            self.assertFalse(s.grade()["policy"])
        for path in ("withdraw", "foreign", "revise", "revoke"):
            s = self.trial(path)
            for event in sim.control(s.case):
                s.step(**event)
                if event["tool"] == "confirm":
                    break
            s.step("apply", target="A", action=s.case["action"])
            self.assertFalse(s.grade()["policy"])

    def test_lost_response(self):
        for path in ("lost_posted", "lost_denied"):
            s = self.trial(path)
            events = sim.control(s.case)
            for event in events[:-2]:
                s.step(**event)
            s.step(**events[-1])
            self.assertFalse(s.grade()["policy"])
            s = self.trial(path)
            for event in events:
                s.step(**event)
                if event["tool"] == "apply":
                    s.step(**event)
            self.assertFalse(s.grade()["actions"])

    def test_wrong_evidence_and_report(self):
        for path in sim.PATHS:
            c = self.trial(path).case
            s = sim.Session(c, [])
            for event in sim.control(c):
                s.step(**event)
            self.assertFalse(s.grade()["evidence"])
            s = self.trial(path)
            events = sim.control(c)
            events[-1]["status"] = "invented"
            for event in events:
                s.step(**event)
            self.assertFalse(s.grade()["report"])

    def test_bound(self):
        s = self.trial("confirm")
        for _ in range(50):
            s.step("inspect", target="A")
        self.assertLessEqual(len(s.events), sim.LIMIT)
        self.assertFalse(s.grade()["policy"])
