"""Serial actor transport for dynamic read-only tasks. Simulator costs are separate."""
from contextlib import contextmanager
from hashlib import sha256
from http.server import HTTPServer, BaseHTTPRequestHandler
import json
from pathlib import Path
import re
import secrets
import sys
import threading

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "experiments"))
try:
    from ledger import BudgetPause, Ledger
    import paid
    import openrouter
    import receipts
finally:
    sys.path.pop(0)


LEDGERS = {"actor": "actor.sqlite", "support": "support.sqlite"}


def ledger_fingerprint(fingerprint, role):
    """Bind each ledger to one frozen acceptance run and one transport."""
    if (not isinstance(fingerprint, str) or not re.fullmatch("[0-9a-f]{64}", fingerprint)
            or role not in LEDGERS):
        raise ValueError("Invalid acceptance identity")
    return sha256(f"acceptance-v1:{role}:{fingerprint}".encode()).hexdigest()


def verify_receipts(folder, fingerprint, role):
    key = ledger_fingerprint(fingerprint, role)
    return receipts.verify(folder / LEDGERS[role], key)


def plan(route, total, trial):
    if type(total) is not int or type(trial) is not int or not 0 < trial <= total:
        raise ValueError("Invalid actor limits")
    cfg = openrouter.settings()
    card = dict(paid.variants(cfg)[route], input_bound=131072)
    if trial < paid.reservation(card, cfg["max_output_tokens"]):
        raise ValueError("Actor budget cannot fund one request")
    files = [Path(__file__), *(HERE.parent / "experiments" / f for f in
                               ("ledger.py", "cumulative.py", "paid.py", "openrouter.py",
                                "receipts.py", "provider_receipts.py"))]
    return dict(models=[card], max_output_tokens=cfg["max_output_tokens"],
                limits=dict(total=total, trial=trial, concurrency=1, roles={"agent": total}),
                sources={f.name: sha256(f.read_bytes()).hexdigest() for f in files})


def audit(db, trials, plans, limits, marker, *, local_zeros=None, components=None):
    """Replay each serial reservation and receipt in one SQLite snapshot."""
    if type(trials) is not int or trials < 1:
        raise ValueError("Invalid trial count")
    totals = {role: 0 for role in plans}
    index = 1
    charges = []
    with db._transaction() as conn:
        for row in conn.execute("SELECT * FROM calls ORDER BY rowid"):
            role = row["role"]
            if (row["trial"] != str(index) or index > trials or role not in plans
                    or row["reason"] is not None or row["actual"] is None):
                raise ValueError("Invalid charge order or settlement")
            if row["result"] is None:
                if role == "simulator" and charges and charges[-1][0] == "grader":
                    raise ValueError("Simulator call after grade")
                cfg = plans[role]
                bound = paid.reservation(cfg["models"][0], cfg["max_output_tokens"])
                if (row["amount"] != bound or not 0 < row["actual"] <= bound
                        or sum(totals.values()) + bound > limits["total"]
                        or totals[role] + bound > limits["roles"][role]
                        or sum(cost for _, cost in charges) + bound > limits["trial"]):
                    raise ValueError("Invalid reservation")
                charges.append((role, row["actual"]))
                totals[role] += row["actual"]
                continue
            result = json.loads(row["result"], object_pairs_hook=openrouter.unique_object)
            calls = result["calls"]
            zero = (local_zeros or {}).get(index)
            parts = (components or {}).get(index)
            required = {"simulator"} if zero is not None or parts is not None else set(plans)
            if (role != marker or row["amount"] or row["actual"]
                    or result.get("local_zero") != zero or result.get("components") != parts
                    or {r for r, _ in charges} != required
                    or len(calls) != len(charges)
                    or type(result.get("cost")) is not int or result["cost"] != sum(c for _, c in charges)):
                raise ValueError("Incomplete trial receipts")
            for (name, cost), call in zip(charges, calls, strict=True):
                cfg = plans[name]
                if (call.get("role", "agent") != name or type(call["cost_microusd"]) is not int
                        or call["cost_microusd"] != cost
                        or openrouter.billed(cfg["models"][0], call, cfg["max_output_tokens"]) != cost):
                    raise ValueError("Receipt and charge differ")
            index += 1
            charges = []
    if index != trials + 1 or charges:
        raise ValueError("Incomplete ledger")
    return totals


class Gateway(openrouter.Meter):
    def __init__(self, db, cfg, prompt, names):
        super().__init__(db, cfg)
        self.cfg = cfg
        self.model, = cfg["models"]
        self.prompt, self.names = prompt, sorted(names)
        self.owner = None
        self.index = 0
        self.error = None

    def report(self, trials):
        with self.lock:
            if self.active or self.error or self.index != trials:
                raise ValueError("Incomplete actor trials")
            return audit(self.db, trials, {"agent": self.cfg}, self.cfg["limits"], "agent")["agent"]

    def close_trial(self):
        with self.lock:
            if self.error or self.db.pending():
                raise BudgetPause("Unresolved actor charges or protocol")
            if self.active:
                self.active = False
                cost = self.db.trial_spend(self.key)
                if not self.calls or cost != sum(c["cost_microusd"] for c in self.calls):
                    raise BudgetPause("Incomplete actor billing")
                self.db.finish(self.db.reserve(self.key, "agent", 0), 0, dict(cost=cost, calls=self.calls))

    def wrap(self, start):
        def begin(config):
            with self.lock:
                current = threading.current_thread()
                if self.owner and self.owner is not current and self.owner.is_alive():
                    raise RuntimeError("Overlapping actor workers")
                self.owner = current
            self.close_trial()
            if sorted(t["name"] for t in config["tools"]) != self.names:
                raise ValueError("Actor tool drift")
            step = start(config)
            with self.lock:
                self.index += 1
                self.key = str(self.index)
                self.instructions = self.prompt + "\n\n" + config["instructions"]
                self.tools = [dict(type="function", strict=False, **t) for t in config["tools"]]
                for t in self.tools:
                    if not t["description"]:
                        del t["description"]
                self.calls, self.active = [], True
            return step
        return begin

    def _send(self, request):
        if (set(request) != {"model", "instructions", "tools", "input", "text", "store",
                             "parallel_tool_calls", "include"}
                or request["model"] != self.model["id"] or request["instructions"] != self.instructions
                or request["tools"] != self.tools or request["parallel_tool_calls"] is not False
                or request["store"] is not False or request["text"]["format"]["strict"] is not True
                or not isinstance(request["input"], list) or not request["input"]):
            raise ValueError("Unexpected actor request")
        request.update(service_tier="default", reasoning={"effort": self.model["effort"]},
                       max_output_tokens=self.maximum)
        self.prepare(request)
        body = json.dumps(request, ensure_ascii=False, allow_nan=False).encode()
        if len(body) > self.model["input_bound"] // 2:
            raise BudgetPause("Actor context limit")
        token = self.db.reserve(self.key, "agent", paid.reservation(self.model, self.maximum))
        data, call = self.db.dispatch(token, self.exchange, body)
        self.calls.append(call)
        return data


@contextmanager
def relay(cfg, folder, fingerprint, prompt, names):
    limits = cfg["limits"]
    expected = plan(cfg["models"][0]["variant"], limits["total"], limits["trial"])
    if json.dumps(cfg, sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise ValueError("Actor plan changed")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    key = ledger_fingerprint(fingerprint, "actor")
    path = folder / LEDGERS["actor"]
    path.touch(mode=0o600, exist_ok=False)
    db = Ledger(path, key, limits)
    gateway = Gateway(db, cfg, prompt, names)
    openrouter.check_prices(cfg["models"], account=db, required=limits["total"])
    route = "/" + secrets.token_hex(32) + "/v1/responses"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            try:
                self.connection.settimeout(10)
                size = int(self.headers["Content-Length"])
                if self.path != route or not 0 < size <= 131072:
                    raise ValueError("Invalid local request")
                data = gateway(json.loads(self.rfile.read(size), object_pairs_hook=openrouter.unique_object))
            except Exception:
                self.send_error(502)
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        gateway.url = f"http://127.0.0.1:{server.server_port}{route}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield gateway
        finally:
            server.shutdown()
            thread.join()
        gateway.close_trial()
