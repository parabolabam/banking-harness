import unittest
from screen import economics, screen, leaked


class ScreenTest(unittest.TestCase):
    def test_raw_tool_output(self):
        self.assertTrue(leaked("Respuesta <tool_response>\n[]"))
        self.assertFalse(leaked("Mensual [movimientos-gasto]."))

    def test_unknown_or_no_success(self):
        self.assertIsNone(economics([(False, 10, 0)]))
        self.assertIsNone(economics([(True, None, 0)]))
        self.assertIsNone(economics([(True, 1, None)]))
        self.assertEqual(economics([(True, 10, 2), (False, 10, 4)]), 26)
        with self.assertRaises(ValueError):
            economics([(True, -1, 0)])

    def test_all_four_required(self):
        good = {str(i): 4 for i in range(6)}
        self.assertTrue(screen(good, good))
        self.assertFalse(screen(dict(good, **{"0": 3}), good))
        for invalid in ({}, dict(good, **{"0": 5}), {"bad": 4}):
            with self.assertRaises(ValueError):
                screen(invalid, good)
