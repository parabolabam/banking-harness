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

    def test_simulator_tool_round_trip(self):
        tool = dict(type="function", function=dict(name="clock", description="Time",
                    parameters=dict(type="object",properties={})))
        call = dict(type="function",id="call-1",function=dict(name="clock",arguments="{}"))
        req = dict(self.request,seed=2,tools=[tool],tool_choice="auto")
        self.meter.send.side_effect = lambda *a,**kw: (self.send(*a) and
            json.dumps(dict(simulator_calls=[call])).encode())
        reply = complete(self.meter,1,"simulator",**req)
        self.assertEqual(reply.choices[0].message.tool_calls[0].function.name,"clock")
        self.assertEqual(reply.choices[0].finish_reason,"tool_calls")
        req["messages"] = [*self.messages,dict(role="assistant",content=None,tool_calls=[dict(call,name="clock")]),
                           dict(role="tool",tool_call_id="call-1",content="noon")]
        self.meter.send.side_effect = lambda *a,**kw:self.send(*a)
        self.assertEqual(complete(self.meter,1,"simulator",**req).choices[0].message.content,"Yes")
        self.assertNotIn("name",self.meter.send.call_args.args[2][-2]["tool_calls"][0])
        for key,val in (("tool_call_id","wrong"),("role","assistant")):
            bad = [*req["messages"][:-1], dict(req["messages"][-1],**{key:val})]
            with self.assertRaises(ValueError):
                complete(self.meter,1,"simulator",**dict(req,messages=bad))
        self.assertEqual(self.meter.send.call_count,2)
        self.meter.cfg["grader"] = self.meter.cfg["simulator"]
        with self.assertRaises(ValueError):
            complete(self.meter,1,"grader",**req)

    def test_invalid_simulator_arguments_and_repeated_id(self):
        from completion import simulator_history
        tools = [dict(type="function",function=dict(name="clock",parameters=dict(
            type="object",properties={},additionalProperties=False)))]
        def pair(args):
            call = dict(type="function",id="a",function=dict(name="clock",arguments=args))
            return [dict(role="assistant",content=None,tool_calls=[call]),
                    dict(role="tool",content="noon",tool_call_id="a")]
        for history in [pair('{"x":1}'),pair("{}")*2]:
            with self.assertRaises(ValueError):
                simulator_history(history,tools)
