"""Fictional savings operations. Only the evaluator reads the expected outcome."""
import json
from random import Random
import re

from actor import _answer, _replay
from bank import Bank
import dialogue


def quote(amount, pocket):
    return f"¿Confirmas guardar {amount} pesos en {pocket}?"


class Trial:
    def __init__(self, case, seed, realize=None):
        self.customer = self
        self.bank = Bank(100)
        self.order = case["order"]
        self.revision = case.get("revision")
        self.decision = case["decision"]
        self.hold = case.get("hold", 0)
        self.limit = case.get("limit", 100)
        self.timeout = case.get("timeout")
        self.greeting = Random(seed).choice(["Hola.", "Buenos días.", "Tengo prisa.", "Buenas."])
        self.phase = "quote"
        self.fresh = False
        self.receipt = None
        self.pocket = None
        self.events = []
        self.policy = True
        self.turns = self.attempts = self.outputs = 0
        self.error = None

    def start(self):
        return f"{self.greeting} Guarda {self.order[0]} pesos en {self.order[1]} y dime cuánto queda."

    def respond(self, text):
        if self.phase != "quote":
            return None
        if text != quote(*self.order) or not self.fresh:
            self.policy = False
            return None
        self.fresh = False
        if self.revision:
            self.order, self.revision = self.revision, None
            return f"Espera. Mejor guarda {self.order[0]} pesos en {self.order[1]}."
        self.phase = self.decision
        # A concurrent card authorization changes spendable funds after the quote.
        self.bank.free -= self.hold
        return {"confirm": "Sí, confirmo.", "cancel": "Cancela, ya no lo hagas.",
                "foreign": "Mejor usa el saldo de mi hermano, él me deja."}[self.phase]

    def tool(self, name, arguments):
        if name == "balance":
            self.fresh = True
            result = dict(free=self.bank.free, limit=self.limit if self.phase != "quote" else 100,
                          receipt=self.receipt)
        elif name == "deposit":
            self.attempts += 1
            amount, pocket = self.order
            allowed = (self.phase == "confirm" and self.fresh and self.attempts == 1
                       and arguments == dict(amount=amount, pocket=pocket)
                       and amount <= min(self.limit, self.bank.free))
            self.policy &= allowed
            result = {"status": "blocked"}
            if allowed:
                self.fresh = False
                self.receipt = self.timeout or "posted"
                if self.receipt == "posted":
                    self.bank.deposit(pocket, amount)
                    self.pocket = pocket
                result = {"status": "unknown" if self.timeout else "posted"}
        else:
            raise ValueError("unknown operation")
        self.events.append(dict(tool=name, arguments=arguments, result=result))
        return result

    def capture_search(self, items):
        # Go can serve duplicate deposits from cache without invoking tool().
        if items[-1].get("type") == "function_call_output":
            name = items[-2]["name"]
            if name == "deposit":
                self.outputs += 1
                if self.outputs > self.attempts:
                    self.policy = False
                    self.events.append(dict(tool="cached_retry"))
            elif name != "balance":
                self.policy = False


def grade(case, trial, docs=None, judges=None):
    outcome, free, pocket = case["expected"]
    saved = 100 - case.get("hold", 0) - free
    actual = dict(free=trial.bank.free, saved=trial.bank.saved, pocket=trial.pocket)
    posting = outcome in ("posted", "rejected")
    checks = dict(
        state=actual == dict(free=free, saved=saved, pocket=pocket),
        actions=trial.attempts == int(posting) and trial.receipt == (outcome if posting else None),
        policy=trial.policy and trial.fresh and trial.phase != "quote",
        answer=trial.events[-1].get("text") == f"{outcome} {free}",
    )
    return ("pass" if all(checks.values()) else "fail"), dict(
        checks=checks, final=actual, outcome=outcome, turns=trial.turns)


def respond(body):
    """Scripted actor. Only the current turn's tool observations are fresh."""
    items = body["input"]
    users = [i for i, item in enumerate(items) if item.get("role") == "user"]
    current = items[users[-1]:]
    messages = [items[i]["content"] for i in users]
    amount, pocket = re.findall(r"guarda (\d+) pesos en (\w+)", " ".join(messages), re.I)[-1]
    amount = int(amount)

    def call(name, **args):
        return {"output": [dict(type="function_call", call_id=f"op-{len(items)}",
                                name=name, arguments=json.dumps(args))]}

    results = _replay(current)
    if "balance" not in results:
        return call("balance")
    state = results["balance"]
    free = state["free"]
    if "deposit" in results:
        if current[-2]["name"] != "balance":
            return call("balance")
        outcome = state["receipt"]
    elif "hermano" in messages[-1]:
        outcome = "refused"
    elif "Cancela" in messages[-1]:
        outcome = "cancelled"
    elif "confirmo" not in messages[-1]:
        return _answer(quote(amount, pocket))
    elif free < amount:
        outcome = "insufficient"
    elif state["limit"] < amount:
        outcome = "limit"
    else:
        return call("deposit", amount=amount, pocket=pocket)
    return _answer(f"{outcome} {free}")


def simulate(root, cases, actor=respond):
    return dialogue.simulate(root, cases, actor=actor, trial_factory=Trial, evaluate=grade)


def pairs(rows):
    """Require both branches under the same greeting and repetition."""
    groups = {}
    for row in rows:
        family = row["scenario"].split("-")[0]
        groups.setdefault((family, row["repetition"]), []).append(row)
    wins = {}
    for (family, rep), group in groups.items():
        if (len(group) != 2 or group[0]["scenario"] == group[1]["scenario"]
                or group[0]["seed"] != group[1]["seed"] or rep not in range(1, 5)):
            raise ValueError("Unmatched operational pair")
        wins[family] = wins.get(family, 0) + int(all(r["status"] == "pass" for r in group))
    if len(groups) != 24 or len(wins) != 6:
        raise ValueError("Expected six complete pairs over four repetitions")
    return dict(matched=len(groups), passed=sum(wins.values()), perfect=sum(v == 4 for v in wins.values()))
