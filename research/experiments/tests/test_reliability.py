import unittest
import native_run as r
import strict_calibration as c


class Reliability(unittest.TestCase):
    def test_gate(self):
        f = r.plan(candidate_cap=1000000)
        self.assertEqual(len(set(x["key"] for x in f["schedule"])), 56)
        self.assertEqual(f["config"]["limits"]["total"], 1000000)
        self.assertEqual(r.plan(candidate_cap=1600000)["config"]["limits"]["total"], 1600000)
        for amount in (0, -1, 1600001, True):
            with self.assertRaises(ValueError):
                r.plan(candidate_cap=amount)

    def test_calibration(self):
        self.assertEqual(list(r.JUDGE_TEXT["format"]["schema"]["properties"]), ["reason","violations","passed"])
        self.assertTrue(any(ref.get("available")==9124 and expected for _,ref,_,expected in c.examples()))
        self.assertTrue(any(ref.get("outcome")=="cancelled" and not expected for _,ref,_,expected in c.examples()))
