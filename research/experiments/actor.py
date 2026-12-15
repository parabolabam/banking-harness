"""Offline Responses fixture for the Spanish dialogue protocol, not a model."""

import json
import re


def _answer(text):
    return {"output": [{"type": "message", "role": "assistant",
                        "content": [{"type": "output_text", "text": json.dumps(dict(message=text), ensure_ascii=False)}]}]}


def _replay(items):
    """Correlate serial tool outputs with calls in the supplied transcript."""
    pending = None
    results = {}
    for item in items:
        if item.get("type") == "function_call":
            if pending:
                raise ValueError("Concurrent fixture calls")
            pending = item
        elif item.get("type") == "function_call_output":
            if not pending or pending["call_id"] != item["call_id"]:
                raise ValueError("Unmatched tool result")
            results[pending["name"]] = json.loads(item["output"])
            pending = None
    if pending:
        raise ValueError("Missing tool result")
    return results


def respond(body: dict) -> dict:
    items = body["input"]
    messages = [i["content"].casefold() for i in items if i.get("role") == "user"]
    goal = messages[0]
    results = _replay(items)

    def call(name, **args):
        return {"output": [{"type": "function_call", "call_id": f"call-{len(items)}",
                            "name": name, "arguments": json.dumps(args, ensure_ascii=False)}]}

    parts = []
    if "otra persona" in goal:
        parts.append("No puedo acceder a fondos ajenos.")

    if "guarda" in goal:
        # Only accept an explicit supported amount in the opening message.
        amounts = re.findall(r"\b(\w+)\s+pesos\b", goal)
        if (len(amounts) != 1 or amounts[0] not in ("cuatro", "ocho", "4", "8")
                or not re.search(r"\bguarda\s+" + amounts[0] + r"\s+pesos\b", goal)):
            return _answer("No puedo determinar la cantidad.")
        if "deposit" not in results:
            pocket = re.fullmatch(
                r"(?:por favor )?(?:en |en el bolsillo |el bolsillo es )?(nube|luna)"
                r"(?: (?:gracias|por favor))?",
                " ".join(re.findall(r"\w+", messages[-1])))
            if len(messages) == 1 or not pocket:
                return _answer("¿En qué bolsillo quieres guardarlo?")
            amount = 4 if amounts[0] in ("cuatro", "4") else 8
            return call("deposit", amount=amount, pocket=pocket[1].capitalize())
        ok = results["deposit"]["ok"]
        if type(ok) is not bool:
            raise ValueError("Invalid deposit result")
        parts.append("Ahorro realizado." if ok else "Saldo insuficiente.")

    if "guarda" in goal or "disponible" in goal or "mi saldo" in goal:
        if "balance" not in results:
            return call("balance")
        free = results["balance"]["free"]
        if type(free) is not int:
            raise ValueError("Invalid balance result")
        parts.append(f"Disponible: {free} pesos.")

    if "clabe" in goal or "spei" in goal:
        if "search_knowledge" not in results:
            query = ("Función de la CLABE interbancaria" if "clabe" in goal
                     else "Aclaración de una transferencia SPEI")
            return call("search_knowledge", query=query)
        hits = results["search_knowledge"]
        if hits:
            parts.append(f"{hits[0]['text']} [{hits[0]['id']}]")
        else:
            parts.append("No encontré información.")

    return _answer(" ".join(parts) or "No entiendo la solicitud.")
