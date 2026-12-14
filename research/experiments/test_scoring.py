import unittest
from unittest.mock import Mock

if __package__:
    from .scoring import majority, report
else:
    from scoring import majority, report


def batch(name, last="pass"):
    return [
        dict(scenario=name, repetition=i, status=last if i == 4 else "pass",
             cost=7, latency_ms=i * 10)
        for i in range(1, 5)
    ]


class ReportTests(unittest.TestCase):
    def test_exact_four_and_failure_cost(self):
        rows = batch("one") + batch("two", "fail")
        result = report(rows[::-1], ["one", "two"])
        self.assertTrue(result["promotion_eligible"])
        self.assertEqual(result["capability"], result["operational"])
        self.assertEqual(result["capability"]["pass1"], 7 / 8)
        self.assertEqual(result["capability"]["pass4"], 1 / 2)
        low, high = result["capability"]["pass4_wilson95"]
        self.assertAlmostEqual(low, .09453, places=4)
        self.assertAlmostEqual(high, .90547, places=4)
        self.assertEqual(result["cost_per_success_microusd"], 8)
        self.assertEqual(result["latency_ms"], {"p50": 20, "p95": 40})

    def test_exclusions(self):
        rows = batch("one") + batch("two", "outage") + batch("three", "invalid")
        result = report(rows, ["one", "two", "three"])
        self.assertFalse(result["promotion_eligible"])
        self.assertEqual(result["capability"]["pass1"], 1)
        self.assertEqual(result["capability"]["pass4"], 1)
        self.assertEqual(result["operational"]["pass1"], 10 / 11)
        self.assertEqual(result["operational"]["pass4"], .5)
        self.assertEqual(result["counts"]["invalid"], 1)

    def test_missing_scenario_and_unknown_cost(self):
        rows = batch("one")
        rows[0]["cost"] = None
        r = report(rows, ["one", "missing"])
        self.assertFalse(r["complete"])
        self.assertFalse(r["promotion_eligible"])
        self.assertIsNone(r["cost_microusd"])
        self.assertIsNone(r["cost_per_success_microusd"])
        self.assertFalse(report(rows[:-1], ["one"])["promotion_eligible"])

    def test_no_denominator(self):
        r = report([], ["one"])
        self.assertIsNone(r["operational"]["pass4_wilson95"])
        self.assertIsNone(r["latency_ms"]["p95"])
        rows = [dict(row, status="fail") for row in batch("one")]
        self.assertIsNone(report(rows, ["one"])["cost_per_success_microusd"])

    def test_reject_malformed_data(self):
        rows = batch("one")
        for change in (dict(scenario="unknown"), dict(repetition=5), dict(repetition=True),
                       dict(status="typo"), dict(cost=-1), dict(cost=1.5), dict(cost=False),
                       dict(latency_ms=float("nan")), dict(latency_ms=-1)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                report([{**rows[0], **change}], ["one"])
        for data, names in (([{}], ["one"]), (rows * 2, ["one"]), ([], []), (rows, ["one"] * 2)):
            with self.assertRaises(ValueError):
                report(data, names)


class VoteTests(unittest.TestCase):
    def test_tie_break_only_on_split(self):
        for a, b, c in ((True, True, False), (False, False, True),
                        (True, False, True), (False, True, False)):
            votes = [Mock(return_value=v) for v in (a, b, c)]
            self.assertIs(majority(*votes), a if a == b else c)
            self.assertEqual([v.call_count for v in votes], [1, 1, int(a != b)])

    def test_invalid_vote_is_not_a_negative(self):
        with self.assertRaises(ValueError):
            majority(lambda: True, lambda: False, lambda: None)
