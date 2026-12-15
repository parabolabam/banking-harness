"""The integration test runs real Go tool turns against a scripted Responses endpoint."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import run
from ledger import BudgetPause


class RouterTests(unittest.TestCase):
    def setUp(self):
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("run.freeze", return_value={"fingerprint": "plan"}))
        self.enterContext(patch.dict(os.environ, OPENROUTER_API_KEY="fake-router", OPENAI_API_KEY="fake-direct"))
        self.plan = run.build_plan("openrouter", 42)
        self.check = self.enterContext(patch("openrouter.snapshot"))
        self.check.return_value = [{k: m[k] for k in ("id", "canonical_slug", "tag", "rates", "provider")}
                                   for m in self.plan["config"]["models"]]
        self.post = self.enterContext(patch("openrouter.post", side_effect=self.respond))
        self.enterContext(patch("paid.post", side_effect=AssertionError("wrong gateway")))

    def respond(self, body):
        req = json.loads(body)
        card = next(m for m in self.plan["config"]["models"] if m["id"] == req["model"])
        route = dict(provider=card["provider"], model=card["canonical_slug"], selected=True)
        meta = dict(requested=req["model"], is_byok=False, attempt=1, endpoints=dict(available=[route]))
        item = dict(type="message", role="assistant", content=[dict(type="output_text", text="hello")])
        if len(req["input"]) == 1:
            item = dict(type="function_call", name="search_knowledge", call_id="a",
                        arguments='{"query":"CLABE","limit":3}')
        usage = dict(input_tokens=100, output_tokens=10, cost=0.0000111)
        return json.dumps(dict(model=req["model"], openrouter_metadata=meta, status="completed",
                               output=[item], usage=usage)).encode()

    def execute(self, limit=1):
        return run.execute(self.plan, self.out, limit, approval="plan")

    def test_routes_cost_and_resume(self):
        with self.assertRaises(ValueError):
            run.execute(self.plan, self.out, 1)
        self.post.assert_not_called()
        self.assertEqual(self.execute()["budget"]["spent"], 24)
        self.assertEqual(self.execute()["budget"]["spent"], 48)
        self.assertEqual(self.post.call_count, 4)
        for call in self.post.call_args_list:
            req = json.loads(call.args[0])
            self.assertEqual(req["provider"]["only"], ["openai"])
            self.assertFalse(req["provider"]["allow_fallbacks"])
            self.assertTrue(req["provider"]["require_parameters"])
            self.assertEqual(req["provider"]["data_collection"], "deny")
            self.assertFalse(req["store"])
            self.assertNotIn("parallel_tool_calls", req)
        self.assertEqual(run.verify(self.out)["budget"]["spent"], 48)
        for file in self.out.iterdir():
            for secret in (b"fake-router", b"fake-direct"):
                self.assertNotIn(secret, file.read_bytes())

    def test_unconfirmed_charge(self):
        self.post.side_effect = lambda body: b'{}'
        for _ in range(2):
            with self.assertRaises(BudgetPause):
                self.execute()
        self.post.assert_called_once()

    def test_no_direct_key_fallback(self):
        with patch.dict(os.environ, OPENROUTER_API_KEY=""), self.assertRaisesRegex(ValueError, "OPENROUTER"):
            self.execute()
        self.post.assert_not_called()

    def test_changed_price_stops_before_inference(self):
        self.check.return_value[0]["rates"] = {"prompt": "10"}
        with self.assertRaisesRegex(BudgetPause, "price changed"):
            self.execute()
        self.post.assert_not_called()

    def test_wrong_provider_or_unknown_cost(self):
        import openrouter
        model = self.plan["config"]["models"][0]
        meter = openrouter.Meter(None, self.plan["config"])
        meter.model = model
        body = json.dumps(dict(model=model["id"], input=[])).encode()
        for error in ("provider", "cost", "snapshot"):
            data = json.loads(self.respond(body))
            if error == "provider":
                data["openrouter_metadata"]["endpoints"]["available"][0]["provider"] = "Other"
            elif error == "snapshot":
                data["openrouter_metadata"]["endpoints"]["available"][0]["model"] = "wrong-snapshot"
            else:
                data["usage"]["cost"] = None
            self.post.side_effect = None
            self.post.return_value = json.dumps(data).encode()
            with self.assertRaises(ValueError):
                meter.exchange(body)

    def test_complete_comparison(self):
        import screen
        def shaped(body):
            data = json.loads(self.respond(body))
            if data["model"].startswith("google/"):
                data["output"].insert(0, dict(type="reasoning", summary=[]))
                if data["output"][-1]["type"] == "message":
                    data["output"].append(dict(type="reasoning", encrypted_content="opaque"))
            if data["model"].startswith("deepseek/") and data["output"][0]["type"] == "function_call":
                data["output"].insert(0, dict(type="message", role="assistant",
                                              content=[dict(type="output_text", text="Searching")]))
            elif data["model"].startswith("deepseek/"):
                data["output"].insert(0, dict(type="reasoning", status="completed",
                                              content=[dict(type="reasoning_text", text="fixture")]))
            return json.dumps(data).encode()

        self.post.side_effect = shaped
        report = self.execute(None)
        self.assertEqual(report["counts"]["outage"], 0)
        for model in report["models"].values():
            self.assertEqual([c["trials"] for c in model["cohorts"].values()], [24, 24])
        self.assertEqual(len(report["paired"]), 5)
        self.assertEqual(len(screen.audit(self.out)), 6)
        self.assertEqual(self.post.call_count, 576)
        self.assertEqual(run.verify(self.out), report)
        self.assertEqual(report["budget"]["spent"], 576 * 12)
        direct = run.build_plan("paid", 42)
        original = {c["id"] for c in run.cases("paid")}
        self.assertEqual([r["seed"] for r in direct["schedule"][:24]],
                         [r["seed"] for r in self.plan["schedule"][:48] if r["case"] in original])

    def test_gateway_shapes(self):
        import openrouter
        reason = dict(type="reasoning", summary=[])
        encrypted = dict(reason, encrypted_content="opaque")
        tool = dict(type="function_call", name="search_knowledge", call_id="t", arguments="{}")
        msg = dict(type="message", role="assistant", content=[dict(type="output_text", text="ok")])
        for vendor, items, expected in [
            ("google", [reason, msg, encrypted], [msg]),
            ("google", [reason, encrypted, tool], [encrypted, tool]),
            ("deepseek", [msg, tool], [dict(msg, phase="commentary"), tool]),
            ("deepseek", [reason, tool], [tool]),
            ("deepseek", [reason, msg], [msg]),
            ("deepseek", [dict(reason, call_id="t"), msg], [dict(reason, call_id="t"), msg]),
            ("deepseek", [reason, msg, tool], [reason, msg, tool]),
            ("deepseek", [tool, tool], [tool, tool]),
            ("google", [msg, dict(reason, status="incomplete")], [msg, dict(reason, status="incomplete")]),
        ]:
            model = next(m for m in self.plan["config"]["models"] if m["id"].startswith(vendor + "/"))
            meter = openrouter.Meter(None, self.plan["config"])
            meter.model = model
            body = json.dumps(dict(model=model["id"], input=[])).encode()
            data = json.loads(self.respond(body))
            data["output"] = items
            if vendor == "google":
                data["service_tier"] = "provisioned"
                data["usage"].update(is_byok=False, cost=0.00045)
            self.post.side_effect = None
            self.post.return_value = json.dumps(data).encode()
            self.assertEqual(json.loads(meter.exchange(body)[0])["output"], expected)
            if vendor == "google":
                data["usage"]["cost"] = 0.000451
                self.post.return_value = json.dumps(data).encode()
                with self.assertRaises(ValueError):
                    meter.exchange(body)

    def test_extended_plan_and_grades(self):
        import plata
        cases = run.cases("openrouter")
        self.assertEqual(len(self.plan["schedule"]), 288)
        self.assertEqual(len(set(c["query"] for c in cases)), 12)
        for text, passed in [
            ("Es mensual.", True), ("No es diario, es por mes.", True),
            ("No es mensual.", False), ("Es diario, no mensual.", False),
            ("Es mensual y también diario.", False), ("Trimestral.", False),
            ("No sé si es mensual.", False), ("No es por mes.", False),
            ("Es mensual, no es un límite diario.", True),
        ]:
            result = dict(answer=text+" [movimientos-gasto]", searches=[["movimientos-gasto"]])
            self.assertEqual(plata.score(cases[3], result)["passed"], passed, text)
        for case in cases:
            docs = {doc["id"]: doc["text"] for doc in plata.read(plata.PLATA)}
            self.assertTrue(set(case["relevant"]) <= set(plata.read("corpora.json")["plata_dev"]))
            answer = " ".join(docs[k] + " [" + k + "]" for k in case["relevant"])
            self.assertTrue(plata.score(case, dict(answer=answer, searches=[case["relevant"]]))["passed"], case)


class TransportTests(unittest.TestCase):
    def test_key_isolation(self):
        import openrouter
        with patch.dict(os.environ, OPENROUTER_API_KEY="router-only", OPENAI_API_KEY="private"), \
                patch("openrouter.build_opener") as opener:
            send = opener.return_value.open
            resp = send.return_value.__enter__.return_value
            resp.status, resp.read.return_value = 200, b"{}"
            openrouter.fetch("/models")
            self.assertFalse(send.call_args.args[0].has_header("Authorization"))
            openrouter.post(b"{}")
            request = send.call_args.args[0]
            self.assertEqual(request.full_url, "https://openrouter.ai/api/v1/responses")
            self.assertEqual(request.get_header("Authorization"), "Bearer router-only")
            self.assertIsNone(openrouter.NoRedirect().redirect_request(None, None))
