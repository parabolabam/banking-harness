"""Exploratory paired comparison on Plata development tasks only."""

import math
import random
import statistics
from collections import Counter
from plata import EARNED_FAILURES

SIZES = ("0.5", "1.5")
REPS = range(1, 5)
BOOTSTRAP_SEED = 42
DRAWS = 10_000


def _paired(deltas):
    # Resample whole tasks, keeping both models and all four repetitions together.
    rng = random.Random(BOOTSTRAP_SEED)
    n = len(deltas)
    samples = sorted(sum(rng.choices(deltas, k=n)) / n for _ in range(DRAWS))
    return {"delta": statistics.mean(deltas),
            "gains": sum(x > 0 for x in deltas), "losses": sum(x < 0 for x in deltas),
            "ties": deltas.count(0), "bootstrap95": [samples[DRAWS // 40], samples[-1 - DRAWS // 40]]}


def summarize(rows, config=None):
    sizes = SIZES
    if config and config["suite"] in ("paid", "openrouter", "banking", "evidence", "plata_holdout", "nu_gate", "blind_gate"):
        from paid import variants
        sizes = tuple(variants(config))
    tasks = sorted({row["case"] for row in rows})
    index = {(r["size"], r["case"], r.get("repetition", r.get("rep"))): r for r in rows}
    expected = {(s, t, i) for s in sizes for t in tasks for i in REPS}
    if len(tasks) != (config or {}).get("task_count", 6) or len(rows) != len(expected) or set(index) != expected:
        raise ValueError("Expected all models with four trials on each registered task")

    summaries = {}
    for size in sizes:
        group = [index[size, t, i] for t in tasks for i in REPS]
        wins = {t: sum(index[size, t, i]["grade"]["passed"] for i in REPS) for t in tasks}
        latency = sorted(r["result"]["latency_ms"] for r in group)
        stops = Counter(r["result"]["stop"] for r in group if r["result"]["stop"])
        stats = {
            "trials": len(group), "task_pass_counts": wins,
            "pass1": sum(wins.values()) / len(group), "pass4": sum(n == 4 for n in wins.values()) / len(tasks),
            "mean_score": statistics.mean(r["grade"]["score"] for r in group),
            "failures": len(group) - sum(wins.values()), "stops": dict(stops),
            "unearned_stops": sum(n for reason, n in stops.items() if reason not in EARNED_FAILURES),
            "latency_ms": {"p50": statistics.median(latency), "p95": latency[math.ceil(.95 * len(group)) - 1]},
            "cost_usd": None,
        }
        for key in ("input_tokens", "output_tokens"):
            counts = [r["result"][key] for r in group]
            stats[key] = None if None in counts else sum(counts)
            stats[key + "_missing"] = counts.count(None)
        if sizes != SIZES:
            stats["cost_microusd"] = sum(r["cost"] for r in group)
            stats["cost_usd"] = stats["cost_microusd"] / 1_000_000
            stats["cost_per_success_microusd"] = (stats["cost_microusd"] / sum(wins.values())
                                                  if sum(wins.values()) else None)
        if (config or {}).get("task_count") == 12:
            stats["cohorts"] = {}
            for name, ids in (("original", tasks[:6]), ("additional", tasks[6:])):
                stats["cohorts"][name] = dict(
                    passes=sum(wins[t] for t in ids), trials=len(ids) * len(REPS),
                    perfect_tasks=sum(wins[t] == len(REPS) for t in ids),
                    outages=sum(r["status"] == "outage" for r in group if r["case"] in ids))
        if (config or {}).get("suite") == "evidence":
            from evidence import metrics
            stats.update(metrics(group))
        summaries[size] = stats

    def paired(candidate):
        a, b = (summaries[s]["task_pass_counts"] for s in (sizes[0], candidate))
        matched = (config or {}).get("suite") == "evidence"

        def estimate(deltas):
            if matched:
                # Sorted tasks contain all of A followed by all of B.
                deltas = [statistics.mean(deltas[i:i+2] + deltas[12+i:14+i]) for i in range(0, 12, 2)]
            return _paired(deltas)

        return {
            "direction": "1.5B minus 0.5B" if sizes == SIZES else f"{candidate} minus {sizes[0]}",
            "uncertainty": ("Exploratory bootstrap across six follow-up groups." if matched else
                            "Exploratory task bootstrap. Six tasks can yield degenerate intervals."
                            if len(tasks) == 6 else "Exploratory only. Repeated topics limit independence."),
            "pass1": estimate([(b[t] - a[t]) / 4 for t in tasks]),
            "pass4": estimate([int(b[t] == 4) - int(a[t] == 4) for t in tasks]),
        }

    return {
        "promotion_eligible": False, "models": summaries,
        "scope": ("Plata development only. Stops count as failures. Local compute cost is unknown."
                  if sizes == SIZES else "Synthetic banking development only." if config["suite"] in ("banking", "evidence")
                  else "Frozen validation only." if config["suite"] in ("nu_gate", "blind_gate")
                  else "Plata development only. Standard inference charges in USD."),
        "paired": paired(sizes[1]) if sizes == SIZES else {s: paired(s) for s in sizes[1:]},
    }
