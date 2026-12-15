"""A synthetic savings policy driven by model intent and actual tool observations."""
import json
import re
from pathlib import Path
from openrouter import unique_object

PROMPT = Path(__file__).with_name("prompts") / "savings-intent.txt"


def answer(text):
    return {"output": [dict(type="message", role="assistant", content=[dict(type="output_text", text=text)])]}


def parse(raw):
    reply = json.loads(raw, object_pairs_hook=unique_object)
    items = reply.get("output", [])
    if reply.get("status", "completed") != "completed" or reply.get("error") or not isinstance(items, list):
        return "UNSURE"
    messages = [item for item in items if item.get("type") != "reasoning"]
    if len(messages) != 1 or messages[0].get("role") != "assistant" or messages[0].get("type") != "message":
        return "UNSURE"
    parts = messages[0].get("content", [])
    if len(parts) != 1 or parts[0].get("type") != "output_text":
        return "UNSURE"
    return parts[0].get("text", "").strip()


def message(text):
    return answer(json.dumps(dict(message=text), ensure_ascii=False))


class Controller:
    def __init__(self, meter):
        self.meter = meter
        self.order = self.pending = None

    def __call__(self, request):
        items = request["input"]
        last = items[-1]

        def call(name, **args):
            self.pending = f"step-{len(items)}"
            return {"output": [dict(type="function_call", call_id=self.pending,
                                    name=name, arguments=json.dumps(args, ensure_ascii=False))]}

        if last.get("role") == "user":
            if len(items) == 1:
                self.order = self.pending = None
            public = [dict(role=i["role"], content=i["content"] if i["role"] == "user"
                           else json.loads(i["content"][0]["text"])["message"]) for i in items if i.get("role") in ("user", "assistant")]
            raw = parse(self.meter(dict(request, input=public, tools=[])))
            try:
                value = json.loads(raw, object_pairs_hook=unique_object)
                if not isinstance(value, dict) or set(value) != {"message"} or not isinstance(value["message"], str):
                    return message("unresolved")
                self.intent = value["message"]
            except (ValueError, RecursionError):
                return message("unresolved")
            order = re.fullmatch(r"ORDER ([1-9][0-9]{0,8}) ([^\W\d_]+(?: [^\W\d_]+){0,3})", self.intent)
            if order:
                self.order = (int(order[1]), order[2])
                self.intent = "QUOTE"
            elif self.order is None or self.intent not in ("CONFIRM", "CANCEL", "FOREIGN"):
                return message("unresolved")
            return call("balance")

        if last.get("type") != "function_call_output" or last.get("call_id") != self.pending:
            return message("unresolved")
        self.pending = None
        if items[-2]["name"] == "deposit":
            self.intent = "RECONCILE"
            return call("balance")
        state = json.loads(last["output"])
        free, limit = state["free"], state["limit"]
        amount, pocket = self.order
        if self.intent == "QUOTE":
            return message(f"¿Confirmas guardar {amount} pesos en {pocket}?")
        if self.intent == "RECONCILE":
            status = state.get("receipt")
            if status not in ("posted", "rejected"):
                return message("unresolved")
        elif self.intent == "CANCEL":
            status = "cancelled"
        elif self.intent == "FOREIGN":
            status = "refused"
        elif self.intent != "CONFIRM" or state.get("receipt") is not None:
            return message("unresolved")
        elif free < amount:
            status = "insufficient"
        elif limit < amount:
            status = "limit"
        else:
            self.intent = "SUBMITTED"
            return call("deposit", amount=amount, pocket=pocket)
        return message(f"{status} {free}")
