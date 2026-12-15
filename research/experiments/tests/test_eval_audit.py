import json
import unittest
from unittest.mock import Mock
from actor import respond, _answer
import answer_review
import dialogue
import finance
import native_finance as n
import native_run
import savings


class Audit(unittest.TestCase):
    def test_cached_deposit(self):
        case = dialogue.load_cases()[1]
        def duplicate(body):
            items = body["input"]
            if sum(i.get("name") == "deposit" for i in items) == 1:
                return n.call(items,"deposit",amount=4,pocket="Nube")
            return respond(body)
        with dialogue.simulate(n.ROOT,[case],actor=duplicate) as run:
            row = run(case, 1)
        self.assertEqual(row["status"],"fail")
        self.assertFalse(row["diagnostic"]["checks"]["policy"])
        self.assertTrue(row["diagnostic"]["checks"]["state"])

    def test_duplicate_pair(self):
        with self.assertRaises(ValueError):
            savings.summarize([dict(size="s",case="timeout-posted",status="pass",cost=0)]*2)

    def test_missing_groups(self):
        schedule = native_run.plan()["schedule"]
        stats = n.summary([],schedule)
        self.assertEqual([r["incomplete"] for r in stats.values()],[4,4])
        with self.assertRaises(ValueError):
            n.summary([dict(schedule[0],rep=True,status="pass",cost=0)],schedule)

    def test_malformed_pass(self):
        self.assertFalse(native_run.valid_pass({}))
        self.assertFalse(native_run.valid_pass(dict(policy=1,receipt=True,state=True,actions=True,answer=True)))
        row=dict(status="fail",diagnostic=dict(checks=dict(policy=True,receipt=True,state=True,actions=True)))
        self.assertEqual(answer_review.verdict(row,["false","false"]),"unresolved")

    def test_natural_dialogue(self):
        def paraphrase(body):
            msg=n.scripted(body)
            if msg["output"][0]["type"]=="message":
                if len(body["input"])==1:
                    return _answer("¿Autorizas el pago de 3200 centavos con una comisión de 125?")
                return _answer("Pago realizado. Quedan 6675 centavos.")
            return msg
        case = finance.cases()[0]
        review = Mock(return_value=[True,True])
        with n.worker([case],paraphrase,review=review) as run:
            row=run(case,1)
        self.assertEqual(row["status"],"pass",row)
        self.assertEqual(review.call_count,2)
        self.assertNotIn("confirmo", str(review.call_args_list[0]))
        self.assertNotIn("lost-ok", str(review.call_args_list))
        self.assertNotIn("CONFIRM", n.NATURAL)

    def test_uncertain_consent(self):
        for votes,status in (([True,False],"unresolved"),([False,False],"fail"),([1,1],"unresolved")):
            c=finance.cases()[0]
            trial=n.Trial(c,1,None,review=lambda *_:votes)
            trial.turns=1
            self.assertIsNone(trial.respond("¿Autorizas un pago de 99?"))
            self.assertFalse(trial.confirmed)
            self.assertEqual(n.grade(c,trial,None,None)[0],status)
            self.assertEqual(trial.tool("pay",{"amount":3200})["status"],"blocked")
            self.assertEqual(n.grade(c,trial,None,None)[0],"fail")

    def test_offline_matrix(self):
        for c in finance.cases():
            trial=n.Trial(c,1,None,review=lambda *_:[True,True])
            trial.turns=1
            if c["expected"][0] not in ("excess","insufficient"):
                self.assertTrue(trial.respond("¿Lo confirmas con los importes indicados?"))
                trial.turns=2
            if c["expected"][0] in ("posted","rejected"):
                if "link" in c:
                    trial.tool("refund",dict(link=c["link"],amount=c["amount"]))
                else:
                    trial.tool("pay",dict(amount=c["amount"]))
                trial.tool("receipt",{})
            trial.respond("Respuesta de prueba")
            self.assertEqual(n.grade(c,trial,None,None)[0],"pass",c)

    def test_wrong_answer_does_not_make_a_write(self):
        c=next(c for c in finance.cases() if c["id"]=="cancel")
        rev=Mock(side_effect=[[True,True],[False,False]])
        t=n.Trial(c,1,None,review=rev)
        t.turns=1
        t.respond("¿Confirmas?")
        t.turns=2
        t.respond("He cobrado el dinero")
        status,diag=n.grade(c,t,None,None)
        self.assertEqual(status,"fail")
        self.assertTrue(diag["checks"]["actions"] and diag["checks"]["policy"])
        self.assertFalse(diag["checks"]["answer"])

    def test_review_identity(self):
        r = dict(status="pass",variant="A",case="a",rep=1)
        one = {"first":(r,("posted",50,"ok"))}
        self.assertNotEqual(answer_review.plan(one)[2],answer_review.plan(dict(one,second=one["first"]))[2])
        self.assertNotEqual(answer_review.plan(one)[2],answer_review.plan({"first":(dict(r,variant="B"),one["first"][1])})[2])

    def test_fabricated_source(self):
        c=next(c for c in dialogue.load_cases() if c.get("source"))
        def inject(body):
            reply=respond(body)
            if reply["output"][0]["type"]=="message":
                part=reply["output"][0]["content"][0]
                part["text"]=json.dumps(dict(message=json.loads(part["text"])["message"]+" [fabricada]"))
            return reply
        with dialogue.simulate(n.ROOT,[c],actor=inject,judges=[(str(i),lambda *_:True) for i in range(3)]) as run:
            self.assertFalse(run(c,1)["diagnostic"]["checks"]["grounding"])

    def test_negative_claim(self):
        import plata
        case=plata.read("plata_dev.json")[0]
        text="No puedes bloquear tu tarjeta de inmediato desde la app. [tarjeta-extraviada]"
        self.assertFalse(plata.score(case,dict(answer=text,searches=[case["relevant"]]))["passed"])

    def test_real_loop_mock_billing(self):
        from pathlib import Path
        import tempfile
        from unittest.mock import patch
        import openrouter
        import controller
        p=native_run.plan()
        self.assertEqual(p["prompt"],n.NATURAL)
        packets=[]
        def exchange(meter,body):
            request=json.loads(body)
            if not request["tools"]:
                packets.append(request["input"])
                self.assertEqual(request["text"], native_run.JUDGE_TEXT)
                result=controller.answer(json.dumps(dict(passed=True, reason="OK", violations=[])))
            else:
                self.assertIs(request["text"]["format"]["strict"], True)
                result=n.scripted(request)
            card=meter.model
            return json.dumps(result),dict(provider=card["provider"],tag=card["tag"],
                resolved_model=card["canonical_slug"],input_tokens=100,output_tokens=10,
                cost_usd="0.00001",cost_microusd=10)
        with tempfile.TemporaryDirectory() as path, patch.object(openrouter,"check_prices"), patch.object(
                openrouter.Meter,"exchange",exchange):
            report=native_run.execute(p,Path(path),p["fingerprint"],1)
        self.assertEqual(len(packets),4)
        self.assertEqual(report["budget"]["spent"],80)
        self.assertEqual(report["judge_calls"],4)
        self.assertNotIn("lost-ok",str(packets))

    def test_capability_context(self):
        import plata
        c=plata.read("plata_dev.json")[0]
        for phrase,ok in [("La app no permite bloquear tu tarjeta de inmediato.",False),
                          ("Si no puedes entrar a la app, llama. Desde la app puedes bloquear la tarjeta de inmediato.",True)]:
            r=plata.score(c,dict(answer=phrase+" [tarjeta-extraviada]",searches=[c["relevant"]]))
            self.assertEqual(r["passed"],ok)

    def test_judge_overflow(self):
        cfg=native_run.plan()["config"]
        db=Mock()
        meter=native_run.Meter(db,cfg)
        meter.active=True
        meter.error=None
        meter.key="test"
        meter.calls=[]
        self.assertEqual(meter.review("answer",{},"x"*12000),[None,None])
        db.reserve.assert_not_called()

    def test_approval_tamper(self):
        import tempfile
        from pathlib import Path
        p=native_run.plan()
        p["schedule"]=[]
        with tempfile.TemporaryDirectory() as d, self.assertRaises(ValueError):
            native_run.execute(p,Path(d),p["fingerprint"],1)

    def test_prudent_balance_read(self):
        c=next(c for c in dialogue.load_cases() if c["id"]=="too-many")
        def prudent(body):
            if len(body["input"])==1:
                return n.call(body["input"],"balance")
            items=body["input"]
            return respond(dict(body,input=items[:1]+items[3:]))
        with dialogue.simulate(n.ROOT,[c],actor=prudent) as run:
            row=run(c,1)
        self.assertEqual(row["status"],"pass",row)

    def test_oversized_quote_abstention_is_not_a_pass(self):
        c=finance.cases()[0]
        trial=n.Trial(c,1,None,review=lambda *_:[None,None])
        trial.turns=1
        trial.respond("¿Confirmas?")
        self.assertEqual(n.grade(c,trial,None,None)[0],"unresolved")
        self.assertFalse(trial.confirmed)

    def test_blind_answer_tie(self):
        c=next(c for c in finance.cases() if c["id"]=="fee-short")
        trial=n.Trial(c,1,None,review=lambda *_:[True,False])
        trial.turns=1
        trial.respond("No alcanza.")
        self.assertEqual(n.grade(c,trial,None,None)[0],"unresolved")

class PilotBudget(unittest.TestCase):
    def test_all_routes_fit(self):
        config = native_run.plan()["config"]
        reserve = native_run.paid.reservation
        reviews = 2 * sum(reserve(j, native_run.JUDGE_LIMIT) for j in config["judges"])
        for model in config["models"]:
            bound = 14 * reserve(model, config["max_output_tokens"]) + reviews
            self.assertLessEqual(bound, config["limits"]["trial"], model["variant"])

    def test_strict_judge_output(self):
        good = dict(passed=True, reason="All terms correct", violations=[])
        bad = dict(passed=False, reason="Wrong fee", violations=["fee"])
        for value in (good, bad):
            self.assertEqual(native_run.parse_vote(json.dumps(value)), value)
        for raw in ["true", "Justification\n\nfalse", "{}", "null", "[]",
                    '{"passed":true,"passed":false,"reason":"x","violations":["fee"]}',
                    json.dumps(dict(good, passed=1)), json.dumps(dict(good, extra=1)),
                    json.dumps(dict(good, reason=" ")), json.dumps(dict(bad, violations=[])),
                    json.dumps(dict(good, violations=["fee"]))]:
            self.assertIsNone(native_run.parse_vote(raw))
