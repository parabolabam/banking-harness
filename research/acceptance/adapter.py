"""Text bridge for tau2 v1.0.1. The caller owns the lifetime of each trial."""
import json
import re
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


def strict_schema(node):
    """Close every object and turn optional properties into nullable ones."""
    node = {k: v for k, v in node.items() if k not in ("title", "default")}
    if node.get("type") == "object" or "properties" in node:
        if node.get("additionalProperties"):
            raise ValueError("Strict mode cannot describe an open object")
        required = node.get("required", [])
        node["properties"] = {
            name: strict_schema(child) if name in required else _nullable(strict_schema(child))
            for name, child in node.get("properties", {}).items()}
        node.update(required=list(node["properties"]), additionalProperties=False)
    if "items" in node:
        node["items"] = strict_schema(node["items"])
    if "anyOf" in node:
        node["anyOf"] = [strict_schema(child) for child in node["anyOf"]]
    if "$defs" in node:
        node["$defs"] = {name: strict_schema(child) for name, child in node["$defs"].items()}
    return node


def _nullable(node):
    if not isinstance(node.get("type"), str):
        return {"anyOf": [node, {"type": "null"}]}
    if node["type"] == "null":
        return node
    node = dict(node, type=[node["type"], "null"])
    if "enum" in node:
        node["enum"] = [*node["enum"], None]
    return node


# Some environment tools take the arguments of a second tool as a JSON string. No
# provider can enforce that string. The unlock result declares its parameters.
UNLOCK, INNER = "unlock_discoverable_agent_tool", "call_discoverable_agent_tool"
PARAMETER = re.compile(r"^  - (\w+): (\w+) \((required|optional)\)", re.M)
KINDS = dict(string=str, number=(int, float), integer=int, boolean=bool, array=list, object=dict)


def parameters(unlocked):
    """Read the declared parameters. None means that the text declares nothing."""
    if "\nParameters:\n" not in unlocked:
        return None
    return {name: (kind, need == "required")
            for name, kind, need in PARAMETER.findall(unlocked.split("\nParameters:\n", 1)[1])}


def argument_errors(raw, declared):
    try:
        args = json.loads(raw)
    except ValueError:
        return ["arguments must be a JSON string"]
    if not isinstance(args, dict):
        return ["arguments must be a JSON object"]
    errors = [f"unknown argument {name}" for name in args if name not in declared]
    for name, (kind, needed) in declared.items():
        value = args.get(name)
        if value is None:
            if needed:
                errors.append(f"missing argument {name}")
        elif kind in KINDS and (not isinstance(value, KINDS[kind])
                                or isinstance(value, bool) != (kind == "boolean")):
            errors.append(f"{name} must be a {kind}")
    return errors


def _effect(tool):
    """Read the declaration that tau2 itself uses to replay state changes."""
    mutates = getattr(getattr(tool, "_func", None), "__mutates_state__", None)
    return {True: "write", False: "read"}.get(mutates)


def _merge(earlier, fields):
    """Add the usage of a rejected call to the message that follows it."""
    if earlier is None:
        return fields
    a, b = earlier["usage"], fields["usage"]
    usage = {k: a.get(k, 0) + b.get(k, 0) for k in ("prompt_tokens", "completion_tokens")}
    usage["incomplete"] = a["incomplete"] or b["incomplete"]
    costs = (earlier["cost"], fields["cost"])
    return dict(fields, usage=usage, cost=None if None in costs else sum(costs))


class Bridge:
    def __init__(self, tools, domain_policy, start_trial, pb, budget, timeout=60):
        self.tools = []
        self.optional = {}
        self.unlocked = {}
        self.unlocking = None
        self.effects = {}
        for tool in tools:
            schema = tool.openai_schema
            if schema["type"] != "function":
                raise ValueError("Expected function schema")
            function = schema["function"]
            loose = function["parameters"]
            self.tools.append(dict(name=function["name"], description=function["description"],
                                   parameters=strict_schema(loose)))
            self.optional[function["name"]] = (
                set(loose.get("properties", {})) - set(loose.get("required", [])))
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
            if self.unlocking and not message.error:
                self.unlocked[self.unlocking] = parameters(output)
            self.unlocking = None
        elif message.role == "user" and not message.tool_calls:
            request.message = _text(message)
            self.budget.charge_user(getattr(message, "cost", None))
        else:
            raise ValueError("Expected a user message")
        spent = None
        while True:
            fields, action, state = self._exchange(request, state)
            spent = fields = _merge(spent, fields)
            if action is None:
                return fields, state
            errors = self._inner_errors(action)
            if not errors:
                break
            # The environment never sees this call. The harness bounds the attempts.
            self.budget.note_rejected()
            request = self.pb.StepRequest(conversation_id=state.conversation,
                                          execution_id=state.execution)
            request.result.call_id = state.pending
            request.result.output = json.dumps({"error": "; ".join(errors)})
        if action["name"] == UNLOCK:
            self.unlocking = action["arguments"].get("agent_tool_name")
        return dict(fields, tool_calls=[action]), state

    def _inner_errors(self, action):
        args = action["arguments"]
        declared = self.unlocked.get(args.get("agent_tool_name"))
        if action["name"] != INNER or declared is None:
            return []
        return argument_errors(args.get("arguments", "{}"), declared)

    def _exchange(self, request, state):
        """Make one RPC. Return the message fields, the requested call and the new state."""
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
            return dict(fields, content=reply.answer), None, State(cid)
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
            # Strict mode spells an omitted optional value as null.
            args = {k: v for k, v in args.items()
                    if v is not None or k not in self.optional[call.name]}
            return fields, dict(id=call.call_id, name=call.name, arguments=args), State(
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
