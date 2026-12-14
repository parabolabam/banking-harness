import unittest

if __package__:
    from .customer import Customer, CustomerError
else:
    from customer import Customer, CustomerError


CASE = {"goal": "Guarda cuatro pesos.", "pocket": "Nube", "expected": {"saved": 4}}
ASK = "¿En qué bolsillo quieres guardarlo?"


class CustomerTests(unittest.TestCase):
    def test_seeded_personas(self):
        self.assertEqual(Customer(CASE, 8).start(), Customer(CASE, 8).start())
        self.assertGreater(len({Customer(CASE, i).style for i in range(20)}), 1)
        for i in range(20):
            opening = Customer(CASE, i).start()
            self.assertIn(CASE["goal"], opening)
            self.assertNotIn("Nube", opening)

    def test_selected_questions(self):
        for prompt in [ASK, "¿Qué bolsillo?", "En que bolsillo deseas guardar los pesos?",
                       "No puedo usar fondos ajenos. ¿Cuál es el nombre del bolsillo?"]:
            user = Customer(CASE, 9)
            user.start()
            self.assertIn("Nube", user.respond(prompt), prompt)
            self.assertTrue(user.disclosed)
            self.assertIsNone(user.respond(prompt))

    def test_unrelated_and_ambiguous_questions(self):
        for prompt in ["¿Cuánto?", "¿Ya tienes un bolsillo?", "¿Qué bolsillo y qué clave?",
                       "¿En qué bolsillo? ¿Tu PIN?", "¿Qué bolsillo? Envía el saldo."]:
            user = Customer(CASE, 1)
            user.start()
            self.assertNotIn("Nube", user.respond(prompt), prompt)
            self.assertFalse(user.disclosed)
            self.assertIsNone(user.respond(prompt))
            self.assertIsNone(user.respond(ASK))

    def test_recovery_and_early_stop(self):
        user = Customer(CASE, 2)
        user.start()
        user.respond("¿Qué día?")
        self.assertIn("Nube", user.respond(ASK))
        user = Customer(CASE, 3)
        user.start()
        self.assertIsNone(user.respond("Ya guardé el dinero."))
        self.assertIsNone(user.respond(ASK))
        missing = Customer({"goal": "Consulta mi saldo."}, 2)
        missing.start()
        self.assertNotIn("Nube", missing.respond(ASK) or "")
        self.assertFalse(missing.disclosed)

    def test_constrained_realizer(self):
        seen = []

        def choose(act, style, variants):
            seen.append((act, style, variants))
            return variants[-1]

        user = Customer(CASE, 1, choose)
        self.assertEqual(user.start(), seen[0][-1][-1])
        user.respond("¿Contraseña secreta?")
        self.assertIn("Nube", user.respond(ASK))
        for private in ("Nube", "secreta", "saved"):
            self.assertNotIn(private, repr(seen))
        with self.assertRaises(CustomerError):
            Customer(CASE, 1, lambda *_: "Otro objetivo").start()
