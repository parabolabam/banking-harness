import unittest
import native_run as r


class FullPlan(unittest.TestCase):
    def test_complete_budget(self):
        plan = r.plan(full=True)
        self.assertEqual(len(set(t["key"] for t in plan["schedule"])), 112)
        limits = plan["config"]["limits"]
        self.assertEqual(limits["total"], 3000000 - 201191)
        self.assertEqual(limits["roles"]["agent"], limits["total"])
        self.assertEqual(r.plan()["config"]["limits"]["total"], 500000)
        for args in (dict(remaining=True), dict(legacy=True), dict(variant="x")):
            with self.assertRaises(ValueError):
                r.plan(full=True, **args)
