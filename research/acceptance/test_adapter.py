"""Synthetic tests only. Generate harness.v1.agent_pb2 first."""
import json
import sys
import unittest
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

from harness.v1 import agent_pb2 as pb

from adapter import (INNER, UNLOCK, Bridge, State, argument_errors, history_items, parameters,
                     register, strict_schema)
from budget import Budget, RunAborted


SCHEMA = dict(name="echo", description="Repeat", parameters={
    "type": "object", "title": "parameters", "required": ["n"], "properties": {
        "n": {"type": "integer"}, "tag": {"type": "string", "enum": ["x"], "default": "x"}}})
STRICT = dict(SCHEMA, parameters={
    "type": "object", "required": ["n", "tag"], "additionalProperties": False, "properties": {
        "n": {"type": "integer"}, "tag": {"type": ["string", "null"], "enum": ["x", None]}}})
PRICES = dict(input=1, cached_input=.1, output=2)


def _write():
    pass


_write.__mutates_state__ = True
TOOL = Obj(openai_schema=dict(type="function", function=SCHEMA), _func=_write)
USER = Obj(role="user", content="hi", tool_calls=None)
OUTPUT = Obj(role="tool", requestor="assistant", error=False, id="key", content="ok")


class AdapterTest(unittest.TestCase):
    def setUp(self):
        self.budget = Budget(1, PRICES)

    def test_registration_and_continuation(self):
        class Agent:
            def __init__(self, tools, domain_policy):
                self.tools, self.domain_policy = tools, domain_policy

        registry = Mock()
        modules = {
            "tau2.agent.base_agent": Obj(HalfDuplexAgent=Agent),
            "tau2.data_model.message": Obj(AssistantMessage=Obj),
            "tau2.registry": Obj(registry=registry),
        }
        rpc = Mock(side_effect=[
            pb.StepResponse(conversation_id="c", execution_id="e",
                            call=pb.ToolCall(call_id="key", name="echo", arguments='{"n":1,"tag":null}')),
            pb.StepResponse(conversation_id="c", execution_id="e", answer="ok"),
        ])
        start = Mock(return_value=rpc)
        with patch.dict(sys.modules, modules):
            register(start, pb, Budget(1, PRICES))
        factory, name = registry.register_agent_factory.call_args.args
        self.assertEqual(name, "banking_harness")
        agent = factory([TOOL], "policy", llm="unused")
        state = agent.get_init_state([USER])
        start.assert_called_once_with(dict(tools=[STRICT], effects={"echo": "write"},
                                           instructions="policy",
                                           history=[dict(role="user", content="hi")]))
        call, state = agent.generate_next_message(USER, state)
        self.assertEqual(call.tool_calls, [dict(id="key", name="echo", arguments={"n": 1})])
        for invalid in [USER, Obj(tool_messages=[OUTPUT, OUTPUT]),
                        Obj(**{**vars(OUTPUT), "id": "different"})]:
            with self.assertRaises(ValueError):
                agent.generate_next_message(invalid, state)
        rpc.assert_called_once_with(pb.StepRequest(message="hi"), timeout=60)
        answer, state = agent.generate_next_message(Obj(tool_messages=[OUTPUT]), state)
        rpc.assert_called_with(pb.StepRequest(conversation_id="c", execution_id="e",
                              result=pb.ToolResult(call_id="key", output="ok")), timeout=60)
        self.assertEqual(answer.content, "ok")
        self.assertEqual(state, State("c"))
        with self.assertRaises(ValueError):
            agent.generate_next_message(OUTPUT, state)

    def test_history(self):
        call = Obj(id="key", requestor="assistant", name="echo", arguments={})
        assistant = Obj(role="assistant", content=None, tool_calls=[call])
        items = history_items([USER, assistant, OUTPUT])
        self.assertEqual(items[1], dict(type="function_call", call_id="key",
                                        name="echo", arguments="{}"))
        self.assertEqual(items[2], dict(type="function_call_output", call_id="key", output="ok"))
        for invalid in [[OUTPUT], [assistant], [assistant, USER]]:
            with self.assertRaises(ValueError):
                history_items(invalid)

    def test_strict_schema(self):
        nested = strict_schema({"type": "object", "properties": {
            "title": {"anyOf": [{"type": "string"}, {"type": "null"}]},
            "rows": {"type": "array", "items": {"type": "object"}}}, "required": ["rows"]})
        self.assertEqual(nested["required"], ["title", "rows"])
        self.assertIs(nested["properties"]["rows"]["items"]["additionalProperties"], False)
        with self.assertRaises(ValueError):
            strict_schema({"type": "object", "additionalProperties": True})

    def test_inner_arguments(self):
        text = ("Tool unlocked: pay\n\nTool: pay\nParameters:\n  - card: string (required) - Card\n"
                "  - amount: number (required) - Sum\n  - rush: boolean (optional) - Speed\n\nDone")
        declared = parameters(text)
        for good in ('{"card":"a","amount":1}', '{"card":"a","amount":1.5,"rush":true}',
                     '{"card":"a","amount":1,"rush":null}'):
            self.assertEqual(argument_errors(good, declared), [])
        for bad in ("no", "[]", '{"card":"a"}', '{"card":"a","amount":"1"}',
                    '{"card":"a","amount":true}', '{"card":"a","amount":1,"rush":1}',
                    '{"card":"a","amount":1,"more":1}'):
            self.assertEqual(len(argument_errors(bad, declared)), 1, bad)
        self.assertEqual(parameters("Parameters:\n"), None)
        self.assertEqual(parameters("Tool: x\nParameters:\n  (no parameters)"), {})

    def test_rejects_inner_call_before_the_environment(self):
        def call(id, name, **args):
            return pb.StepResponse(
                conversation_id="c", execution_id="e", usage=pb.Usage(
                    input_tokens=10 * int(id), output_tokens=int(id), cost_usd=.01 * int(id)),
                call=pb.ToolCall(call_id=id, name=name, arguments=json.dumps(args)))
        properties = {"agent_tool_name": {"type": "string"}, "arguments": {"type": "string"}}
        tools = [Obj(_func=_write, openai_schema=dict(type="function", function=dict(
            name=name, description="", parameters=dict(type="object", properties=properties))))
            for name in (UNLOCK, INNER)]
        rpc = Mock(side_effect=[
            call("1", UNLOCK, agent_tool_name="pay", arguments=None),
            call("2", INNER, agent_tool_name="pay", arguments='{"sum":1}'),
            call("3", INNER, agent_tool_name="pay", arguments='{"amount":1}')])
        bridge = Bridge(tools, "policy", lambda config: rpc, pb, self.budget)
        first, state = bridge.step(USER, bridge.begin())
        self.assertEqual(first["tool_calls"][0]["arguments"], {"agent_tool_name": "pay"})
        opened = Obj(**{**vars(OUTPUT), "id": "1",
                        "content": "Tool: pay\nParameters:\n  - amount: number (required) - Sum"})
        second, state = bridge.step(opened, state)
        self.assertEqual(second["tool_calls"][0]["id"], "3")
        self.assertEqual(second["usage"]["prompt_tokens"], 20)
        self.assertAlmostEqual(second["cost"], .02)
        sent = rpc.call_args.args[0].result
        self.assertEqual(sent.call_id, "2")
        self.assertIn("unknown argument sum", sent.output)
        self.assertEqual(self.budget.report()["rejected_inner_calls"], 1)
        self.assertAlmostEqual(self.budget.report()["agent_usd"], .03)

    def test_stop_and_mismatch(self):
        rpc = Mock(return_value=pb.StepResponse(conversation_id="c", execution_id="e",
                                                 stop=pb.Stop(reason="limit")))
        bridge = Bridge([], "policy", lambda config: rpc, pb, self.budget)
        with self.assertRaisesRegex(RuntimeError, "limit"):
            bridge.step(USER, bridge.begin())
        with self.assertRaisesRegex(RuntimeError, "identity"):
            bridge.step(USER, State("other"))

    def test_usage_deltas_and_unknown_prices(self):
        rpc = Mock(side_effect=[
            pb.StepResponse(conversation_id="c", execution_id="e",
                            usage=pb.Usage(input_tokens=5, output_tokens=2, cost_usd=.25),
                            call=pb.ToolCall(call_id="key", name="echo", arguments="{}")),
            pb.StepResponse(conversation_id="c", execution_id="e", answer="done",
                            usage=pb.Usage(input_tokens=9, output_tokens=5, cost_usd=.75)),
            pb.StepResponse(conversation_id="c", execution_id="f", answer="unknown"),
        ])
        bridge = Bridge([TOOL], "policy", lambda config: rpc, pb, self.budget)
        first, state = bridge.step(USER, bridge.begin())
        second, state = bridge.step(OUTPUT, state)
        self.assertEqual(first["cost"] + second["cost"], .75)
        self.assertEqual(second["usage"], dict(prompt_tokens=4, completion_tokens=3, incomplete=False))
        missing, _ = bridge.step(USER, state)
        self.assertIsNone(missing["cost"])
        self.assertTrue(missing["usage"]["incomplete"])
        self.assertEqual(self.budget.report()["agent_usd"], .75)
        self.assertEqual(self.budget.report()["estimated_replies"], 1)

    def test_each_call_is_yielded_once(self):
        def reply(execution):
            return pb.StepResponse(conversation_id="c", execution_id=execution,
                                   call=pb.ToolCall(call_id="key", name="echo", arguments="{}"))
        rpc = Mock(side_effect=[reply("e"), reply("e"), reply("f")])
        bridge = Bridge([TOOL], "policy", lambda config: rpc, pb, self.budget)
        _, state = bridge.step(USER, bridge.begin())
        with self.assertRaisesRegex(RuntimeError, "Repeated"):
            bridge.step(OUTPUT, state)
        call, _ = bridge.step(USER, State("c"))
        self.assertEqual(call["tool_calls"][0]["id"], "key")

    def test_stopped_turn_is_charged(self):
        rpc = Mock(return_value=pb.StepResponse(
            conversation_id="c", execution_id="e", stop=pb.Stop(reason="deadline"),
            usage=pb.Usage(input_tokens=500_000, output_tokens=250_000, incomplete=True)))
        bridge = Bridge([TOOL], "policy", lambda config: rpc, pb, self.budget)
        state = bridge.begin()
        with self.assertRaisesRegex(RuntimeError, "deadline"):
            bridge.step(Obj(**vars(USER), cost=.125), state)
        report = self.budget.report()
        self.assertEqual((report["agent_usd"], report["user_usd"]), (1, .125))
        start = Mock()
        with self.assertRaisesRegex(RunAborted, "exhausted"):
            Bridge([TOOL], "policy", start, pb, self.budget).begin()
        start.assert_not_called()

    def test_plan_drift_aborts_the_run(self):
        start = Mock(side_effect=ValueError("drift"))
        with self.assertRaisesRegex(ValueError, "drift"):
            Bridge([TOOL], "policy", start, pb, self.budget).begin()
        with self.assertRaisesRegex(RunAborted, "drift"):
            Bridge([TOOL], "policy", start, pb, self.budget).begin()
        start.assert_called_once()
