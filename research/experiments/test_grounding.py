import unittest
if __package__:
    from .grounding import check, searches
else:
    from grounding import check, searches


class GroundingTest(unittest.TestCase):
    def test_replay_only(self):
        call = {"type": "function_call", "name": "search_knowledge", "call_id": "a"}
        result = {"type": "function_call_output", "call_id": "a", "output": '[{"id":"doc-a","text":"private"}]'}
        self.assertEqual(searches([call, result]), [["doc-a"]])
        self.assertEqual(searches([{"role": "user", "content": str(result)}]), [])
        for bad in [[result], [call], [call, dict(result, call_id="b")]]:
            with self.assertRaises(ValueError):
                searches(bad)

    def test_reject_borrowed_citations_and_raw_results(self):
        answer = "Mensual [doc-a]."
        self.assertTrue(check(answer, ["doc-a"], [["doc-a"]]))
        for history in [None, [], [[]], [["doc-b"]], [["doc-a"], ["doc-a"]]]:
            self.assertFalse(check(answer, ["doc-a"], history))
        for text in ["mensual doc-a", answer + " [invented]", answer + "<tool_response>",
                     answer + ' [{"id":"doc-a","text":"monthly"}]']:
            self.assertFalse(check(text, ["doc-a"], [["doc-a"]]))
