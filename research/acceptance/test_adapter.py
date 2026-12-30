"""Synthetic tests only. Generate harness.v1.agent_pb2 first."""
import sys
import unittest
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

from harness.v1 import agent_pb2 as pb

from adapter import Bridge, State, history_items, register
from budget import Budget, RunAborted


SCHEMA = dict(name="echo", description="Repeat", parameters={"type": "object"})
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
                            call=pb.ToolCall(call_id="key", name="echo", arguments='{"n":1}')),
            pb.StepResponse(conversation_id="c", execution_id="e", answer="ok"),
        ])
        start = Mock(return_value=rpc)
        with patch.dict(sys.modules, modules):
            register(start, pb, Budget(1, PRICES))
        factory, name = registry.register_agent_factory.call_args.args
        self.assertEqual(name, "banking_harness")
        agent = factory([TOOL], "policy", llm="unused")
        state = agent.get_init_state([USER])
        start.assert_called_once_with(dict(tools=[SCHEMA], effects={"echo": "write"},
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
