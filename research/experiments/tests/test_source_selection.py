import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import controller
import knowledge_sources as sources


class Selection(unittest.TestCase):
    def setUp(self):
        self.case = dict(id="case", query="¿Bloqueo?", relevant=["a"], required=["bloque"], forbidden=["email"])
        self.docs = {key: dict(id=key, title=key, text=text, url="https://example.org/" + key)
                     for key, text in [("a", "Bloquea la tarjeta."), ("b", "Usa el chat.")]}
        self.hits = [self.docs["a"]]

    def test_reject_unobserved_duplicate_and_free_text(self):
        for value in ('{"ids":["b"]}', '{"ids":["a","a"]}', '{"ids":[]}', '{"ids":["a"],"ids":["a"]}',
                      '{"ids":["a"],"answer":"Usa el chat."}', '{"ids":[true]}', 'a'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                sources.render(value, self.hits)
        self.assertEqual(sources.render('{"ids":["b","a"]}', list(self.docs.values())),
                         "Usa el chat. [b]\nBloquea la tarjeta. [a]")

    def test_real_search_and_replay(self):
        import plata
        meter = Mock(maximum=128, calls=[], return_value=json.dumps(controller.answer('{"ids":["a"]}')).encode())
        def corpus(split, path):
            path.write_text(json.dumps(list(self.docs.values())))
            return path
        with patch.object(plata, "corpus", corpus), sources.worker("fixture", sources.PROMPT, meter) as actor:
            row = actor(self.case, 1)
        self.assertEqual(row["status"], "pass", row)
        meter.assert_called_once()
        self.assertEqual(row["result"]["search_limits"], [5])
        self.assertEqual(row["result"]["answer"], "Bloquea la tarjeta. [a]")
        row["case"] = "case"
        with tempfile.TemporaryDirectory() as tmp:
            path = corpus("pilot", Path(tmp) / "docs.json")
            cases = {"case": self.case}
            sources.verify(path, cases, [row])
            for change in [dict(answer="Usa el chat. [a]"), dict(selection='{"ids":["b"]}'),
                           dict(searches=[["a", "b"]]), dict(search_limits=[3])]:
                with self.subTest(change=change), self.assertRaises(ValueError):
                    sources.verify(path, cases, [dict(row, result=dict(row["result"], **change))])

    def test_registered_serial_route(self):
        import openrouter
        import plata
        import run
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        dataset = root / "cases.json"
        dataset.write_text(json.dumps([dict(self.case, id=str(i)) for i in range(12)]))
        self.enterContext(patch.dict(run.SUITES, openrouter=dataset))
        self.enterContext(patch.dict("os.environ", OPENROUTER_API_KEY="fixture"))
        self.enterContext(patch("run.check_evidence"))
        self.enterContext(patch("run.freeze", return_value={"fingerprint": "test"}))
        self.enterContext(patch.object(openrouter, "check_prices"))

        def corpus(split, path):
            path.write_text(json.dumps(list(self.docs.values())))
            return path

        def exchange(meter, data):
            request = json.loads(data)
            self.assertEqual(request["text"], sources.FORMAT)
            self.assertEqual(request["tools"], [])
            card = meter.model
            call = dict(provider=card["provider"], tag=card["tag"], resolved_model=card["id"],
                        input_tokens=100, output_tokens=12, cost_usd="0.00001", cost_microusd=10)
            return json.dumps(controller.answer('{"ids":["a"]}')).encode(), call

        self.enterContext(patch.object(plata, "corpus", corpus))
        self.enterContext(patch.object(openrouter.Meter, "exchange", autospec=True, side_effect=exchange))
        plan = run.build_plan("openrouter", 42, route="openai/gpt-6-luna@low:openai", cap=100000)
        out = root / "run"
        report = run.execute(plan, out, 1, approval="test")
        self.assertEqual(report["counts"]["pass"], 1)
        self.assertEqual(report["budget"]["spent"], 10)
        row = json.loads((out / "trials.jsonl").read_bytes())
        self.assertEqual(row["result"]["input_tokens"], 100)
