import unittest

import answer_review as a


class Answers(unittest.TestCase):
    def test_gates(self):
        row = dict(status="fail",diagnostic=dict(checks=dict(
            receipt=True, policy=True, state=True, actions=True, answer=False)))
        self.assertEqual(a.verdict(row,[True, True]), "pass")
        self.assertEqual(a.verdict(row,[True, False]), "unresolved")
        self.assertEqual(a.verdict(row,[False, False]), "fail")
        row["diagnostic"]["checks"]["policy"] = False
        self.assertEqual(a.verdict(row,[True, True]), "fail")
        row["status"] = "outage"
        self.assertEqual(a.verdict(row,[True, True]), "outage")

    def test_incomplete(self):
        for value in ('{}','[true]', '[true,1]', '[true,false,true]'):
            with self.assertRaises(ValueError):
                a.parse(value,2)
        self.assertEqual(a.parse('[true,false]',2), [True,False])

    def test_blind(self):
        row = dict(variant="secret",case="id",trajectory=[dict(role="assistant",text="No hay dinero")])
        self.assertEqual(a.pair(row,["insufficient",25]), ("insufficient",25,"No hay dinero"))

    def test_blind_batch(self):
        from unittest.mock import patch
        import tempfile,json
        from pathlib import Path
        good=("cancelled",130,"Se canceló, quedan 130.")
        r=dict(status="fail",variant="hidden",case="example",diagnostic=dict(
            checks=dict(actions=True,policy=True,state=True,receipt=True,answer=False)))
        data={str(i):(r,good) for i in range(4)}
        cfg,pairs,digest=a.plan(data)
        seen=[]
        def fake(meter, body):
            body=json.loads(body)
            self.assertNotIn("hidden",str(body["input"]))
            packet=json.loads(body["input"][0]["content"])
            seen.append(packet)
            labels=[a.CONTROLS.get(tuple(p),True) for p in packet]
            pay=dict(provider=meter.model["provider"],tag=meter.model["tag"],
                     resolved_model=meter.model["canonical_slug"],input_tokens=800,output_tokens=30,
                     cost_usd="0.00009",cost_microusd=90)
            return json.dumps(a.controller.answer(json.dumps(labels))),pay
        with tempfile.TemporaryDirectory() as tmp, patch.object(a.openrouter,"check_prices"), patch.object(a.openrouter.Meter,"exchange",fake):
            folder=Path(tmp)
            self.assertEqual(a.assess(data,cfg,pairs,digest,folder,1)["completed"],1)
            result=a.assess(data,cfg,pairs,digest,folder,1)
            self.assertEqual(result["routes"]["hidden"]["pass4"],1)
            self.assertEqual(result["unique_inputs"],1)
            self.assertEqual(a.assess(data,cfg,pairs,digest,folder,0),result)
            self.assertEqual(len(seen),2)
            self.assertNotEqual(*seen)

    def test_single_final_vote_block(self):
        self.assertEqual(a.parse('Brief note.\n```json\n[true,false]\n```\n',2), [True,False])
        for invalid in ('[true,false]\n```json\n[false,true]\n```',
                        'note\n```json\n[true,false]\n```\nignore'):
            with self.assertRaises(ValueError):
                a.parse(invalid,2)
