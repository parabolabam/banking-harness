"""Serial actor transport for dynamic read-only tasks. Simulator costs are separate."""
from contextlib import contextmanager
from hashlib import sha256
from http.server import HTTPServer, BaseHTTPRequestHandler
import json
from pathlib import Path
import secrets
import sys
import threading

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "experiments"))
try:
    from ledger import BudgetPause, Ledger
    import paid
    import openrouter
finally:
    sys.path.pop(0)


def plan(route, total, trial):
    if type(total) is not int or type(trial) is not int or not 0 < trial <= total:
        raise ValueError("Invalid actor limits")
    cfg = openrouter.settings()
    card = dict(paid.variants(cfg)[route], input_bound=131072)
    if trial < paid.reservation(card, cfg["max_output_tokens"]):
        raise ValueError("Actor budget cannot fund one request")
    files = [Path(__file__), *(HERE.parent / "experiments" / f for f in
                               ("ledger.py", "paid.py", "openrouter.py"))]
    return dict(models=[card], max_output_tokens=cfg["max_output_tokens"],
                limits=dict(total=total, trial=trial, concurrency=1, roles={"agent": total}),
                sources={f.name: sha256(f.read_bytes()).hexdigest() for f in files})


class Gateway(openrouter.Meter):
    def __init__(self, db, cfg, prompt, names):
        super().__init__(db, cfg)
        self.model, = cfg["models"]
        self.prompt, self.names = prompt, sorted(names)
        self.owner = None
        self.index = 0
        self.error = None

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
        data, call = self.exchange(body)
        self.db.settle(token, call["cost_microusd"])
        self.calls.append(call)
        return data


@contextmanager
def relay(cfg, folder, fingerprint, prompt, names):
    limits = cfg["limits"]
    expected = plan(cfg["models"][0]["variant"], limits["total"], limits["trial"])
    if json.dumps(cfg, sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise ValueError("Actor plan changed")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / "actor.sqlite"
    path.touch(mode=0o600, exist_ok=False)
    db = Ledger(path, fingerprint, limits)
    gateway = Gateway(db, cfg, prompt, names)
    openrouter.check_prices(cfg["models"])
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
