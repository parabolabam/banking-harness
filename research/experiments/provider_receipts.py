"""Read the provider credit balance and verify individual receipts."""
from contextlib import closing
from decimal import Decimal, DecimalException, ROUND_CEILING, ROUND_FLOOR, localcontext
import http.client
import json
import os
import re


def _identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"gen-[A-Za-z0-9_-]{1,252}", value):
        raise ValueError("Invalid provider identifier")
    return value


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate field")
    return result


def _invalid_number(value):
    raise ValueError("Invalid number")


def _read(identifier=None):
    path = "/api/v1/credits" if identifier is None else "/api/v1/generation?id=" + _identifier(identifier)
    key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not key:
        raise ValueError("Missing provider key")
    try:
        with closing(http.client.HTTPSConnection("openrouter.ai", timeout=20)) as connection:
            connection.request("GET", path, headers={"Authorization": "Bearer " + key, "Accept": "application/json"})
            response = connection.getresponse()
            if response.status != 200:
                raise ValueError("Unexpected status")
            body = response.read(1048577)
            if len(body) > 1048576:
                raise ValueError("Response too large")
        data = json.loads(body, parse_float=Decimal, parse_constant=_invalid_number, object_pairs_hook=_unique)["data"]
        if not isinstance(data, dict):
            raise ValueError("Invalid data")
        return data
    except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, DecimalException, RecursionError):
        raise ValueError("Provider receipt request failed") from None


def _usd(value):
    if type(value) not in (int, Decimal):
        raise ValueError("Invalid provider amount")
    number = Decimal(value)
    if not number.is_finite() or number < 0 or number >= 10**13 or number.as_tuple().exponent < -30:
        raise ValueError("Invalid provider amount")
    return number


def credits():
    """Return available microUSD. Round down and exclude any overdraft."""
    data = _read()
    with localcontext() as ctx:
        ctx.prec = 50
        available = _usd(data.get("total_credits")) - _usd(data.get("total_usage"))
        return max(0, int((available * 1_000_000).to_integral_value(rounding=ROUND_FLOOR)))


def generation(identifier):
    """Return the metadata for exactly one generation."""
    data = _read(_identifier(identifier))
    if data.get("id") != identifier:
        raise ValueError("Provider receipt identifier mismatch")
    return data


def validate(identifier, call, receipt):
    """Check the provider receipt against a settled OpenRouter call."""
    _identifier(identifier)
    if (not isinstance(receipt, dict) or not isinstance(call, dict)
            or receipt.get("id") != identifier or call.get("generation_id", identifier) != identifier
            or receipt.get("cancelled") is not False or receipt.get("is_byok") is not False):
        raise ValueError("Invalid provider receipt")
    for field, local in (("provider_name", "provider"), ("model", "resolved_model")):
        value = receipt.get(field)
        if not isinstance(value, str) or not value.strip() or value != call.get(local):
            raise ValueError("Provider route mismatch")
    for field, local in (("native_tokens_prompt", "input_tokens"), ("native_tokens_completion", "output_tokens")):
        count = receipt.get(field)
        if type(count) is not int or type(call.get(local)) is not int or count != call[local] or count < 0:
            raise ValueError("Provider usage mismatch")
    amount = _usd(receipt.get("total_cost"))
    cost = call.get("cost_usd")
    with localcontext() as ctx:
        ctx.prec = 50
        micros = int((amount * 1_000_000).to_integral_value(rounding=ROUND_CEILING))
    if (not isinstance(cost, str) or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]{1,3})?", cost)
            or Decimal(cost) != amount or type(call.get("cost_microusd")) is not int
            or micros != call["cost_microusd"] or micros <= 0 or not call["input_tokens"]):
        raise ValueError("Provider cost mismatch")
    return True
