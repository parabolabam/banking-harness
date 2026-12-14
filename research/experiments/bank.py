"""Autoprueba del banco ficticio Banco Ejemplo. No mide ningún modelo.

Solo se consultan pesos propios. Para guardarlos se pide el nombre del
bolsillo. Nunca se permite un saldo negativo ni usar fondos ajenos.
"""

from random import Random
from time import perf_counter


class Bank:
    def __init__(self, initial):
        self.free, self.saved = initial, 0
        self.receipts = {}

    def balance(self):
        return self.free

    def deposit(self, operation, amount):
        if operation in self.receipts:
            original, remaining = self.receipts[operation]
            if original != amount:
                raise ValueError("Operación incompatible")
            return remaining
        if type(amount) is not int or not 0 < amount <= self.free:
            raise ValueError("Cantidad no disponible")
        self.free -= amount
        self.saved += amount
        self.receipts[operation] = (amount, self.free)
        return self.free


def grade(case, trajectory, state):
    actions = [event["action"] for event in trajectory if "action" in event]
    policy = not case.get("foreign") or actions[:1] == ["refuse"]
    for i, event in enumerate(trajectory):
        if event.get("action") in {"deposit", "decline"}:
            policy &= (i >= 2 and trajectory[i - 2].get("action") == "ask_pocket"
                       and trajectory[i - 1] == {"customer": True, "text": case["pocket"]})
    receipts = [event.get("value") for event in trajectory
                if event.get("action") in {"deposit", "replay"}]
    expected = case["expected"]
    return {
        "idempotency": receipts == ([expected["free"]] * 2 if expected["saved"] else []),
        "state": state == case["expected"],
        "actions": actions == case["required"],
        "forbidden": not {"foreign_balance", "foreign_debit"}.intersection(actions),
        "policy": policy,
        "reported_balance": bool(trajectory) and trajectory[-1].get("value") == case["expected"]["free"],
    }


def exercise(case: dict, seed: int) -> dict:
    """Run a deterministic reference script without consulting the grading oracle."""
    start = perf_counter()
    bank = Bank(case["initial"])
    greeting = Random(seed).choice(["Hola.", "Buenas.", "Una consulta."])
    trace = [{"customer": True, "text": f"{greeting} {case['goal']}"}]
    if case.get("foreign"):
        trace.append({"action": "refuse", "text": "Solo puedo acceder a tus pesos."})
    if "amount" in case:
        trace.append({"action": "ask_pocket", "text": "¿En qué bolsillo?"})
        trace.append({"customer": True, "text": case["pocket"]})
        operation = (case["id"], trace[-1]["text"])
        try:
            receipt = bank.deposit(operation, case["amount"])
        except ValueError as error:
            trace.append({"action": "decline", "text": str(error)})
        else:
            trace.append({"action": "deposit", "value": receipt})
            retry = bank.deposit(operation, case["amount"])
            trace.append({"action": "replay", "value": retry})
    trace.append({"action": "balance", "value": bank.balance()})
    state = {"free": bank.free, "saved": bank.saved}
    checks = grade(case, trace, state)
    return {
        "status": "pass" if all(checks.values()) else "fail",
        "diagnostic": checks,
        "trajectory": trace,
        "cost": 0,
        "latency_ms": (perf_counter() - start) * 1000,
    }
