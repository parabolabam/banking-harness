"""OpenRouter discovery, route locking and Responses billing for synthetic trials."""
import argparse
import json
import os
import re
import tomllib
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal, InvalidOperation, ROUND_CEILING
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

import paid
import cumulative
from ledger import BudgetPause

BASE = "https://openrouter.ai/api/v1"
CONFIG = Path(__file__).with_name("configs") / "openrouter.toml"
LOCK = CONFIG.with_suffix(".lock.json")
ROUTING = dict(allow_fallbacks=False, require_parameters=True, data_collection="deny")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(path, body=None):
    headers = {"Accept": "application/json"}
    if body is not None:
        if path not in ("/responses", "/chat/completions"):
            raise ValueError("Invalid inference path")
        key = os.environ.get("OPENROUTER_API_KEY", "").strip()
        if not key:
            raise BudgetPause("Missing OPENROUTER_API_KEY")
        cumulative.authorize()
        headers.update({"Authorization": "Bearer " + key,
                        "Content-Type": "application/json", "X-OpenRouter-Metadata": "enabled"})
    request = Request(BASE + path, data=body, headers=headers)
    limit = (4 if body else 16) << 20
    with build_opener(NoRedirect()).open(request, timeout=60 if body else 20) as response:
        data = response.read(limit + 1)
        if response.status != 200 or len(data) > limit:
            raise ValueError("Invalid OpenRouter response")
        if body is not None:
            headers = response.headers.get_all("X-Generation-Id", [])
            body_id = json.loads(data, object_pairs_hook=unique_object).get("id")
            if len(headers) > 1 or (headers and isinstance(body_id, str)
                                    and body_id.startswith("gen-") and body_id != headers[0]):
                raise ValueError("Ambiguous provider identifier")
            cumulative.capture(headers[0] if headers else body_id)
        return data


def post(body):
    try:
        return fetch("/responses", body)
    except HTTPError as exc:
        raise BudgetPause(f"OpenRouter HTTP {exc.code}. Check route compatibility and reconcile usage.") from None


def routes():
    cfg = tomllib.loads(CONFIG.read_text())
    if set(cfg) != {"models", "total", "trial", "max_output_tokens"} or not cfg["models"]:
        raise ValueError("Invalid OpenRouter configuration")
    for card in cfg["models"]:
        if (set(card) != {"id", "tag", "effort"} or card["effort"] not in paid.EFFORTS
                or not re.fullmatch(r"[a-z0-9][a-z0-9._-]*/[a-z0-9][a-z0-9._-]*", card["id"])
                or not re.fullmatch(r"[a-z0-9-]+(?:/[a-z0-9._-]+)*", card["tag"])):
            raise ValueError("Invalid OpenRouter model, tag or effort")
    return cfg


def rate(value):
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise ValueError("Missing or invalid USD amount") from None
    if not number.is_finite() or number < 0:
        raise ValueError("Invalid USD amount")
    return number * 1_000_000


def discover(card):
    name = card["id"]
    data = json.loads(fetch(f"/models/{name}/endpoints"))["data"]
    matches = [e for e in data["endpoints"] if e["tag"] == card["tag"]]
    if data["id"] != name or len(matches) != 1:
        raise ValueError("No unique route for " + name)
    endpoint = matches[0]
    feature = "temperature" if (name == "openai/gpt-4.1" and
                                card.get("upstream_id") == "gpt-4.1-2025-04-14") else "reasoning"
    if (endpoint["status"] != 0 or endpoint.get("service_tier") not in (None, "default")
            or not {"tools", feature, "max_tokens"} <= set(endpoint["supported_parameters"])):
        raise ValueError("Unavailable or incompatible endpoint for " + name)
    prices = endpoint["pricing"]
    tiers = prices.get("overrides", [])
    if "price_tier" in card:
        completion = endpoint.get("max_completion_tokens")
        context = endpoint.get("context_length")
        if (endpoint.get("max_prompt_tokens") != card["input_bound"] or tiers != [card["price_tier"]]
                or type(context) is not int or context < card["input_bound"] + card["output_bound"]
                or completion is not None and (type(completion) is not int or completion < card["output_bound"])):
            raise ValueError("Changed prompt limit or price tier for " + name)
        tiers = []
    if (rate(prices.get("request", 0)) or rate(prices.get("internal_reasoning", 0)) > rate(prices["completion"])
            or any(t.get("min_prompt_tokens", 0) <= card.get("input_bound", paid.INPUT_BOUND) for t in tiers)):
        raise ValueError("Unsupported price tier for " + name)
    fields = ("prompt", "completion", "input_cache_read", "input_cache_write", "input_cache_write_1h")
    rates = {k: format(rate(prices[k]).normalize(), "f") for k in fields if k in prices}
    return dict(id=name, tag=card["tag"], provider=endpoint["provider_name"], rates=rates)


def snapshot(cards=None):
    cards = cards or routes()["models"]
    with ThreadPoolExecutor(max_workers=4) as pool:
        catalog = pool.submit(fetch, "/models")
        records = list(pool.map(discover, cards))
        slugs = {m["id"]: m["canonical_slug"] for m in json.loads(catalog.result())["data"]}
        for record in records:
            record["canonical_slug"] = slugs[record["id"]]
        return records


def check_prices(models, *, account=None, required=1):
    if account is not None:
        cumulative.preflight(account, required)
    expected = [{k: model[k] for k in ("id", "canonical_slug", "tag", "rates", "provider")} for model in models]
    if snapshot(models) != expected:
        raise BudgetPause("Route or price changed. Refresh the lock and review a new plan.")


def settings():
    cfg = routes()
    for k in ("total", "trial", "max_output_tokens"):
        if type(cfg[k]) is not int or not 0 < cfg[k] < 2**63:
            raise ValueError("Positive integer limits required")
    if not 16 <= cfg["max_output_tokens"] <= 4096:
        raise ValueError("Invalid output limit")
    total, trial = cfg.pop("total"), cfg.pop("trial")
    cfg["limits"] = dict(total=total, trial=trial, roles={"agent": total}, concurrency=1)
    seen = set()
    for card, record in zip(cfg["models"], json.loads(LOCK.read_bytes()), strict=True):
        if any(card[k] != record[k] for k in ("id", "tag")):
            raise ValueError("Refresh the OpenRouter lock")
        rates = record["rates"]
        prompt, completion = Decimal(rates["prompt"]), Decimal(rates["completion"])
        ceiling = max(Decimal(v) for k, v in rates.items() if k != "completion")
        if min(prompt, completion) <= 0:
            raise ValueError("Expected paid text rates")
        label = f"{card['id']}@{card['effort']}:{card['tag']}"
        card.update(record, variant=label, input=str(prompt), output=str(completion), write=str(ceiling),
                    cached=rates.get("input_cache_read", str(prompt)))
        if label in seen or paid.reservation(card, cfg["max_output_tokens"]) > min(total, trial):
            raise ValueError("Duplicate variant or insufficient budget for " + label)
        seen.add(label)
    return dict(cfg, gateway="openrouter", source=BASE + "/models", routing=ROUTING,
                input_bound=paid.INPUT_BOUND)


def billed(model, call, maximum):
    """Actual OpenRouter credits in USD, rounded upward once per payment."""
    if (call["provider"] != model["provider"] or call["tag"] != model["tag"]
            or call["resolved_model"] not in (model["id"], model["canonical_slug"])):
        raise ValueError("Provider changed")
    for field, bound in (("input_tokens", model.get("input_bound", paid.INPUT_BOUND)), ("output_tokens", maximum)):
        if type(call[field]) is not int or not 0 <= call[field] <= bound:
            raise ValueError("Invalid usage")
    actual = rate(call["cost_usd"])
    ceiling = (Decimal(model["write"]) * call["input_tokens"]
               + Decimal(model["output"]) * call["output_tokens"])
    if "price_tier" in model and call["input_tokens"] < model["price_tier"]["min_prompt_tokens"]:
        rates = model["rates"]
        ceiling = (Decimal(rates["input_cache_write"]) * call["input_tokens"]
                   + Decimal(rates["completion"]) * call["output_tokens"])
    if actual > ceiling:
        raise ValueError("Charge exceeds locked rates for reported usage")
    cost = int(actual.to_integral_value(rounding=ROUND_CEILING))
    if not call["input_tokens"] or not 0 < cost <= paid.reservation(model, maximum):
        raise ValueError("Unconfirmed or excessive charge")
    return cost


def unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate OpenRouter field")
    return obj


def normalize(data, model):
    """Translate observed gateway shapes at the transport boundary only."""
    if model not in ("google/gemini-4-neon", "deepseek/deepseek-v4.1-flash-1017", "anthropic/claude-haiku-5.5"):
        return data
    response = json.loads(data)
    items = response.get("output")
    if not isinstance(items, list) or not items or not all(isinstance(i, dict) for i in items):
        return data
    if any(i.get("status") not in (None, "completed") for i in items):
        return data
    kinds = [i.get("type") for i in items]
    if any(i.get("call_id") or i.get("arguments") for i in items if i.get("type") == "reasoning"):
        return data
    if model == "anthropic/claude-haiku-5.5":
        parts = items[0].get("content")
        final = (kinds == ["reasoning", "message"] and response.get("status") == "completed"
                 and items[1].get("role") == "assistant" and items[1].get("status") == "completed"
                 and items[1].get("phase") in (None, "final_answer"))
        if (not (final or kinds == ["reasoning", "function_call"]) or items[0].get("encrypted_content")
                or items[0].get("status") != "completed" or not isinstance(parts, list) or not parts
                or not all(isinstance(part, dict) and part.get("type") == "reasoning_text" for part in parts)):
            return data
        # Do not replay plaintext reasoning. Preserve the response item and bill.
        response["output"] = items[1:]
    elif model.startswith("google/") and kinds in (["message", "reasoning"], ["reasoning", "message", "reasoning"]):
        # No continuation after a final answer. The Go decoder checks the message.
        response["output"] = [items[-2]]
    elif (model.startswith("deepseek/") and kinds == ["reasoning", "message"]
          and not items[0].get("encrypted_content") and items[1].get("role") == "assistant"):
        # The unencrypted prefix cannot be replayed. Keep the final answer intact.
        response["output"] = items[1:]
    elif kinds in (["reasoning", "function_call"], ["reasoning", "reasoning", "function_call"]):
        response["output"] = [i for i in items if i.get("type") != "reasoning" or i.get("encrypted_content")]
    elif (model.startswith("deepseek/") and kinds == ["message", "function_call"]
          and items[0].get("phase") is None and items[0].get("role") == "assistant"):
        items[0]["phase"] = "commentary"
    else:
        return data
    return json.dumps(response, ensure_ascii=False).encode()


class Meter(paid.Meter):
    def prepare(self, request):
        model = self.model
        # This optional flag is not advertised on all tool-capable routes.
        # The Go runtime still rejects parallel batches in serial mode.
        request.pop("parallel_tool_calls", None)
        request["provider"] = dict(ROUTING, only=[model["tag"]], max_price={
            "prompt": model["input"], "completion": model["output"], "request": "0"})

    def exchange(self, body):
        data = post(body)
        response = json.loads(data, parse_float=Decimal, object_pairs_hook=unique_object)
        return normalize(data, self.model["id"]), self.charge_record(response)

    def charge_record(self, response):
        meta = response["openrouter_metadata"]
        selected, = [e for e in meta["endpoints"]["available"] if e["selected"]]
        if (meta["is_byok"] is not False or meta["attempt"] != 1
                or meta["requested"] != self.model["id"]
                or response["model"] not in (self.model["id"], self.model["canonical_slug"])):
            raise ValueError("Unexpected upstream route")
        usage = response["usage"]
        if type(usage.get("cost")) not in (int, Decimal):
            raise ValueError("Missing cost")
        tier = response.get("service_tier")
        if tier not in (None, "default"):
            if (tier != "provisioned" or self.model["id"] != "google/gemini-4-neon"
                    or usage.get("is_byok") is not False
                    or usage["cost"] * 1_000_000 > (usage["input_tokens"] * Decimal(self.model["input"])
                                                   + usage["output_tokens"] * Decimal(self.model["output"]))):
                raise ValueError("Unexpected billing tier or price")
        call = dict(service_tier=tier, provider=selected["provider"], tag=self.model["tag"], cost_usd=str(usage["cost"]),
                    resolved_model=selected["model"],
                    input_tokens=usage["input_tokens"], output_tokens=usage["output_tokens"])
        call["cost_microusd"] = billed(self.model, call, self.maximum)
        return call


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="Update the price lock for configured routes")
    if parser.parse_args().refresh:
        records = snapshot()
        LOCK.write_text(json.dumps(records, indent=2, sort_keys=True) + "\n")
        print(f"Updated {len(records)} routes in {LOCK.name}")
    else:
        for model in json.loads(fetch("/models"))["data"]:
            if (model.get("architecture", {}).get("output_modalities") != ["text"]
                    or ":" in model["id"]
                    or not {"tools", "reasoning", "max_tokens"} <= set(model.get("supported_parameters", []))):
                continue
            prices = model["pricing"]
            if any(Decimal(prices.get(k, "-1")) <= 0 for k in ("prompt", "completion")):
                continue
            print(model["id"], rate(prices["prompt"]), rate(prices["completion"]))
