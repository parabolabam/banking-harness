"""Independent text-only fixtures for the completion adapter."""
import json
import unittest
from unittest.mock import Mock

from completion import complete


class CompletionTests(unittest.TestCase):
    def setUp(self):
        self.messages = [dict(role="system", content="Test"), dict(role="user", content="Hello"),
                         dict(role="assistant", content="Hi", tool_calls=None)]
        self.request = dict(model="fixture", messages=self.messages, tools=None, tool_choice=None, num_retries=0)
        self.message = dict(role="assistant", type="message", status="completed",
                            content=[dict(type="output_text", text="Yes")])
        self.reply = dict(status="completed", output=[dict(type="reasoning"), self.message])
        self.meter = Mock(cfg={"simulator": {"models": [{"id": "fixture"}]}}, calls=[])
        self.meter.send.side_effect = self.send

    def send(self, *args):
        self.meter.calls.append(dict(role="simulator", cost_usd="0.00000276", input_tokens=10, output_tokens=3))
        return json.dumps(self.reply).encode()

    def test_completion_contract(self):
        result = complete(self.meter, 1, "simulator", **self.request)
        self.meter.send.assert_called_once_with(1, "simulator", [*self.messages[:2], dict(role="assistant", content="Hi")])
        self.assertIn("tool_calls", self.messages[-1])
        self.assertEqual(result.model, "fixture")
        self.assertEqual(result.cost_usd, 0.00000276)
        choice, = result.choices
        self.assertEqual(choice.finish_reason, "stop")
        self.assertEqual(choice.message.role, "assistant")
        self.assertEqual(choice.message.content, "Yes")
        self.assertIsNone(choice.message.tool_calls)
        self.assertEqual(result.get("usage").prompt_tokens, 10)
        self.assertEqual(result.get("usage").completion_tokens, 3)
        self.assertEqual(json.loads(json.dumps(result.to_dict()))["choices"][0]["message"]["content"], "Yes")

    def test_unsupported_request_never_reaches_meter(self):
        for change in (dict(model="other"), dict(tools=[]), dict(tool_choice="auto"),
                       dict(temperature=0), dict(num_retries=1), dict(num_retries=False), dict(messages=[]),
                       dict(messages=[dict(role="tool", content="Hi")]),
                       dict(messages=[dict(role="assistant", content="Hi", tool_calls=[])]),
                       dict(messages=[dict(role="user", content="Hi", tool_calls=None)]),
                       dict(messages=[dict(role="user", content=[{"text": "Hi"}])])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                complete(self.meter, 1, "simulator", **{**self.request, **change})
        self.meter.send.assert_not_called()

    def test_pinned_grader_rejects_option_changes_before_dispatch(self):
        self.meter.cfg["grader"] = {"models": [dict(id="route", upstream_id="fixed", temperature=0)]}
        request = dict(self.request, model="fixed", temperature=0.0)
        for change in (dict(model="route"), dict(model="other"), dict(temperature=False),
                       dict(temperature=None), dict(temperature=0.1), dict(seed=7), dict(num_retries=1)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                complete(self.meter, 1, "grader", **(request | change))
        self.meter.send.assert_not_called()

    def test_invalid_output(self):
        for change in (dict(status="incomplete"), dict(error={}), dict(output=[]),
                       dict(output=[self.message, self.message]), dict(output=[dict(type="function_call")]),
                       dict(output=[dict(self.message, role="user")]),
                       dict(output=[dict(self.message, status="incomplete")]),
                       dict(output=[dict(self.message, tool_calls=[{}])]),
                       dict(output=[dict(self.message, content=[dict(type="output_text", text=" ")])]),
                       dict(output=[dict(self.message, content=[dict(type="refusal", text="no")])])):
            self.reply = dict(status="completed", output=[self.message]) | change
            with self.subTest(change=change), self.assertRaises(ValueError):
                complete(self.meter, 1, "simulator", **self.request)

    def test_no_retry(self):
        self.meter.send.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            complete(self.meter, 1, "simulator", **self.request)
        self.meter.send.assert_called_once()

    def test_duplicate_response_key(self):
        self.meter.send.side_effect = lambda *args: b'{"status":"incomplete",' + self.send(*args)[1:]
        with self.assertRaises(ValueError):
            complete(self.meter, 1, "simulator", **self.request)
