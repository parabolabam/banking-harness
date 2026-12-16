"""Serial simulator and grader transport for independent fixtures."""
from hashlib import sha256
import json
from pathlib import Path
import threading

from actor_meter import audit, BudgetPause, Ledger, openrouter, paid, plan as route_plan

ROLES = ("simulator", "grader")
CAP = 25_000_000


def plan(simulator, grader, simulator_limit, grader_limit, trial):
    amounts = dict(simulator=simulator_limit, grader=grader_limit)
    routes = dict(simulator=simulator, grader=grader)
    if any(type(n) is not int or not 0 < n <= CAP for n in (*amounts.values(), trial)):
        raise ValueError("Invalid support limits")
    total = sum(amounts.values())
    if not trial <= total <= CAP:
        raise ValueError("Invalid combined limit")
    cards = {role: route_plan(routes[role], amounts[role], min(trial, amounts[role]))
             for role in ROLES}
    minimum = sum(paid.reservation(c["models"][0], c["max_output_tokens"]) for c in cards.values())
    if trial < minimum:
        raise ValueError("Trial cannot fund both roles")
    return dict(**cards, limits=dict(roles=amounts, total=total, trial=trial, concurrency=1),
                source=sha256(Path(__file__).read_bytes()).hexdigest())


def validate(cfg):
    limits = cfg["limits"]
    expected = plan(*(cfg[r]["models"][0]["variant"] for r in ROLES),
                    *(limits["roles"][r] for r in ROLES), limits["trial"])
    if json.dumps(expected, sort_keys=True) != json.dumps(cfg, sort_keys=True):
        raise ValueError("Support plan drift")
    return expected


class Meter:
    def __init__(self, folder, fingerprint, cfg):
        self.cfg = validate(cfg)
        self.lock = threading.Lock()
        self.index = 0
        self.calls = []
        self.closed = False
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = folder / "support.sqlite"
        path.touch(mode=0o600, exist_ok=False)
        self.db = Ledger(path, fingerprint, self.cfg["limits"])
        openrouter.check_prices([self.cfg[r]["models"][0] for r in ROLES])

    def _finish(self):
        if {c["role"] for c in self.calls} != set(ROLES):
            raise ValueError("Incomplete support charges")
        key = str(self.index)
        if self.db.trial_spend(key) != sum(c["cost_microusd"] for c in self.calls):
            raise ValueError("Support charge mismatch")
        self.db.finish(self.db.reserve(key, "grader", 0), 0, dict(calls=self.calls))
        self.calls = []

    def send(self, index, role, messages):
        with self.lock:
            if self.closed or self.db.pending():
                raise BudgetPause("Closed or interrupted support meter")
            if (type(index) is not int or index <= 0 or index not in (self.index, self.index + 1)
                    or role not in ROLES or not isinstance(messages, list) or not messages
                    or any(not isinstance(m, dict) or set(m) != {"role", "content"}
                           or m["role"] not in ("user", "assistant", "system")
                           or not isinstance(m["content"], str) for m in messages)):
                raise ValueError("Invalid support request")
            if index != self.index:
                if self.index:
                    self._finish()
                self.index = index
            transport = openrouter.Meter(self.db, self.cfg[role])
            card, = self.cfg[role]["models"]
            transport.model = card
            request = dict(model=card["id"], input=messages, store=False, service_tier="default",
                           reasoning={"effort": card["effort"]}, max_output_tokens=transport.maximum)
            transport.prepare(request)
            body = json.dumps(request, ensure_ascii=False, allow_nan=False).encode()
            if len(body) > card["input_bound"] // 2:
                raise BudgetPause("Support context limit")
            token = self.db.reserve(str(index), role, paid.reservation(card, transport.maximum))
            data, call = transport.exchange(body)
            self.db.settle(token, call["cost_microusd"])
            self.calls.append(dict(role=role, **call))
            return data

    def report(self, trials):
        with self.lock:
            if self.db.pending():
                raise BudgetPause("Unresolved support charges")
            if type(trials) is not int or trials <= 0 or self.index != trials:
                raise ValueError("Support trial count mismatch")
            if not self.closed:
                self._finish()
                self.closed = True
            return audit(self.db, trials, {r: self.cfg[r] for r in ROLES}, self.cfg["limits"], "grader")
