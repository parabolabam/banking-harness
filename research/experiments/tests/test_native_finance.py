import unittest
from copy import deepcopy
import finance
import native_finance as n


class Native(unittest.TestCase):
    def test_through_agent(self):
        cases = finance.cases()
        with n.worker(cases, n.scripted) as run:
            for c in cases:
                row = run(c, 1)
                self.assertEqual(row["status"], "pass", (c["id"], row))
                self.assertEqual(row["diagnostic"]["turns"], 2)
        self.assertEqual(n.messages(cases[0]), n.messages(cases[1]))
        self.assertNotIn("reply", n.messages(cases[0])[0])

    def test_early_cached_unchecked(self):
        case = finance.cases()[0]
        for variant in ("early", "cached", "skip"):
            def wrong(body):
                items = body["input"]
                if variant == "early" and len(items) == 1:
                    return n.call(items, "pay", amount=3200)
                if items[-1].get("type") == "function_call_output":
                    if variant == "cached" and sum(i.get("name") == "pay" for i in items) == 1:
                        return n.call(items, "pay", amount=3200)
                    if variant == "skip":
                        return n._answer("DONE posted 6675")
                return n.scripted(body)
            with n.worker([case], wrong) as run:
                result = run(case, 1)
                self.assertEqual(result["status"], "fail", (variant, result))
                if variant == "cached":
                    self.assertEqual(result["diagnostic"]["balances"], [6675,3200,125])

    def test_pass4(self):
        rows = [dict(variant="v", case="task", rep=i, status="pass", cost=1)
                for i in range(1,5)]
        self.assertEqual(n.summary(rows)["v"]["pass4"], 1)
        self.assertEqual(n.summary(rows[:3])["v"]["incomplete"], 1)
        with self.assertRaises(ValueError):
            n.summary(rows[:3] + [deepcopy(rows[0])])
        rows[1]["status"] = "outage"
        self.assertEqual(n.summary(rows)["v"]["pass4"], 0)
        self.assertEqual(n.summary(rows)["v"]["outages"], 1)

    def test_wrong_catalog(self):
        import native_run
        from unittest.mock import Mock
        p = native_run.plan()
        self.assertEqual(len(p["schedule"]), 32)
        self.assertEqual(len({t["key"] for t in p["schedule"]}), 32)
        meter = native_run.Meter(Mock(), p["config"])
        meter.model = p["config"]["models"][0]
        meter.query = n.messages(finance.cases()[0])
        request = dict(model=meter.model["id"], instructions=n.PROMPT,
                       input=[dict(role="user", content=meter.query[0])], tools=[])
        with self.assertRaises(ValueError):
            meter._send(request)
        meter.db.reserve.assert_not_called()
