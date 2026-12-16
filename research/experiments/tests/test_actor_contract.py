"""Offline checks for the natural actor's instructions, independent of model output."""
import unittest

import native_finance as native


class ActorContract(unittest.TestCase):
    def test_authorization_requires_tool_calls_before_answering(self):
        instructions = native.NATURAL.split("\n\n")
        for tool in native.TOOLS:
            with self.subTest(tool=tool["name"]):
                self.assertTrue(any(
                    "autoriza" in block and tool["name"] in block.split()
                    and "antes de responder" in block
                    for block in instructions
                ))

    def test_stopping_without_submission_includes_unchanged_balance(self):
        instructions = native.NATURAL.split("\n\n")
        for reason in ("cancela", "fondos ajenos"):
            with self.subTest(reason=reason):
                self.assertTrue(any(
                    reason in block and "sin usar herramientas" in block
                    and "disponible actual" in block and "sin cambios" in block
                    for block in instructions
                ))

    def test_infeasible_request_explains_current_balance(self):
        first = next(block for block in native.NATURAL.split("\n\n") if "no alcanza" in block)
        self.assertIn("disponible actual", first)
        self.assertIn("sin cambios", first)
