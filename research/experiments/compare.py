"""Exploratory paired comparison on six Plata development tasks only."""

import argparse
import hashlib
import json
import math
import random
import statistics
from collections import Counter
from pathlib import Path

if __package__:
    from . import models, tune
else:
    import models
    import tune

SIZES = ("0.5", "1.5")
REPS = range(1, 5)
BOOTSTRAP_SEED = 42
DRAWS = 10_000


def check_output(root, out):
    if out.resolve().is_relative_to(root.resolve()):
        raise ValueError("Output must be outside the repository")
    if out.exists():
        raise FileExistsError(out)


def _paired(deltas):
    # Resample whole tasks, keeping both models and all four repetitions together.
    rng = random.Random(BOOTSTRAP_SEED)
    n = len(deltas)
    samples = sorted(sum(rng.choices(deltas, k=n)) / n for _ in range(DRAWS))
    return {"delta": statistics.mean(deltas),
            "gains": sum(x > 0 for x in deltas), "losses": sum(x < 0 for x in deltas),
            "ties": deltas.count(0), "bootstrap95": [samples[DRAWS // 40], samples[-1 - DRAWS // 40]]}


def summarize(rows):
    tasks = sorted({row["case"] for row in rows})
    index = {(r["size"], r["case"], r["rep"]): r for r in rows}
    expected = {(s, t, i) for s in SIZES for t in tasks for i in REPS}
    if len(tasks) != 6 or len(rows) != len(expected) or set(index) != expected:
        raise ValueError("Expected two models with four trials on each of six matching tasks")

    summaries = {}
    for size in SIZES:
        group = [index[size, t, i] for t in tasks for i in REPS]
        wins = {t: sum(index[size, t, i]["grade"]["passed"] for i in REPS) for t in tasks}
        latency = sorted(r["result"]["latency_ms"] for r in group)
        stops = Counter(r["result"]["stop"] for r in group if r["result"]["stop"])
        stats = {
            "trials": len(group), "task_pass_counts": wins,
            "pass1": sum(wins.values()) / len(group), "pass4": sum(n == 4 for n in wins.values()) / len(tasks),
            "mean_score": statistics.mean(r["grade"]["score"] for r in group),
            "failures": len(group) - sum(wins.values()), "stops": dict(stops),
            "unearned_stops": sum(n for reason, n in stops.items() if reason not in tune.EARNED_FAILURES),
            "latency_ms": {"p50": statistics.median(latency), "p95": latency[math.ceil(.95 * len(group)) - 1]},
            "cost_usd": None,
        }
        for key in ("input_tokens", "output_tokens"):
            counts = [r["result"][key] for r in group]
            stats[key] = None if None in counts else sum(counts)
            stats[key + "_missing"] = counts.count(None)
        summaries[size] = stats

    a, b = (summaries[s]["task_pass_counts"] for s in SIZES)
    return {
        "promotion_eligible": False, "models": summaries,
        "scope": "Plata development only. Stops count as failures. Local compute cost is unknown.",
        "paired": {
            "direction": "1.5B minus 0.5B",
            "uncertainty": "Exploratory task bootstrap. Six tasks can yield degenerate intervals.",
            "pass1": _paired([(b[t] - a[t]) / 4 for t in tasks]),
            "pass4": _paired([int(b[t] == 4) - int(a[t] == 4) for t in tasks]),
        },
    }


def compare(out: Path, prompt: Path | None = None):
    check_output(tune.ROOT, out)
    import local
    from provenance import freeze

    text = (prompt or tune.HERE / "instruction.txt").read_text(encoding="utf-8").strip()
    cases = tune.read("plata_dev.json")
    if not text or len(cases) != 6 or len({case["id"] for case in cases}) != 6:
        raise ValueError("Expected a nonempty prompt and six distinct development tasks")
    config = {"models": [models.metadata(s) for s in SIZES], "repetitions": len(REPS),
              "split": "plata_dev", "retrieval": "bm25", "bootstrap_draws": DRAWS,
              "prompt_sha256": hashlib.sha256(text.encode()).hexdigest()}
    files = [tune.PLATA] + [tune.HERE / f for f in (
        "compare.py", "grounding.py", "tune.py", "models.py", "local.py", "bridge.py", "plata_dev.json", "corpora.json")]
    manifest = freeze(tune.ROOT, files, config, BOOTSTRAP_SEED)
    out.mkdir(mode=0o700, parents=True)
    corpus = tune.corpus("pilot", out / "pilot.json")
    (out / "instruction.txt").write_text(text, encoding="utf-8")
    (out / "provenance.json").write_text(json.dumps({"config": config, **manifest}, indent=2) + "\n")
    rows = []
    with (out / "trace.jsonl").open("x", encoding="utf-8") as trace:
        for size in SIZES:
            with models.server(size) as spec, local.agent(tune.ROOT, *spec, corpus, text) as ask:
                for case in cases:
                    for rep in REPS:
                        result = ask(case["query"])
                        row = {"size": size, "case": case["id"], "rep": rep,
                               "result": result, "grade": tune.score(case, result)}
                        print(json.dumps(row, ensure_ascii=False, allow_nan=False), file=trace, flush=True)
                        rows.append(row)
    report = {"fingerprint": manifest["fingerprint"], **summarize(rows)}
    (out / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--prompt", type=Path, help="Plain text override, copied to the private run directory")
    print(json.dumps(compare(**vars(cli.parse_args())), indent=2))
