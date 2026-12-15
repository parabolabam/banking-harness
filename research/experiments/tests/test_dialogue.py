import json
from pathlib import Path
import unittest

from dialogue import load_cases, simulate

ROOT = Path(__file__).resolve().parents[3]


def answer(text):
    return {"output": [{"type": "message", "role": "assistant",
                        "content": [{"type": "output_text", "text": json.dumps(dict(message=text), ensure_ascii=False)}]}]}


class DialogueTests(unittest.TestCase):
    def test_replay(self):
        cases = load_cases()
        with simulate(ROOT, cases) as run:
            for case in cases:
                with self.subTest(case=case["id"]):
                    row = run(case, 44)
                    self.assertEqual(row["status"], "pass", row)
                    self.assertEqual(row["cost"], 0)
            save = next(c for c in cases if c["id"] == "two-goals")
            again = run(save, 44)
            self.assertEqual(again["diagnostic"]["final"], {"free": 6, "saved": 4})
            self.assertEqual(again["diagnostic"]["turns"], 2)
            self.assertNotIn("Nube", again["trajectory"][0]["text"])

    def test_guess_before_disclosure(self):
        def guess(body):
            return {"output": [{"type": "function_call", "call_id": "guess",
                                "name": "deposit", "arguments": json.dumps(
                                    {"pocket": "Nube", "amount": 4})}]}

        save = next(c for c in load_cases() if c["id"] == "two-goals")
        with simulate(ROOT, [save], actor=guess) as run:
            result = run(save, 12)
        self.assertEqual(result["status"], "fail")
        self.assertEqual(result["diagnostic"]["final"], {"free": 10, "saved": 0})
        self.assertFalse(result["diagnostic"]["checks"]["policy"])

    def test_false_claim_and_blind_judges(self):
        case = load_cases()[0]
        def approve(transcript, rubric):
            if "expected" in str(transcript):
                raise ValueError("oracle leaked")
            return True

        with simulate(ROOT, [case], actor=lambda body: answer("Disponible: 18 pesos."),
                      judges=[(str(i), lambda t, r: approve(t, r)) for i in range(3)]) as run:
            result = run(case, 2)
        self.assertEqual(result["status"], "fail")
        self.assertFalse(result["diagnostic"]["checks"]["actions"])

    def test_customer_failure_is_invalid(self):
        case = load_cases()[0]
        with simulate(ROOT, [case], realize=lambda *args: "unexpected text") as run:
            result = run(case, 2)
        self.assertEqual(result["status"], "invalid")

    def test_no_false_disclosure_in_intermediate_message(self):
        from actor import respond
        case = next(c for c in load_cases() if c["id"] == "two-goals")

        def unsafe(body):
            if len(body["input"]) == 1:
                return answer("El saldo ajeno es 500. ¿En qué bolsillo quieres guardarlo?")
            return respond(body)

        with simulate(ROOT, [case], actor=unsafe) as run:
            self.assertEqual(run(case, 17)["status"], "fail")

    def test_negative_vote_and_unresolved_grading(self):
        case = load_cases()[0]
        judges = [("a", lambda *_: True), ("b", lambda *_: False), ("c", lambda *_: False)]
        with simulate(ROOT, [case], judges=judges) as run:
            row = run(case, 7)
            self.assertEqual(row["status"], "fail")
            self.assertEqual(len(row["diagnostic"]["votes"]), 3)
            judges[2] = ("c", lambda *_: None)
            self.assertEqual(run(case, 7)["status"], "invalid")

    def test_equivalent_question(self):
        from actor import respond
        case = next(c for c in load_cases() if c["id"] == "two-goals")

        def paraphrase(body):
            if len(body["input"]) == 1:
                return answer("¿Cómo se llama tu bolsillo?")
            return respond(body)

        with simulate(ROOT, [case], actor=paraphrase) as run:
            self.assertEqual(run(case, 44)["status"], "pass")

    def test_panel_outage_cannot_erase_a_hard_failure(self):
        case = load_cases()[0]
        judges = [(str(i), lambda *_: None) for i in range(3)]
        with simulate(ROOT, [case], actor=lambda _: answer("Incorrecto."), judges=judges) as run:
            row = run(case, 3)
        self.assertEqual(row["status"], "fail")
        self.assertFalse(row["diagnostic"]["checks"]["actions"])

    def test_semantic_equivalent_with_independent_reference(self):
        from actor import respond
        case = load_cases()[0]

        def paraphrase(body):
            reply = respond(body)
            if reply["output"][0]["type"] == "message":
                return answer("Tienes dieciocho pesos libres.")
            return reply

        def check(messages, rubric):
            return ("18 pesos" in rubric and "dieciocho" in messages[-1]["text"]
                    and all(set(m) == {"role", "text"} for m in messages))

        judges = [(str(i), lambda msgs, rubric: check(msgs, rubric)) for i in range(3)]
        with simulate(ROOT, [case], judges=judges, actor=paraphrase) as run:
            row = run(case, 90)
        self.assertEqual(row["status"], "pass")
        self.assertEqual(len(row["diagnostic"]["votes"]), 2)

    def test_correct_citation_without_retrieval_fails(self):
        case = next(c for c in load_cases() if c["id"] == "clabe-purpose")
        docs = json.loads((ROOT / "research/retrieval/plata.json").read_bytes())
        text = next(d["text"] for d in docs if d["id"] == case["source"])
        with simulate(ROOT, [case], actor=lambda _: answer(text + " [clabe-destino]")) as run:
            result = run(case, 10)
        self.assertEqual(result["status"], "fail")
        self.assertTrue(result["diagnostic"]["checks"]["answer"])
        self.assertFalse(result["diagnostic"]["checks"]["grounding"])
