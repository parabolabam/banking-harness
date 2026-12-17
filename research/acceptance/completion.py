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
    for message in messages:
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
    text = _text(meter.send(index, role, clean, **options))
    call = meter.calls[-1]
    cost = float(call["cost_usd"])
    if (call["role"] != role or not math.isfinite(cost) or cost <= 0
            or type(call["input_tokens"]) is not int or call["input_tokens"] < 1
            or type(call["output_tokens"]) is not int or call["output_tokens"] < 0):
        raise ValueError("Invalid support receipt")
    usage = _Record(prompt_tokens=call["input_tokens"], completion_tokens=call["output_tokens"])
    answer = _Record(role="assistant", content=text, tool_calls=None)
    return _Record(model=kwargs["model"], choices=[_Record(message=answer, finish_reason="stop")],
                   usage=usage, cost_usd=cost)
