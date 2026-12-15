"""Descriptive estimates for independent four-trial development scenarios."""

import math
from collections import Counter
from collections.abc import Callable

Vote = Callable[[], bool]


def majority(first: Vote, second: Vote, third: Vote) -> bool:
    """Call independent judges. The caller supplies separate judge contexts."""
    def vote(judge):
        result = judge()
        if type(result) is not bool:
            raise ValueError("expected a boolean verdict")
        return result

    a, b = vote(first), vote(second)
    return a if a == b else vote(third)


def _wilson(successes, n):
    """95% Wilson interval over eligible scenarios. Correlated scenarios can bias it."""
    if not n:
        return None
    z = 1.959963984540054
    scale = n + z * z
    center = (successes + z * z / 2) / scale
    margin = z * math.sqrt(successes * (1 - successes / n) + z * z / 4) / scale
    return [max(0, center - margin), min(1, center + margin)]


def _scores(rows):
    trials = Counter(row["scenario"] for row in rows)
    passes = Counter(row["scenario"] for row in rows if row["status"] == "pass")
    eligible = sum(n == 4 for n in trials.values())
    solved = sum(n == 4 for n in passes.values())
    return {
        "trials": len(rows),
        "scenarios": eligible,
        "pass1": passes.total() / len(rows) if rows else None,
        "pass4": solved / eligible if eligible else None,
        "pass4_wilson95": _wilson(solved, eligible),
    }


def report(rows: list[dict], scenarios: list[str], *, repetitions=4) -> dict:
    """Pass¹ uses eligible trials, Pass⁴ uses complete eligible groups only.

    Exclude invalid trials from both estimates and outages from capability.
    Charge all recorded attempts, including failures. Latency uses nearest rank.
    Eligibility only certifies data quality, never that a target was achieved.
    """
    if (not isinstance(scenarios, list) or not scenarios
            or any(not isinstance(s, str) or not s.strip() for s in scenarios)
            or len(set(scenarios)) != len(scenarios) or not isinstance(rows, list)):
        raise ValueError("expected a list of rows and unique nonempty scenario names")

    if repetitions not in (1, 4):
        raise ValueError("Expected one pilot repetition or four evaluation repetitions")
    remaining = {(s, i) for s in scenarios for i in range(1, repetitions + 1)}
    counts = dict.fromkeys(("pass", "fail", "invalid", "outage"), 0)
    required = {"scenario", "repetition", "status", "cost", "latency_ms"}
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or not required.issubset(row):
            raise ValueError(f"missing trial fields at row {index}")
        name, repetition, status = row["scenario"], row["repetition"], row["status"]
        cost, latency = row["cost"], row["latency_ms"]
        if (not isinstance(name, str) or type(repetition) is not int
                or (name, repetition) not in remaining):
            raise ValueError(f"unexpected or duplicate trial at row {index}")
        if not isinstance(status, str) or status not in counts:
            raise ValueError(f"invalid status at row {index}")
        if cost is not None and (type(cost) is not int or not 0 <= cost < 2**63):
            raise ValueError(f"invalid microUSD cost at row {index}")
        if type(latency) not in (int, float) or not 0 <= latency < math.inf:
            raise ValueError(f"invalid latency at row {index}")
        remaining.remove((name, repetition))
        counts[status] += 1

    operational = [r for r in rows if r["status"] != "invalid"]
    costs = [r["cost"] for r in rows]
    total = sum(costs) if costs and None not in costs else None
    latencies = sorted(r["latency_ms"] for r in rows)
    return {
        "complete": not remaining,
        "promotion_eligible": not remaining and not counts["invalid"] and not counts["outage"],
        "counts": counts,
        "capability": _scores([r for r in operational if r["status"] != "outage"]),
        "operational": _scores(operational),
        "latency_ms": {
            f"p{p}": latencies[math.ceil(p * len(rows) / 100) - 1] if rows else None
            for p in (50, 95)
        },
        "cost_microusd": total,
        "cost_per_success_microusd": total / counts["pass"] if total is not None and counts["pass"] else None,
    }
