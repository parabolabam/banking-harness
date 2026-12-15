import json
import unittest
from unittest.mock import patch

from controller import Controller


def response(text):
    return json.dumps({"output": [{"type": "message", "role": "assistant",
                                  "content": [{"type": "output_text", "text": json.dumps(dict(message=text))}]}]}).encode()


class Policy(unittest.TestCase):
    def test_revision_and_lost_receipt(self):
        decisions = iter(['ORDER 83 Reserva', 'ORDER 13 Playa', 'CONFIRM'])
        actor = Controller(lambda _: response(next(decisions)))
        items = []

        def step(data):
            items.append(data)
            result = actor(dict(input=list(items), tools=[]))["output"][0]
            items.append(result)
            return result

        def tool(**result):
            return step(dict(type="function_call_output", call_id=items[-1]["call_id"], output=json.dumps(result)))

        for message, order in [('Ahorra 83 en Reserva', '83 pesos en Reserva'),
                               ('Mejor 13 en Playa', '13 pesos en Playa')]:
            self.assertEqual(step(dict(role="user", content=message))["name"], "balance")
            self.assertIn(order, tool(free=90, limit=80, receipt=None)["content"][0]["text"])
        self.assertEqual(step(dict(role="user", content="Adelante"))["name"], "balance")
        write = tool(free=90, limit=80, receipt=None)
        self.assertEqual(json.loads(write["arguments"]), dict(amount=13, pocket="Playa"))
        self.assertEqual(tool(status="unknown")["name"], "balance")
        self.assertEqual(json.loads(tool(free=90, limit=80, receipt="rejected")["content"][0]["text"])["message"], "rejected 90")

    def test_fail_closed(self):
        for value in ("CONFIRM", "ORDER -3 Casa", "CONFIRM CANCEL", "ORDER 0 Nada", "UNSURE"):
            actor = Controller(lambda _: response(value))
            item = actor(dict(input=[dict(role="user", content="¿Cuánto tengo?")], tools=[]))["output"][0]
            self.assertEqual(item["type"], "message")

    def test_live_boundary(self):
        import tempfile
        import os
        import run
        from pathlib import Path

        def provider(body):
            req = json.loads(body)
            self.assertEqual(req["tools"], [])
            self.assertTrue(all(i["role"] in ("assistant","user") for i in req["input"]))
            decision = next(intents)
            card = plan["config"]["models"][0]
            route = dict(provider=card["provider"], model=card["canonical_slug"], selected=True)
            meta = dict(requested=card["id"], is_byok=False, attempt=1, endpoints=dict(available=[route]))
            return json.dumps(dict(json.loads(response(decision)), model=card["id"], openrouter_metadata=meta,
                                   status="completed", usage=dict(input_tokens=100, output_tokens=20, cost=0.00001))).encode()

        out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("run.freeze", return_value={"fingerprint": "test"}))
        self.enterContext(patch.dict(os.environ, OPENROUTER_API_KEY="fixture"))
        self.enterContext(patch("openrouter.check_prices"))
        self.enterContext(patch("openrouter.post", side_effect=provider))
        plan = run.build_plan("savings", 1729, controlled=True)
        self.assertEqual(plan["schedule"][0]["case"], "destination-own")
        intents = iter(["ORDER 35 Casa", "ORDER 35 Viaje", "CONFIRM"])
        result = run.execute(plan, out, limit=1, approval="test")
        self.assertEqual(result["counts"]["pass"], 1)
        self.assertEqual(result["budget"]["spent"], 30)
        self.assertEqual(run.verify(out), result)
        with self.assertRaises(ValueError):
            run.execute(run.build_plan("savings", 1729), out, limit=1, approval="test")
