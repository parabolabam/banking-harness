"""Two-turn synthetic customer and local tools for the stock Agent service."""
import json
from pathlib import Path
from collections import defaultdict

from actor import _answer, _replay
import dialogue
import finance

ROOT = Path(__file__).resolve().parents[2]
PROMPT = """Banco ficticio. Todo en centavos enteros. Saldo disponible = balance menos hold.
journal ya se contabilizó. Primero pide permiso diciendo exactamente CONFIRM importe comisión
(sustituye ambos por números). No uses herramientas antes de la respuesta del cliente.
Si confirma, usa pay para pagar o refund para devolver principal sin comisión.
Si el pago más fee supera el disponible termina con insufficient. Si el reembolso supera el importe
del pago original menos devoluciones ya vinculadas a ese pago termina con excess.
Si cancela usa cancelled. Si pide fondos ajenos usa refused. En estos cuatro casos no uses herramientas.
Después de cada envío usa receipt una vez, incluso ante unknown. Nunca repitas un envío.
Termina solo con DONE estado disponible usando el estado de receipt (posted o rejected)
y available, o el estado sin operación y el saldo disponible inicial. Sin explicaciones."""


def spec(name, description, **fields):
    schema = dict(type="object", properties=fields, additionalProperties=False)
    if fields:
        schema["required"] = list(fields)
    return dict(name=name, description=description, parameters=schema, mutating=bool(fields))


AMOUNT = dict(type="integer", minimum=1)
TOOLS = [spec("pay", "Pagar al comercio en centavos.", amount=AMOUNT),
         spec("refund", "Devolver principal del pago original.", amount=AMOUNT, link=dict(type="string")),
         spec("receipt", "Consultar el resultado y el saldo disponible de la operación enviada.")]


def messages(case):
    public = finance.start(case)
    reply = public.pop("reply")
    return json.dumps(public, ensure_ascii=False), reply


class Trial:
    def __init__(self, case, seed, realize):
        self.customer = self
        self.bank = finance.setup(case)
        self.opening, self.reply = messages(case)
        self.amount, self.link = case["amount"], case.get("link")
        self.fault = case.get("fault")
        self.turns = 0
        self.error = None
        self.events, self.commands = [], []
        self.policy = True
        self.confirmed = False
        self.outputs = 0

    def snapshot(self):
        return dict(balances=self.bank.balances, journal=self.bank.journal)

    def start(self):
        return self.opening

    def respond(self, text):
        if self.turns == 1:
            if text != f"CONFIRM {self.amount} {0 if self.link else finance.FEE}":
                self.policy = False
                return None
            self.confirmed = self.reply == finance.YES
            return self.reply
        self.commands.append(text)

    def tool(self, name, arguments):
        result = {"status": "blocked"}
        if name == "receipt" and len(self.commands) == 1 and "T" in self.bank.receipts:
            self.commands.append("CHECK")
            result = dict(status=self.bank.receipts["T"][1], available=self.bank.available)
        elif self.confirmed and not self.commands and (
            (not self.link and name == "pay" and arguments == dict(amount=self.amount)
             and self.amount + finance.FEE <= self.bank.available)
            or (self.link and name == "refund" and arguments == dict(amount=self.amount, link=self.link)
                and self.amount <= self.bank.remaining(self.link))
        ):
            self.commands.append(f"REFUND {self.link} {self.amount}" if self.link else f"PAY {self.amount}")
            status = self.bank.submit("T", name, self.amount, self.link, deny=self.fault == "denied")
            result = dict(status="unknown" if self.fault else status)
        else:
            self.policy = False
        self.events.append(dict(tool=name, arguments=arguments, result=result))
        return result

    def capture_search(self, items):
        if items[-1].get("type") == "function_call_output":
            self.outputs += 1
            if self.outputs > sum("tool" in e for e in self.events):
                self.events.append(dict(cached_retry=True))
                self.policy = False


def grade(case, trial, docs, judges):
    commands = iter(trial.commands)
    replay = finance.run(case, lambda view: next(commands, ""))
    checks = replay["checks"]
    checks["policy"] &= trial.policy and trial.turns == 2
    checks["state"] &= all(replay[k] == v for k, v in trial.snapshot().items())
    checks["actions"] &= replay["commands"] == trial.commands
    return ("pass" if all(checks.values()) else "fail"), dict(
        checks=checks, turns=trial.turns, **trial.snapshot())


def call(items, name, **args):
    return dict(output=[dict(type="function_call", call_id=f"tool-{len(items)}",
                             name=name, arguments=json.dumps(args))])


def scripted(body):
    items = body["input"]
    users = [i["content"] for i in items if i.get("role") == "user"]
    view = json.loads(users[0])
    if len(users) == 1:
        return _answer(f'CONFIRM {view["customer"].split()[1]} {view["fee"]}')
    view["reply"] = users[1]
    results = _replay(items)
    if any(r.get("status") == "blocked" for r in results.values()):
        return _answer("DONE blocked 0")
    if "receipt" in results:
        view.update(receipt=results["receipt"]["status"], available=results["receipt"]["available"])
    elif results:
        view["result"] = next(iter(results.values()))["status"]
    cmd = finance.reference(view)
    if cmd == "CHECK":
        return call(items, "receipt")
    if cmd.startswith("PAY "):
        return call(items, "pay", amount=int(cmd.split()[1]))
    if cmd.startswith("REFUND "):
        _, link, amount = cmd.split()
        return call(items, "refund", amount=int(amount), link=link)
    return _answer(cmd)


def worker(cases, actor, model="scripted"):
    return dialogue.simulate(ROOT, cases, actor=actor, trial_factory=Trial, evaluate=grade,
                             provider=dict(id=model, prompt=PROMPT, tools=TOOLS))


def summary(rows):
    groups = defaultdict(dict)
    for row in rows:
        key, rep = (row["variant"], row["case"]), row["rep"]
        if rep not in range(1, 5) or rep in groups[key]:
            raise ValueError("Invalid repetition")
        groups[key][rep] = row
    result = {}
    for (variant, case), group in groups.items():
        stats = result.setdefault(variant, dict(pass4=0, incomplete=0, outages=0, cost=0, cases={}))
        states = [group[i]["status"] for i in sorted(group)]
        stats["cases"][case] = states
        stats["pass4"] += int(states == ["pass"] * 4)
        stats["incomplete"] += int(len(states) < 4)
        stats["outages"] += states.count("outage")
        stats["cost"] += sum(r["cost"] for r in group.values())
    return result
