"""Serial, standard-tier Responses transport for the Plata development suite."""
import http.client
import json
import math
import os
import re
import threading
import tomllib
from contextlib import closing
from decimal import Decimal, ROUND_CEILING
from pathlib import Path

import cumulative
from ledger import BudgetPause

CONFIG = Path(__file__).with_name("configs") / "paid.toml"
INPUT_BOUND = 32768
EFFORTS = {"none", "low", "medium", "high", "xhigh", "max"}


def variants(config):
    """Read the frozen order, including manifests written before effort variants."""
    return {m.get("variant", m["id"]): m for m in config["models"]}


def settings():
    cfg = tomllib.loads(CONFIG.read_text())
    if set(cfg) != {"total", "trial", "models", "price_date", "source", "max_output_tokens"}:
        raise ValueError("Unexpected paid configuration")
    for name in ("total", "trial", "max_output_tokens"):
        if type(cfg[name]) is not int or not 0 < cfg[name] < 2**63:
            raise ValueError("Positive integer limits required")
    if not 16 <= cfg["max_output_tokens"] <= 4096:
        raise ValueError("Expected 16..4096 output tokens")
    cards = cfg.pop("models")
    if not isinstance(cards, list) or not cards:
        raise ValueError("At least one model required")
    cfg["models"] = []
    seen = set()
    for m in cards:
        if set(m) != {"id", "efforts", "input", "cached", "write", "output"}:
            raise ValueError("Invalid price card")
        name = m["id"]
        if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", name) or name in seen:
            raise ValueError("Invalid or duplicate model ID")
        seen.add(name)
        efforts = m.pop("efforts")
        if (not isinstance(efforts, list) or not efforts
                or any(not isinstance(e, str) or e not in EFFORTS for e in efforts)
                or len(set(efforts)) != len(efforts)):
            raise ValueError("Expected distinct fixed reasoning efforts")
        for field in ("input", "cached", "write", "output"):
            v = m[field]
            if type(v) not in (int, float) or not math.isfinite(v) or v <= 0:
                raise ValueError("Missing or invalid price")
        if not m["cached"] <= m["input"] <= m["write"]:
            raise ValueError("Invalid cache prices")
        if reservation(m, cfg["max_output_tokens"]) > min(cfg["trial"], cfg["total"]):
            raise ValueError("Budget cannot cover one request for " + name)
        cfg["models"].extend(dict(m, effort=e, variant=f"{name}@{e}") for e in efforts)
    total = cfg.pop("total")
    cfg["limits"] = dict(total=total, trial=cfg.pop("trial"), roles={"agent": total}, concurrency=1)
    cfg.update(service_tier="default", cache_ttl="30m", input_bound=INPUT_BOUND)
    return cfg


def reservation(model, maximum):
    bound = model.get("input_bound", INPUT_BOUND)
    return charge(model, bound, maximum, writes=bound)


def charge(model, inputs, outputs, cached=0, writes=0):
    if any(type(n) is not int or n < 0 for n in (inputs, outputs, cached, writes)) or cached + writes > inputs:
        raise ValueError("Invalid token usage")
    counts = {"input": inputs - cached - writes, "cached": cached, "output": outputs}
    if writes:
        counts["write"] = writes
    amount = sum(Decimal(str(model[k])) * n for k, n in counts.items())
    return int(amount.to_integral_value(rounding=ROUND_CEILING))


def verify_costs(config, rows, budget):
    prices = variants(config)
    for row in rows:
        total = 0
        for call in row["calls"]:
            model = prices[row["size"]]
            if config.get("gateway") == "openrouter":
                from openrouter import billed
                cost = billed(model, call, config["max_output_tokens"])
            else:
                cost = charge(model, call["input_tokens"], call["output_tokens"],
                              call["cached_tokens"], call["cache_write_tokens"] if "write" in model else 0)
            if cost != call["cost_microusd"]:
                raise ValueError("Call price mismatch")
            total += cost
        if not total or total != row["cost"] or total > config["limits"]["trial"]:
            raise ValueError("Trial price mismatch")
    if (budget["pending"] or budget["reserved"] or budget["spent"] > config["limits"]["total"]
            or sum(row["cost"] for row in rows) != budget["spent"]):
        raise ValueError("Ledger and metered costs disagree")


def post(body):
    cumulative.authorize()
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
        self.models = variants(config)
        self.maximum = config["max_output_tokens"]
        self.controlled = config.get("agent") == "savings-controller-v1"
        self.savings_prompt = config["prompt"] if config.get("suite") == "savings" else None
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
        script = self.query if isinstance(self.query, tuple) else (self.query,)
        users = [item for item in request["input"] if item.get("role") == "user"]
        expected = [{"role": "user", "content": text} for text in script]
        allowed = {"balance", "deposit"} if self.savings_prompt else {"search_knowledge"}
        if self.controlled:
            allowed = set()
        if self.savings_prompt and (request.get("instructions") != self.savings_prompt
                                    or {t["name"] for t in request["tools"]} != allowed):
            raise ValueError("Unexpected savings protocol")
        if (request["model"] != model["id"] or not users or request["input"][0] != expected[0]
                or users != expected[:len(users)]
                or any(t["type"] != "function" or t["name"] not in allowed for t in request["tools"])):
            raise ValueError("Unexpected model, task or tool")
        request.update(store=False, service_tier="default", reasoning={"effort": model["effort"]},
                       max_output_tokens=self.maximum)
        self.prepare(request)
        body = json.dumps(request, ensure_ascii=False, allow_nan=False).encode()
        if len(body) > model.get("input_bound", INPUT_BOUND) // 2:
            raise BudgetPause("Request exceeds the text input bound")
        token = self.db.reserve(self.key, "agent", reservation(model, self.maximum))
        data, call = self.db.dispatch(token, self.exchange, body)
        self.calls.append(call)
        return data

    def prepare(self, request):
        """OpenAI Direct uses the standard request as built."""

    def exchange(self, body):
        model = self.model
        data = post(body)
        response = json.loads(data)
        if response["model"] != model["id"] or response["service_tier"] != "default":
            raise ValueError("Unexpected billing tier or snapshot")
        usage = response["usage"]
        inputs, outputs = usage["input_tokens"], usage["output_tokens"]
        details = usage["input_tokens_details"]
        cached, writes = details["cached_tokens"], details["cache_write_tokens"]
        breakdown = details.get("cache_write_tokens_details")
        if breakdown is not None and (breakdown["ttl_12h_tokens"] != 0 or breakdown["ttl_30m_tokens"] != writes):
            raise ValueError("Unexpected cache lifetime")
        actual = charge(model, inputs, outputs, cached, writes)
        if not inputs or inputs > INPUT_BOUND or outputs > self.maximum:
            raise ValueError("Usage outside reservation")
        return data, dict(input_tokens=inputs, output_tokens=outputs, cached_tokens=cached,
                          cache_write_tokens=writes, cost_microusd=actual)
