"""Text bridge for tau2 v1.0.1. The caller owns the lifetime of each trial."""
import json
from dataclasses import dataclass


@dataclass(frozen=True)
class State:
    conversation: str = ""
    execution: str = ""
    pending: str = ""
    inputs: int = 0
    outputs: int = 0
    cost: float | None = 0.0


def _text(message):
    if getattr(message, "is_audio", False) or not isinstance(message.content, str):
        raise ValueError("Expected text")
    return message.content


def _output(message):
    if message.role != "tool" or message.requestor != "assistant" or not message.id:
        raise ValueError("Expected an assistant tool result")
    text = _text(message)
    return json.dumps({"error": text}) if message.error else text


def history_items(history):
    """Translate a complete, serial transcript. Reject unresolved history."""
    items = []
    pending = None
    for msg in history or []:
        if pending:
            output = _output(msg)
            if msg.id != pending:
                raise ValueError("Wrong historical call ID")
            items.append(dict(type="function_call_output", call_id=pending, output=output))
            pending = None
        elif msg.role in ("user", "assistant") and not msg.tool_calls:
            items.append(dict(role=msg.role, content=_text(msg)))
        elif msg.role == "assistant" and len(msg.tool_calls) == 1 and not msg.content:
            call = msg.tool_calls[0]
            if not call.id or call.requestor != "assistant":
                raise ValueError("Invalid historical tool request")
            pending = call.id
            items.append(dict(type="function_call", call_id=pending, name=call.name,
                              arguments=json.dumps(call.arguments, allow_nan=False)))
        else:
            raise ValueError("Unsupported initial message")
    if pending:
        raise ValueError("Unresolved historical tool request")
    return items


def _effect(tool):
    """Read the declaration that tau2 itself uses to replay state changes."""
    mutates = getattr(getattr(tool, "_func", None), "__mutates_state__", None)
    return {True: "write", False: "read"}.get(mutates)


class Bridge:
    def __init__(self, tools, domain_policy, start_trial, pb, budget, timeout=60):
        self.tools = []
        self.effects = {}
        for tool in tools:
            schema = tool.openai_schema
            if schema["type"] != "function":
                raise ValueError("Expected function schema")
            self.tools.append({k: schema["function"][k]
                               for k in ("name", "description", "parameters")})
            self.effects[schema["function"]["name"]] = _effect(tool)
        self.instructions = domain_policy
        self.start_trial = start_trial
        self.pb = pb
        self.budget = budget
        self.timeout = timeout
        self.rpc = None
        self.yielded = set()

    def begin(self, history=None):
        if self.rpc is not None:
            raise RuntimeError("Use a fresh bridge per trial")
        self.budget.admit()
        config = dict(tools=self.tools, effects=self.effects, instructions=self.instructions,
                      history=history_items(history))
        try:
            self.rpc = self.start_trial(config)
        except ValueError as error:
            # Drift from the frozen plan affects every trial.
            self.budget.abort(str(error))
            raise
        return State()

    def step(self, message, state):
        if self.rpc is None:
            raise RuntimeError("No active trial")
        if hasattr(message, "tool_messages"):
            if len(message.tool_messages) != 1:
                raise ValueError("Only one pending call is supported")
            message = message.tool_messages[0]
        request = self.pb.StepRequest(conversation_id=state.conversation)
        if state.pending:
            output = _output(message)
            if message.id != state.pending:
                raise ValueError("Unexpected result ID")
            request.execution_id = state.execution
            request.result.call_id = message.id
            request.result.output = output
        elif message.role == "user" and not message.tool_calls:
            request.message = _text(message)
            self.budget.charge_user(getattr(message, "cost", None))
        else:
            raise ValueError("Expected a user message")
        reply = self.rpc(request, timeout=self.timeout)
        cid, eid = reply.conversation_id, reply.execution_id
        if not cid or not eid or (state.conversation and state.conversation != cid) or (
                state.pending and state.execution != eid):
            raise RuntimeError("Mismatched step identity")
        # Step usage is cumulative over one execution. Emit only its increment.
        usage = reply.usage
        cost = usage.cost_usd if usage.HasField("cost_usd") else None
        unknown = not reply.HasField("usage") or usage.incomplete
        current = dict(
            prompt_tokens=usage.input_tokens - state.inputs,
            completion_tokens=usage.output_tokens - state.outputs,
            incomplete=unknown,
        ) if reply.HasField("usage") else {"incomplete": True}
        spent = cost - state.cost if cost is not None and state.cost is not None else None
        # Charge before checking the outcome. A stopped turn was billed too.
        self.budget.charge_agent(spent, max(0, usage.input_tokens - state.inputs),
                                 max(0, usage.output_tokens - state.outputs))
        fields = dict(role="assistant", usage=current, cost=spent)
        outcome = reply.WhichOneof("outcome")
        if outcome == "answer":
            return dict(fields, content=reply.answer), State(cid)
        if outcome == "call":
            call = reply.call
            args = json.loads(call.arguments)
            if not isinstance(args, dict) or not call.call_id or not any(
                    tool["name"] == call.name for tool in self.tools):
                raise RuntimeError("Invalid tool request")
            # The environment runs every yielded call. Never yield one twice.
            if (eid, call.call_id) in self.yielded:
                raise RuntimeError("Repeated tool request")
            self.yielded.add((eid, call.call_id))
            action = dict(id=call.call_id, name=call.name, arguments=args)
            return dict(fields, tool_calls=[action]), State(
                cid, eid, call.call_id, usage.input_tokens, usage.output_tokens, cost)
        raise RuntimeError(f"Harness stopped: {reply.stop.reason or 'missing outcome'}")


def register(start_trial, pb, budget, timeout=60):
    """Register in the runner process. start_trial(config) returns AgentStub.Step."""
    from tau2.agent.base_agent import HalfDuplexAgent
    from tau2.data_model.message import AssistantMessage
    from tau2.registry import registry

    class HarnessAgent(HalfDuplexAgent):
        def __init__(self, tools, domain_policy, **kwargs):
            super().__init__(tools, domain_policy)
            self.bridge = Bridge(tools, domain_policy, start_trial, pb, budget, timeout)

        def get_init_state(self, message_history=None):
            return self.bridge.begin(message_history)

        def generate_next_message(self, message, state):
            fields, state = self.bridge.step(message, state)
            return AssistantMessage(**fields), state

    registry.register_agent_factory(HarnessAgent, "banking_harness")
