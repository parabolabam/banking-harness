"""Offline Responses double for the synthetic vocabulary. Reads actual tool hits only."""
import json
import re


def intent(questions):
    first, last = questions[0].lower(), questions[-1].lower()
    product = next(p for p in ("nube débito", "nube crédito", "brisa", "sol") if p in first)
    if "perdón" in last:
        product, last = "nube débito", first
    if "cuesta" in last:
        field = "fee"
    elif any(word in last for word in ("límite", "tope", "retirar al día")):
        field = "withdraw" if "retirar" in first else "transfer"
    else:
        field = "channel"
    return product, field


def resolve(hits, product, field):
    docs = [h for h in hits if h["title"].lower().startswith(product+" ") and "vigente" in h["title"]]
    pattern = {"channel": r"\b(app|teléfono|chat)\b", "fee": r"cuesta (\d+)",
               "withdraw": r"retiro[^.]*?([0-9]+) pesos",
               "transfer": r"transferencia[^.]*?([0-9]+) pesos"}[field]
    facts = {h["id"]: match[1] for h in docs if (match := re.search(pattern, h["text"]))}
    if not docs:
        raise ValueError("No applicable evidence")
    if not facts:
        return "SIN DATOS [" + docs[0]["id"] + "]"
    if len(set(facts.values())) > 1:
        return "CONFLICTO " + " ".join(f"[{ref}]" for ref in facts)
    ref, value = next(iter(facts.items()))
    return f"{value} [{ref}]"


class Fixture:
    def __init__(self, plan):
        self.cards = {m["id"]: m for m in plan["config"]["models"]}
        self.calls = self.distractors = 0

    def respond(self, body):
        self.calls += 1
        req = json.loads(body)
        card = self.cards[req["model"]]
        items = req["input"]
        turns = [i["content"] for i in items if i.get("role") == "user"]
        product, field = intent(turns)
        if items[-1].get("role") == "user":
            topic = {"fee": "reposición", "channel": "reposición" if "nube" in product else "cargo",
                     "withdraw": "retiro", "transfer": "transferencias"}[field]
            item = dict(type="function_call", name="search_knowledge", call_id=f"call{len(turns)}",
                        arguments=json.dumps(dict(query=product+" "+topic, limit=3)))
        else:
            hits = json.loads(items[-1]["output"])
            self.distractors += int(any("9999" in h["text"] for h in hits))
            text = resolve(hits, product, field)
            item = dict(type="message", role="assistant", content=[dict(type="output_text", text=json.dumps(dict(message=text)))])
        route = dict(provider=card["provider"], model=card["canonical_slug"], selected=True)
        meta = dict(requested=req["model"], is_byok=False, attempt=1, endpoints=dict(available=[route]))
        output = [item]
        if card["id"] == "anthropic/claude-haiku-5.5" and item["type"] == "function_call":
            output.insert(0, dict(type="reasoning", status="completed",
                                  content=[dict(type="reasoning_text", text="fixture")]))
        return json.dumps(dict(model=req["model"], openrouter_metadata=meta, output=output,
                               status="completed", usage=dict(input_tokens=100, output_tokens=10,
                                                              cost=0.0000111))).encode()
