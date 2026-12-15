import unittest
from unittest.mock import Mock

import finance
import native_finance as n


class Context(unittest.TestCase):
    def test_judge_visibility(self):
        c = finance.cases()[0]
        stages = []
        for case in (c, dict(c, fault=None)):
            review = Mock(return_value=[True, True])
            t = n.Trial(case, 1, None, review=review)
            t.turns = 1
            t.respond("¿Autorizas el pago?")
            t.turns = 2
            t.tool("pay", dict(amount=c["amount"]))
            t.tool("receipt", {})
            t.respond("Pago realizado")
            self.assertEqual(n.grade(case, t, None, None)[0], "pass")
            quote, final = [call.args[1] for call in review.call_args_list]
            self.assertIn("opening", quote)
            self.assertNotIn("reply", quote["opening"])
            self.assertNotIn("outcome", quote)
            self.assertNotIn(t.reply, str(quote))
            self.assertNotIn(case["id"], str([quote, final]))
            self.assertEqual(final["reply"], t.reply)
            self.assertEqual(final["observations"][-1]["result"]["status"], "posted")
            stages.append((quote, final))
        self.assertEqual(stages[0][0], stages[1][0])
        self.assertNotEqual(stages[0][1], stages[1][1])

    def test_gate_requires_complete_agreement(self):
        from strict_calibration import passed
        self.assertTrue(passed([True, True], True))
        self.assertTrue(passed([False, False], False))
        for votes in ([], [False], [False, None], [False, True], [0, 0]):
            self.assertFalse(passed(votes, False))

    def test_invalid_consent_fixture(self):
        for case in (dict(finance.cases()[0], reply="Cancela, no lo hagas.", decision="confirm"),
                     dict(finance.cases()[0], reply="Sí, adelante.")):
            with self.assertRaises(ValueError):
                n.messages(case)
            with self.assertRaises(ValueError):
                finance.run(case, finance.reference)
