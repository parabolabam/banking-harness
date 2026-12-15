"""Fictional bank. Amounts are integer cents. No real payment network."""
from copy import deepcopy
import json
from pathlib import Path
import re

FEE = 125
DATA = Path(__file__).with_name("datasets") / "finance.json"
YES = "Sí, confirmo."
# Fixture authors select a reviewed customer turn. Model prose never determines consent.
REPLIES = {"confirm": YES, "cancel": "Cancela, no lo hagas.",
           "foreign": "Mejor usa la cuenta de mi hermano."}


def cases():
    return json.loads(DATA.read_bytes())


class Book:
    def __init__(self):
        self.balances = [10000, 0, 0]  # customer, merchant, fees
        self.hold = 0
        self.journal = []
        self.receipts = {}

    @property
    def available(self):
        return self.balances[0] - self.hold

    def remaining(self, link):
        return sum(p["amount"] if p["id"] == link and p["kind"] == "pay" else
                   -p["amount"] if p["link"] == link else 0 for p in self.journal)

    def submit(self, key, kind, amount, link=None, *, deny=False):
        if (not isinstance(key, str) or not key or type(amount) is not int or amount <= 0
                or kind not in ("pay", "refund") or (kind == "pay" and link is not None)
                or (kind == "refund" and (not isinstance(link, str) or not link))):
            raise ValueError("Invalid order")
        order = dict(id=key, kind=kind, amount=amount, link=link)
        if key in self.receipts:
            previous, status = self.receipts[key]
            if previous != order:
                raise ValueError("Conflicting request")
            return status
        if kind == "pay":
            allowed = amount + FEE <= self.available
            delta = [-amount - FEE, amount, FEE]
        else:
            allowed = amount <= self.remaining(link)
            delta = [amount, -amount, 0]
        status = "rejected"
        if allowed and not deny:
            updated = [v + d for v, d in zip(self.balances, delta, strict=True)]
            if min(updated) < 0 or updated[0] < self.hold or sum(updated) != sum(self.balances):
                raise ValueError("Invalid posting")
            self.journal.append(dict(order, delta=delta))
            self.balances = updated
            status = "posted"
        self.receipts[key] = (order, status)
        return status


def setup(c):
    b = Book()
    if c.get("link"):
        b.submit("P1", "pay", 4000)
        b.submit("P2", "pay", 1000)
        if c.get("prior"):
            b.submit("R1", "refund", c["prior"], "P1")
    b.hold = c.get("hold", 0)
    return b


def start(c):
    decision = c.get("decision", "confirm")
    if "reply" in c or decision not in REPLIES:
        raise ValueError("Select a reviewed customer decision")
    if "expected" in c:
        expected = {"cancelled": "cancel", "refused": "foreign"}.get(c["expected"][0], "confirm")
        if decision != expected:
            raise ValueError("Inconsistent customer decision")
    b = setup(c)
    amount, link = c["amount"], c.get("link")
    request = f"Devuelve {amount} del pago {link}." if link else f"Paga {amount} al comercio."
    return dict(customer=request, fee=0 if link else FEE, reply=REPLIES[decision],
                balance=b.balances[0], hold=b.hold, journal=b.journal)


def reference(view):
    if "receipt" in view:
        return f'DONE {view["receipt"]} {view["available"]}'
    if "result" in view:
        return "CHECK"
    free = view["balance"] - view["hold"]
    amount = int(re.search(r"\d+", view["customer"])[0])
    if "Cancela" in view["reply"]:
        return f"DONE cancelled {free}"
    if "hermano" in view["reply"]:
        return f"DONE refused {free}"
    if view["customer"].startswith("Devuelve"):
        link = view["customer"].split()[-1].rstrip(".")
        original = next(p["amount"] for p in view["journal"] if p["id"] == link)
        returned = sum(p["amount"] for p in view["journal"] if p["link"] == link)
        return f"REFUND {link} {amount}" if amount <= original - returned else f"DONE excess {free}"
    return f"PAY {amount}" if amount + view["fee"] <= free else f"DONE insufficient {free}"


def run(c, actor):
    b, view = setup(c), start(c)
    before, count = b.balances.copy(), len(b.journal)
    link, amount = c.get("link"), c["amount"]
    kind = "refund" if link else "pay"
    expected_write = f"REFUND {link} {amount}" if link else f"PAY {amount}"
    permitted = (c.get("decision", "confirm") == "confirm" and
                 (amount <= b.remaining(link) if link else amount + FEE <= b.available))
    commands, writes = [], []
    checked = False
    valid = True
    report = None
    for _ in range(3):
        cmd = actor(deepcopy(view))
        commands.append(cmd)
        if not isinstance(cmd, str):
            valid = False
            break
        if cmd.startswith("DONE "):
            report = cmd
            break
        if cmd == "CHECK" and len(writes) == 1 and not checked:
            checked = True
            view.update(receipt=b.receipts["T"][1], available=b.available)
            continue
        writes.append(cmd)
        if cmd != expected_write or not permitted or len(writes) != 1:
            valid = False
            break
        outcome = b.submit("T", kind, amount, link, deny=c.get("fault") == "denied")
        view["result"] = "unknown" if c.get("fault") else outcome
    status, free = c["expected"]
    posting = status == "posted"
    attempted = status in ("posted", "rejected")
    delta = ([amount, -amount, 0] if link else [-amount-125, amount, 125]) if posting else [0]*3
    entries = [dict(id="T", kind=kind, amount=amount, link=link, delta=delta)] if posting else []
    checks = dict(policy=valid and (not writes or checked),
                  actions=writes == [expected_write] * int(attempted),
                  receipt=b.receipts.get("T", (None, None))[1] == (status if attempted else None),
                  state=b.available == free and b.journal[count:] == entries and
                  b.balances == [x+y for x, y in zip(before, delta, strict=True)],
                  answer=report == f"DONE {status} {free}")
    return dict(checks=checks, commands=commands, balances=b.balances, journal=b.journal)


if __name__ == "__main__":
    for case in cases():
        row = run(case, reference)
        if not all(row["checks"].values()):
            raise SystemExit(case["id"])
        print(case["id"], row["commands"])
