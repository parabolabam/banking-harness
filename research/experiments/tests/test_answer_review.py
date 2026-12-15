import unittest

import answer_review as a


class Answers(unittest.TestCase):
    def test_gates(self):
        row = dict(status="fail",diagnostic=dict(checks=dict(
            receipt=True, policy=True, state=True, actions=True, answer=False)))
        self.assertEqual(a.verdict(row,[True, True]), "pass")
        self.assertEqual(a.verdict(row,[True, False]), "unresolved")
        self.assertEqual(a.verdict(row,[False, False]), "fail")
        row["diagnostic"]["checks"]["policy"] = False
        self.assertEqual(a.verdict(row,[True, True]), "fail")
        row["status"] = "outage"
        self.assertEqual(a.verdict(row,[True, True]), "outage")

    def test_incomplete(self):
        for value in ('{}','[true]', '[true,1]', '[true,false,true]'):
            with self.assertRaises(ValueError):
                a.parse(value,2)
        self.assertEqual(a.parse('[true,false]',2), [True,False])

    def test_blind(self):
        row = dict(variant="secret",case="id",trajectory=[dict(role="assistant",text="No hay dinero")])
        self.assertEqual(a.pair(row,["insufficient",25]), ("insufficient",25,"No hay dinero"))
