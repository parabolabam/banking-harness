"""Serial, standard-tier Responses transport for the Plata development suite."""
import http.client
import json
import math
import os
import threading
import tomllib
from contextlib import closing
from decimal import Decimal, ROUND_CEILING
from pathlib import Path

from ledger import BudgetPause

CONFIG = Path(__file__).with_name("configs") / "paid.toml"
MODELS = ("gpt-5.4-2026-03-05", "gpt-5.4-mini-2026-03-17", "gpt-5.4-nano-2026-03-17")
INPUT_BOUND = 65536


def settings():
    cfg = tomllib.loads(CONFIG.read_text())
    if set(cfg) != {"total", "trial", "models", "price_date", "source", "max_output_tokens"}:
        raise ValueError("Unexpected paid configuration")
    for name in ("total", "trial", "max_output_tokens"):
        if type(cfg[name]) is not int or not 0 < cfg[name] < 2**63:
            raise ValueError("Positive integer limits required")
    if not 16 <= cfg["max_output_tokens"] <= 4096:
        raise ValueError("Expected 16..4096 output tokens")
    if tuple(m["id"] for m in cfg["models"]) != MODELS:
        raise ValueError("Unsupported snapshot list")
    for m in cfg["models"]:
        if set(m) != {"id", "input", "cached", "output"} or m["cached"] > m["input"]:
            raise ValueError("Invalid price card")
        for field in ("input", "cached", "output"):
            v = m[field]
            if type(v) not in (int, float) or not math.isfinite(v) or v <= 0:
                raise ValueError("Missing or invalid price")
    total = cfg.pop("total")
    cfg["limits"] = dict(total=total, trial=cfg.pop("trial"), roles={"agent": total}, concurrency=1)
    cfg.update(service_tier="default", reasoning="none", input_bound=INPUT_BOUND)
    return cfg


def charge(model, inputs, outputs, cached=0):
    if any(type(n) is not int or n < 0 for n in (inputs, outputs, cached)) or cached > inputs:
        raise ValueError("Invalid token usage")
    amount = sum(Decimal(str(model[k])) * n for k, n in
                 (("input", inputs - cached), ("cached", cached), ("output", outputs)))
    return int(amount.to_integral_value(rounding=ROUND_CEILING))


def verify_costs(config, rows, budget):
    prices = {m["id"]: m for m in config["models"]}
    for row in rows:
        total = 0
        for call in row["calls"]:
            cost = charge(prices[row["size"]], call["input_tokens"], call["output_tokens"],
                          call["cached_tokens"])
            if cost != call["cost_microusd"]:
                raise ValueError("Call price mismatch")
            total += cost
        if not total or total != row["cost"] or total > config["limits"]["trial"]:
            raise ValueError("Trial price mismatch")
    if (budget["pending"] or budget["reserved"] or budget["spent"] > config["limits"]["total"]
            or sum(row["cost"] for row in rows) != budget["spent"]):
        raise ValueError("Ledger and metered costs disagree")


def post(body):
    with closing(http.client.HTTPSConnection("api.openai.com", timeout=60)) as client:
        client.request("POST", "/v1/responses", body, {
            "Authorization": "Bearer " + os.environ["OPENAI_API_KEY"],
            "Content-Type": "application/json"})
        with client.getresponse() as response:
            data = response.read((4 << 20) + 1)
            if response.status != 200 or len(data) > 4 << 20:
                raise BudgetPause("Unconfirmed provider charge")
            return data


class Meter:
    """One serial Go worker. Only the relay thread may dispatch an HTTP request."""
    def __init__(self, db, config):
        self.db = db
        self.models = {m["id"]: m for m in config["models"]}
        self.maximum = config["max_output_tokens"]
        self.lock = threading.Lock()
        self.active = False

    def run(self, key, model, query, evaluate):
        with self.lock:
            if self.db.trial_spend(key):
                raise BudgetPause("Interrupted charged trial requires review")
            self.key, self.model, self.query = key, self.models[model], query
            self.active, self.error, self.calls = True, None, []
        try:
            row = evaluate()
        finally:
            with self.lock:
                self.active = False
        if self.error or not self.calls:
            raise BudgetPause(self.error or "No accounted Responses call")
        row.update(cost=self.db.trial_spend(key), calls=self.calls)
        return row

    def __call__(self, request):
        with self.lock:
            if not self.active or self.error:
                raise ValueError("No active trial")
            try:
                return self._send(request)
            except Exception as exc:
                self.error = str(exc) if isinstance(exc, BudgetPause) else "Review the unsettled request"
                raise ValueError("Paid request paused") from None

    def _send(self, request):
        model = self.model
        if (request["model"] != model["id"] or request["input"][0] != {"role": "user", "content": self.query}
                or any(t["type"] != "function" or t["name"] != "search_knowledge" for t in request["tools"])):
            raise ValueError("Unexpected model, task or tool")
        request.update(store=False, service_tier="default", reasoning={"effort": "none"},
                       max_output_tokens=self.maximum)
        body = json.dumps(request, ensure_ascii=False, allow_nan=False).encode()
        if len(body) > INPUT_BOUND // 2:
            raise BudgetPause("Request exceeds the text input bound")
        token = self.db.reserve(self.key, "agent", charge(model, INPUT_BOUND, self.maximum))
        data = post(body)
        response = json.loads(data)
        if response["model"] != model["id"] or response["service_tier"] != "default":
            raise ValueError("Unexpected billing tier or snapshot")
        usage = response["usage"]
        inputs, outputs = usage["input_tokens"], usage["output_tokens"]
        cached = usage["input_tokens_details"]["cached_tokens"]
        actual = charge(model, inputs, outputs, cached)
        if not inputs or inputs > INPUT_BOUND or outputs > self.maximum:
            raise ValueError("Usage outside reservation")
        self.db.settle(token, actual)
        self.calls.append(dict(input_tokens=inputs, output_tokens=outputs, cached_tokens=cached,
                               cost_microusd=actual))
        return data
