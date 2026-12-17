"""Use a private temporary fixture with no provider or validation inputs."""
from contextlib import contextmanager
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import controller
import frozen_actor as actor
import knowledge_sources as sources
import openrouter
import paid
import sealed


class FrozenActor(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.out = self.root / "actor"
        self.enterContext(patch.dict("os.environ", OPENROUTER_API_KEY="fixture"))
        self.enterContext(patch.object(sealed, "REGISTRY", self.root / "claims"))
        self.enterContext(patch("cumulative.available", return_value=2000000))
        self.preflight = self.enterContext(patch("cumulative.preflight"))
        self.prices = self.enterContext(patch.object(openrouter, "check_prices"))
        self.exchange = self.enterContext(patch.object(openrouter.Meter, "exchange", autospec=True,
                                                       side_effect=self.reply))
        self.enterContext(patch.object(actor.local, "agent", self.agent))
        self.cases = [dict(id="q", query="¿Código?", relevant=["a"], required=["código"], forbidden=[])]
        self.docs = [dict(id="a", title="Clave", text="No puedes compartir el código.", url="https://example.org")]
        cfg = openrouter.settings()
        self.card = cfg["models"][0]
        self.cap = 4 * paid.reservation(self.card, cfg["max_output_tokens"])
        cfg.update(models=[self.card], suite="validation_v2", prompt=sources.PROMPT,
                   cohort=dict(version="fixture", count=1, cases="b"*64, docs="c"*64), repetitions=4)
        cfg["limits"].update(total=self.cap, roles={"agent": self.cap})
        variant = self.card["variant"]
        self.plan = dict(config=cfg, seed=1729, data=actor.run.digest(actor.run.encode([self.cases,self.docs])), schedule=[
            dict(size=variant, case="q", scenario=variant + "/q", repetition=r, seed=actor.provenance.trial_seed("paid/1729","q",r)) for r in range(1, 5)])
        self.plan["fingerprint"] = actor.run.digest(actor.run.encode(self.plan))

    @contextmanager
    def agent(self, root, endpoint, model, corpus, prompt, *, meter, search_limit):
        self.assertEqual(json.loads(corpus.read_bytes()), self.docs)
        self.assertEqual((model, prompt, search_limit), (self.card["id"], sources.PROMPT, 5))
        self.assertIsInstance(meter, sources.Selector)

        def ask(query):
            items = [dict(role="user", content=query)]
            items += json.loads(meter(dict(input=items)))["output"]
            items.append(dict(type="function_call_output", call_id="search", output=json.dumps(self.docs)))
            answer = json.loads(controller.parse(meter(dict(input=items, model=model))))["message"]
            return dict(answer=answer, stop="", searches=[["a"]], search_limits=[5], latency_ms=2)
        yield ask

    def reply(self, meter, body):
        self.prices.assert_called_once_with([self.card])
        self.preflight.assert_called_once_with(meter.db, required=self.cap)
        sealed.claim(self.plan, self.out, verify=True)
        return json.dumps(controller.answer('{"ids":["a"]}')).encode(), dict(
            input_tokens=10, output_tokens=3, cost_microusd=1)

    def execute(self, approval=None):
        return actor.execute(self.out, self.plan, self.cases, self.docs, approval or self.plan["fingerprint"])

    def test_preserve_initial_flags_and_serial_charges(self):
        self.execute()
        self.assertEqual({p.name for p in self.out.iterdir()}, {"ledger.sqlite", "trials.jsonl"})
        rows = [json.loads(line) for line in (self.out / "trials.jsonl").read_bytes().splitlines()]
        self.assertEqual(self.exchange.call_count, 4)
        for row, spec in zip(rows, self.plan["schedule"], strict=True):
            self.assertEqual({k: row[k] for k in spec}, spec)
            self.assertEqual(row["status"], "invalid")
            self.assertTrue(row["grade"]["needs_review"])
            self.assertEqual((row["cost"], len(row["calls"]), row["result"]["input_tokens"]), (1, 1, 10))
        with self.assertRaises((FileExistsError, ValueError)):
            self.execute()
        self.out = self.root / "other"
        with self.assertRaises(ValueError):
            self.execute()
        self.assertEqual(self.exchange.call_count, 4)

    def test_invalid_plan_before_preflight(self):
        cfg = self.plan["config"]
        with self.assertRaises(ValueError):
            self.execute("d"*64)
        for target, update in [(cfg, dict(prompt="different")), (cfg["limits"], dict(concurrency=2)),
                               (cfg["limits"], dict(total=self.cap-1)),
                               (self.plan["schedule"][0], dict(repetition=2)),
                               (cfg["cohort"], dict(cases="../outside"))]:
            with self.subTest(update=update), patch.dict(target, update), self.assertRaises(ValueError):
                self.execute()
        self.prices.assert_not_called()
        self.exchange.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_no_claim_on_failed_preflight(self):
        self.prices.side_effect = ValueError("insufficient")
        with self.assertRaises(ValueError):
            self.execute()
        self.assertFalse(sealed.REGISTRY.exists())
        self.assertFalse(self.out.exists())
        self.exchange.assert_not_called()

    def test_reject_mutated_input_and_duplicate_seeds(self):
        for target, update in [(self.cases[0], dict(query="changed")),
                               (self.docs[0], dict(text="different")),
                               (self.plan["schedule"][1], dict(seed=self.plan["schedule"][0]["seed"]))]:
            with patch.dict(target, update), self.assertRaises(ValueError):
                self.execute()
        self.prices.assert_not_called()
        self.assertFalse(self.out.exists())
