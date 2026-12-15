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

    def test_transport_prefix(self):
        import json
        import openrouter
        model = "anthropic/claude-haiku-5.5"
        prefix = dict(type="reasoning", status="completed", content=[dict(type="reasoning_text", text="fixture")])
        message = dict(type="message", status="completed", role="assistant",
                       content=[dict(type="output_text", text="Unrelated greeting")])
        for first, second in [(prefix,message), (dict(prefix,status="incomplete"),message),
                              (dict(prefix,encrypted_content="opaque"),message),
                              (dict(prefix,call_id="x"),message), (prefix,dict(message,role="user")),
                              (prefix,dict(message,status="incomplete")), (prefix,dict(message,phase="commentary"))]:
            envelope = dict(status="completed", output=[first,second], usage=dict(cost=1))
            raw = json.dumps(envelope).encode()
            actual = json.loads(openrouter.normalize(raw,model))
            if first == prefix and second == message:
                envelope["output"] = [message]
            self.assertEqual(actual,envelope)
            self.assertEqual(openrouter.normalize(raw,"openai/gpt-6-luna"),raw)

    def test_one_route(self):
        import native_run
        p = native_run.plan("anthropic/claude-haiku-5.5@low:anthropic")
        self.assertEqual(len(p["schedule"]),16)
        self.assertEqual(len(p["config"]["models"]),1)
        with self.assertRaises(ValueError):
            native_run.plan("unknown")

    def test_remaining(self):
        import native_run
        pilot = native_run.plan()
        rest = native_run.plan(remaining=True)
        self.assertEqual(len(rest["schedule"]), 80)
        self.assertEqual(len({s["key"] for s in rest["schedule"]}), 80)
        self.assertEqual(rest["config"], pilot["config"])
        self.assertEqual(rest["prompt"], pilot["prompt"])
        self.assertEqual(rest["tools"], pilot["tools"])
        self.assertEqual(pilot["cases"] + rest["cases"], finance.cases())
        self.assertFalse({s["case"] for s in rest["schedule"]} & {s["case"] for s in pilot["schedule"]})
