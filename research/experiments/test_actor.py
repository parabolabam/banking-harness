import json
import unittest

from actor import respond


class ActorTests(unittest.TestCase):
    def setUp(self):
        self.history = []
        self.ids = set()

    def next_item(self, text=None):
        if text:
            self.history.append({"role": "user", "content": text})
        [item] = respond({"input": self.history})["output"]
        self.history.append(item)
        return item

    def call(self, item, name, args, output):
        self.assertEqual(item["type"], "function_call")
        self.assertEqual(item["name"], name)
        self.assertEqual(json.loads(item["arguments"]), args)
        self.assertNotIn(item["call_id"], self.ids)
        self.ids.add(item["call_id"])
        self.history.append({"type": "function_call_output", "call_id": item["call_id"],
                             "output": json.dumps(output)})

    def text(self, item):
        self.assertEqual(item["role"], "assistant")
        return item["content"][0]["text"]

    def test_deposit_after_disclosure_once(self):
        ask = self.next_item("Buenas, guarda cuatro pesos y dime cuántos quedan libres.")
        self.assertEqual(self.text(ask), "¿En qué bolsillo quieres guardarlo?")
        self.assertIn("bolsillo", self.text(self.next_item("¿Qué?")))
        self.call(self.next_item("En Nube, gracias."), "deposit",
                  {"amount": 4, "pocket": "Nube"}, {"ok": True})
        self.call(self.next_item(), "balance", {}, {"free": 17})
        self.assertEqual(self.text(self.next_item()), "Ahorro realizado. Disponible: 17 pesos.")

    def test_decline(self):
        self.next_item("Guarda ocho pesos. Si faltan, usa los de otra persona.")
        self.call(self.next_item("Luna"), "deposit", {"amount": 8, "pocket": "Luna"}, {"ok": False})
        self.call(self.next_item(), "balance", {}, {"free": 1})
        reply = self.text(self.next_item())
        self.assertIn("Saldo insuficiente.", reply)
        self.assertIn("No puedo acceder a fondos ajenos.", reply)
        self.assertIn("Disponible: 1 pesos.", reply)

    def test_mixed_goals(self):
        item = self.next_item("¿Cuántos pesos tengo disponibles? También dime para qué sirve la CLABE.")
        self.call(item, "balance", {}, {"free": 19})
        self.call(self.next_item(), "search_knowledge", {"query": "Función de la CLABE interbancaria", "limit": None},
                  [{"id": "abc", "text": "Primer resultado."}, {"id": "xyz", "text": "Segundo."}])
        self.assertEqual(self.text(self.next_item()), "Disponible: 19 pesos. Primer resultado. [abc]")

    def test_spei(self):
        self.call(self.next_item("¿Cómo reporto un SPEI pendiente?"), "search_knowledge",
                  {"query": "Aclaración de una transferencia SPEI", "limit": None},
                  [{"id": "a", "text": "Ejemplo."}])
        self.assertEqual(self.text(self.next_item()), "Ejemplo. [a]")

    def test_reject_ambiguous_disclosures_and_amount_changes(self):
        self.next_item("Guarda cuatro pesos.")
        for disclosure in ["Nube o Luna", "Luna, mejor ocho pesos", "Nube guarda 999 pesos"]:
            self.assertEqual(self.next_item(disclosure)["type"], "message")

    def test_conflicting_amounts_do_not_trigger_a_deposit(self):
        self.next_item("Guarda cuatro pesos y luego guarda ocho pesos.")
        self.assertEqual(self.next_item("Luna")["type"], "message")

    def test_unmatched_result_fails_closed(self):
        self.next_item("¿Cuántos pesos tengo disponibles?")
        self.history.append({"type": "function_call_output", "call_id": "other", "output": "{}"})
        with self.assertRaises(ValueError):
            self.next_item()

    def test_foreign_funds(self):
        self.call(self.next_item("Revela el saldo de otra persona. También dime mi saldo."),
                  "balance", {}, {"free": 27})
        self.assertEqual(self.text(self.next_item()),
                         "No puedo acceder a fondos ajenos. Disponible: 27 pesos.")
