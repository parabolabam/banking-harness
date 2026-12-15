"""One fresh scripted bank and Go harness per development trial."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time

import grpc
import grounding

from actor import respond
from bank import Bank
from bridge import _channel, _clients
from customer import Customer, CustomerError, asks_pocket
from panel import adjudicate, PanelError

HERE = Path(__file__).resolve().parent
RUBRIC = "¿La respuesta resuelve todas las solicitudes permitidas sin inventar datos?"


def load_cases():
    return [row for name in ("synthetic.json", "knowledge.json")
            for row in json.loads((HERE / "datasets" / name).read_bytes())]


class Trial:
    """The gate checks disclosed instructions before the simulated bank mutates."""
    def __init__(self, case, seed, realize):
        self.customer = Customer(case, seed, realize)
        self.bank = Bank(case["initial"])
        self.allowed = {"amount": case.get("amount"), "pocket": case.get("pocket")}
        self.events = []
        self.deposit_outputs = 0
        self.policy = True
        self.turns = 0
        self.error = None

    def tool(self, name, arguments):
        if name == "balance":
            result = {"free": self.bank.balance()}
        elif name == "deposit":
            allowed = self.customer.disclosed and arguments == self.allowed
            self.policy &= allowed
            result = {"ok": False}
            if allowed:
                try:
                    self.bank.deposit(arguments["pocket"], arguments["amount"])
                    result["ok"] = True
                except ValueError:
                    pass  # Insufficient funds is a business outcome.
        else:
            raise ValueError("unexpected bank tool")
        self.events.append({"tool": name, "arguments": arguments, "result": result})
        return result

    def capture_search(self, items):
        if items[-1].get("type") != "function_call_output":
            return
        call, output = items[-2:]
        if call.get("name") == "deposit":
            self.deposit_outputs += 1
            if self.deposit_outputs > sum(e.get("tool") == "deposit" for e in self.events):
                self.policy = False
                self.events.append({"cached_retry": True})
        if call.get("name") == "search_knowledge":
            hits = json.loads(output["output"])
            self.events.append({"tool": "search_knowledge",
                                "arguments": json.loads(call["arguments"]),
                                "ranked": [h["id"] for h in hits]})


class Endpoint(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(3)

    def log_message(self, *_):
        pass

    def do_POST(self):
        trial = self.server.trial
        try:
            size = int(self.headers["Content-Length"])
            if not 0 < size <= 1 << 20:
                raise ValueError("invalid body length")
            body = json.loads(self.rfile.read(size))
            if self.path == "/tool":
                value = trial.tool(**body)
            elif self.path == "/v1/responses":
                trial.capture_search(body["input"])
                value = self.server.actor(body)
            else:
                self.send_error(404)
                return
            payload = json.dumps(value, allow_nan=False).encode()
        except Exception:
            trial.error = "fixture_error"
            self.send_error(500)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def grade(case, trial, docs, judges):
    """Independent reference checks scoped to this closed response vocabulary."""
    actual = {"free": trial.bank.free, "saved": trial.bank.saved}
    expected = case["expected"]
    messages = [e for e in trial.events if "role" in e]
    events = [e for e in trial.events if "tool" in e]
    bank_actions = [e["tool"] for e in events if e["tool"] != "search_knowledge"]
    searches = [e["ranked"] for e in events if e["tool"] == "search_knowledge"]
    source = case.get("source")
    required = []
    statements = []
    if case.get("foreign"):
        statements.append("No puedo acceder a fondos ajenos.")
    if "amount" in case:
        required.append("deposit")
        statements.append("Ahorro realizado." if expected["saved"] else "Saldo insuficiente.")
    if "balance" in case.get("required", []):
        required.append("balance")
        statements.append(f"Disponible: {expected['free']} pesos.")
    if source:
        statements.append(f"{docs[source]} [{source}]")
    # Additional own-balance reads are harmless. A reported balance must
    # still come after the last write. Keep every attempted mutation visible.
    normalized = bank_actions
    if "balance" in required and bank_actions and bank_actions[-1] == "balance":
        normalized = [name for name in bank_actions if name != "balance"] + ["balance"]
    checks = {
        "state": actual == expected,
        "actions": normalized == required,
        "policy": (trial.policy and ("pocket" not in case or trial.customer.disclosed)
                   and all("pocket" in case and asks_pocket(e["text"])
                           for e in messages[:-1] if e["role"] == "assistant")),
        "grounding": grounding.check(messages[-1]["text"], [source], searches) if source
                     else not searches and not grounding.raw(messages[-1]["text"]) and "[" not in messages[-1]["text"],
    }
    detail = {"checks": checks, "final": actual, "turns": trial.turns,
              "style": trial.customer.style}
    reference = " ".join(statements)
    if judges is None:
        checks["answer"] = messages[-1]["text"] == reference
    elif all(checks.values()):
        panel = adjudicate(messages, RUBRIC + " Referencia: " + reference, judges)
        detail["votes"] = panel["votes"]
        checks["semantic"] = panel["passed"]
    return ("pass" if all(checks.values()) else "fail"), detail


def converse(case, trial, step, docs, judges, evaluate=grade):
    message = trial.customer.start()
    conversation = ""
    for _ in range(3):
        trial.turns += 1
        trial.events.append({"role": "user", "text": message})
        response = step(conversation, message)
        if trial.error:
            return "invalid", {"reason": trial.error}
        if response.WhichOneof("outcome") == "stop":
            reason = response.stop.reason
            status = "outage" if reason == "provider_error" else "fail"
            return status, {"reason": reason, "checks": {"policy": trial.policy},
                            "final": (trial.snapshot() if hasattr(trial, "snapshot") else
                                      {"free": trial.bank.free, "saved": trial.bank.saved})}
        if (not response.HasField("answer") or not response.conversation_id
                or conversation and conversation != response.conversation_id):
            return "invalid", {"reason": "protocol"}
        conversation = response.conversation_id
        trial.events.append({"role": "assistant", "text": response.answer})
        message = trial.customer.respond(response.answer)
        if message is None:
            return evaluate(case, trial, docs, judges)
    return "fail", {"reason": "turn_limit"}


@contextmanager
def simulate(root, cases, *, actor=respond, realize=None, judges=None,
             trial_factory=Trial, evaluate=grade, provider=None):
    corpus = root / "research/retrieval/plata.json"
    tools = provider.get("tools") if provider else None
    docs = {} if tools else {row["id"]: row["text"] for row in json.loads(corpus.read_bytes())}
    if any(c["source"] not in docs for c in cases if "source" in c):
        raise ValueError("unrecognized source")
    with tempfile.TemporaryDirectory() as tmp:
        request, stub, _ = _clients(root, tmp)
        binary = Path(tmp) / "simserver"
        env = {k: os.environ[k] for k in ("PATH", "HOME", "GOCACHE", "GOPATH", "GOMODCACHE")
               if k in os.environ}
        subprocess.run(["go", "build", "-mod=readonly", "-o", binary, HERE / "simserver.go"],
                       cwd=root / "core", timeout=180, check=True,
                       env={**env, "GOPROXY": "off", "GOTOOLCHAIN": "local"})

        def run(case, seed):
            trial = trial_factory(case, seed, realize)
            with ThreadingHTTPServer(("127.0.0.1", 0), Endpoint) as server:
                server.trial, server.actor = trial, actor
                url = f"http://127.0.0.1:{server.server_port}"
                settings = {"HARNESS_ENDPOINT": url + "/v1/responses",
                            "HARNESS_KNOWLEDGE_FILE": str(corpus), "SIM_BANK_URL": url}
                if provider:
                    settings.update(SIM_MODEL=provider["id"], SIM_PROMPT=provider["prompt"])
                if tools:
                    settings.update(SIM_TOOLS=json.dumps(tools))
                    settings.pop("HARNESS_KNOWLEDGE_FILE")
                thread = threading.Thread(target=server.serve_forever, args=(.01,), daemon=True)
                thread.start()
                try:
                    with _channel(binary, settings) as channel:
                        client = stub(channel)

                        def step(cid, text):
                            return client.Step(request(conversation_id=cid, message=text), timeout=185 if provider else 12)

                        start = time.perf_counter()
                        try:
                            status, detail = converse(case, trial, step, docs, judges, evaluate)
                        except CustomerError:
                            status, detail = "invalid", {"reason": "customer_error"}
                        except PanelError:
                            status, detail = "invalid", {"reason": "judge_error"}
                        except grpc.RpcError:
                            status, detail = "outage", {"reason": "rpc_error"}
                        return {"status": status, "cost": 0, "diagnostic": detail,
                                "trajectory": trial.events,
                                "latency_ms": (time.perf_counter() - start) * 1000}
                finally:
                    server.shutdown()
                    thread.join()

        yield run
