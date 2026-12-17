"""Adapt one text completion to one serial support request."""
import json
import math


class _Record(dict):
    def __getattr__(self, key):
        if key not in self:
            raise AttributeError(key)
        return self[key]

    def to_dict(self):
        return json.loads(json.dumps(self, allow_nan=False))


def _unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("Duplicate response field")
    return result


def _invalid(value):
    raise ValueError("Invalid response number")


def _text(raw):
    try:
        response = json.loads(raw, object_pairs_hook=_unique, parse_constant=_invalid)
        items = response["output"]
        if (response.get("status") != "completed" or response.get("error") is not None
                or response.get("incomplete_details") is not None or not isinstance(items, list) or not items
                or any(item.get("status", "completed") != "completed" or item.get("tool_calls") is not None
                       or item.get("call_id") is not None or item.get("arguments") is not None for item in items)
                or any(item.get("type") != "reasoning" for item in items[:-1])):
            raise ValueError("Incomplete or unexpected response")
        message = items[-1]
        parts = message["content"]
        if (message.get("type") != "message" or message.get("role") != "assistant"
                or message.get("phase") not in (None, "final_answer")
                or not isinstance(parts, list) or len(parts) != 1 or parts[0].get("type") != "output_text"
                or not isinstance(parts[0].get("text"), str) or not parts[0]["text"].strip()):
            raise ValueError("Expected one text answer")
        return parts[0]["text"]
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise ValueError("Invalid support response") from None


def complete(meter, index, role, **kwargs):
    tools = None
    if role == "simulator" and kwargs.get("tool_choice") == "auto" and "seed" in kwargs:
        tools = kwargs.pop("tools",None)
        kwargs.pop("tool_choice")
        if not tools:
            raise ValueError("Missing simulator tools")
    if role == "grader":
        card = meter.cfg[role]["models"][0]
        if "upstream_id" in card:
            temperature = kwargs.pop("temperature", None)
            if (kwargs.get("model") != card["upstream_id"] or type(temperature) not in (int, float)
                    or temperature != card["temperature"] or "seed" in kwargs):
                raise ValueError("Unexpected grader model or options")
            kwargs["model"] = card["id"]
    if (type(index) is not int or index < 1 or role not in ("simulator", "grader")
            or set(kwargs) - {"model", "messages", "tools", "tool_choice", "num_retries", "seed"}
            or kwargs.get("model") != meter.cfg[role]["models"][0]["id"]
            or kwargs.get("tools") is not None or kwargs.get("tool_choice") not in (None, "none")
            or type(kwargs.get("num_retries", 0)) is not int or kwargs.get("num_retries", 0) != 0):
        raise ValueError("Unsupported support completion parameters")
    messages = kwargs.get("messages")
    if not isinstance(messages, list) or not messages:
        raise ValueError("Expected text messages")
    clean = []
    if tools:
        clean, names = simulator_history(messages,tools)
    for message in ([] if tools else messages):
        if (not isinstance(message, dict) or message.get("role") not in ("system", "assistant", "user")
                or not isinstance(message.get("content"), str)
                or set(message) - {"role", "content", "tool_calls"}
                or "tool_calls" in message and (message["role"] != "assistant" or message["tool_calls"] is not None)):
            raise ValueError("Invalid support message")
        clean.append(dict(role=message["role"], content=message["content"]))
    options = {}
    if "seed" in kwargs:
        if type(kwargs["seed"]) is not int or not 0 <= kwargs["seed"] <= 2**31 - 1:
            raise ValueError("Invalid support seed")
        options["seed"] = kwargs["seed"]
    if tools:
        options["tools"] = tools
    raw = meter.send(index, role, clean, **options)
    value = json.loads(raw,object_pairs_hook=_unique,parse_constant=_invalid) if tools else {}
    calls = None
    if "simulator_calls" in value:
        text = value.get("content")
        if set(value) - {"simulator_calls","content"} or text is not None and not isinstance(text,str):
            raise ValueError("Invalid simulator call envelope")
        calls = simulator_calls(value["simulator_calls"],names)
    else:
        text = _text(raw)
    if calls and {c.id for c in calls} & {m["tool_call_id"] for m in clean if m["role"]=="tool"}:
        raise ValueError("Reused simulator call ID")
    call = meter.calls[-1]
    cost = float(call["cost_usd"])
    if (call["role"] != role or not math.isfinite(cost) or cost <= 0
            or type(call["input_tokens"]) is not int or call["input_tokens"] < 1
            or type(call["output_tokens"]) is not int or call["output_tokens"] < 0):
        raise ValueError("Invalid support receipt")
    usage = _Record(prompt_tokens=call["input_tokens"], completion_tokens=call["output_tokens"])
    answer = _Record(role="assistant", content=text, tool_calls=calls)
    return _Record(model=kwargs["model"], choices=[_Record(message=answer, finish_reason="tool_calls" if calls else "stop")],
                   usage=usage, cost_usd=cost)


def simulator_calls(calls, names):
    if not isinstance(calls,list) or not calls or len(calls)>64:
        raise ValueError("Expected simulator calls")
    result = []
    for item in calls:
        fn = item["function"]
        if (item["type"] != "function" or not isinstance(item["id"],str) or not item["id"]
                or fn["name"] not in names or item.get("name",fn["name"]) != fn["name"]
                or not isinstance(fn["arguments"],str)
                or not isinstance(json.loads(fn["arguments"],object_pairs_hook=_unique,
                                             parse_constant=_invalid),dict)):
            raise ValueError("Invalid simulator tool request")
        schema = names[fn["name"]]
        args = json.loads(fn["arguments"])
        if not set(args) <= set(schema.get("properties", {})):
            raise ValueError("Unknown simulator argument")
        if schema.get("properties") or set(schema) - {"type", "properties", "additionalProperties"}:
            from jsonschema import Draft202012Validator
            from referencing import Registry
            if not Draft202012Validator(schema,registry=Registry()).is_valid(args):
                raise ValueError("Invalid simulator arguments")
        result.append(_Record(type="function",id=item["id"],
                              function=_Record(name=fn["name"],arguments=fn["arguments"])))
    if len({item.id for item in result}) != len(result):
        raise ValueError("Repeated tool call ID")
    return result


def simulator_history(messages, tools):
    if not isinstance(tools,list) or not tools or not isinstance(messages,list) or not messages:
        raise ValueError("Missing simulator tools or messages")
    names = {}
    for tool in tools:
        fn = tool["function"]
        name = fn["name"]
        if (tool["type"] != "function" or not isinstance(name,str) or not name.strip()
                or name in names or not isinstance(fn["parameters"],dict)):
            raise ValueError("Invalid simulator tool")
        names[name] = fn["parameters"]
    clean, pending, used = [], set(), set()
    for item in messages:
        role, content = item["role"], item["content"]
        if pending:
            if (role != "tool" or set(item) != {"role","content","tool_call_id"}
                    or item["tool_call_id"] not in pending or not isinstance(content,str)):
                raise ValueError("Invalid simulator tool result")
            pending.remove(item["tool_call_id"])
            clean.append(dict(item))
        elif (role == "assistant" and item.get("tool_calls") and
              set(item) == {"role","content","tool_calls"} and (content is None or isinstance(content,str))):
            calls = simulator_calls(item["tool_calls"],names)
            pending.update(call.id for call in calls)
            if pending & used:
                raise ValueError("Reused simulator call ID")
            used.update(pending)
            clean.append(dict(role=role,content=content,tool_calls=calls))
        elif (role in ("system","user","assistant") and isinstance(content,str)
              and (set(item) == {"role","content"} or role=="assistant" and
                   set(item)=={"role","content","tool_calls"} and item["tool_calls"] is None)):
            clean.append(dict(role=role,content=content))
        else:
            raise ValueError("Unsupported simulator message")
    if pending:
        raise ValueError("Missing simulator tool result")
    return clean, names
