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
                reply["output"][0]["content"][0]["text"]+=" [fabricada]"
            return reply
        with dialogue.simulate(n.ROOT,[c],actor=inject,judges=[(str(i),lambda *_:True) for i in range(3)]) as run:
            self.assertFalse(run(c,1)["diagnostic"]["checks"]["grounding"])

    def test_negative_claim(self):
        import plata
        case=plata.read("plata_dev.json")[0]
        text="No puedes bloquear tu tarjeta de inmediato desde la app. [tarjeta-extraviada]"
        self.assertFalse(plata.score(case,dict(answer=text,searches=[case["relevant"]]))["passed"])
