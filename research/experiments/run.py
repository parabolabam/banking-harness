"""Reproducible, budgeted development runs on a single POSIX host."""

import argparse
from contextlib import nullcontext
from itertools import groupby
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import tempfile

from bank import exercise
from bridge import offline
from dialogue import load_cases, simulate
from ledger import BudgetPause, Ledger
from provenance import freeze, trial_seed
from scoring import report

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA = HERE.parent / "retrieval"
SETS = HERE / "datasets"
ROUTER_SUITES = {"openrouter", "banking"}
GATEWAYS = {"banking": "OPENROUTER_API_KEY", "paid": "OPENAI_API_KEY", "openrouter": "OPENROUTER_API_KEY"}
MODEL_SUITES = {"plata", *GATEWAYS}
SUITES = {"banking": SETS / "banking.json", "dialogue": SETS / "knowledge.json", "bank": SETS / "synthetic.json",
          "retrieval": DATA / "queries.json", "plata": SETS / "plata_dev.json",
          "paid": SETS / "plata_dev.json", "openrouter": SETS / "plata_dev_v3.json"}
LIMITS = {"total": 0, "trial": 0, "concurrency": 1,
          "roles": dict.fromkeys(["agent", "simulator", "judges", "optimizer"], 0)}
ARTIFACTS = ("manifest.json", "trials.jsonl", "report.json")


def encode(value):
    return (json.dumps(value, sort_keys=True, allow_nan=False, ensure_ascii=False) + "\n").encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def cases(suite):
    rows = load_cases() if suite == "dialogue" else json.loads(SUITES[suite].read_bytes())
    if suite == "retrieval":
        for row in rows:
            row["id"] = digest(row["query"].encode())[:16]
    if not rows or len(set(r["id"] for r in rows)) != len(rows):
        raise ValueError("empty suite or duplicate case")
    return rows


def build_plan(suite, seed, prompt=None):
    if suite not in SUITES or type(seed) is not int or not 0 <= seed < 2**63:
        raise ValueError("expected a development suite and a nonnegative 63-bit seed")
    files = [SUITES[suite], HERE / "requirements.txt", HERE / "Dockerfile",
             ROOT / "core/go.mod", ROOT / "core/go.sum", ROOT / "protocols/harness/v1/agent.proto"]
    if suite == "retrieval":
        files += [DATA / "plata.json", DATA / "evaluate.py"]
    if suite == "dialogue":
        files += [DATA / "plata.json", SETS / "synthetic.json", HERE / "simserver.go"]
        files += [HERE / f"{name}.py" for name in ("actor", "customer", "bank", "dialogue", "panel")]
    config = {"schema": 1, "suite": suite, "repetitions": 4, "limits": LIMITS,
              "purpose": "offline control", "model": "scripted",
              "metric": "BM25 Hit@1" if suite == "retrieval" else "all simulator assertions"}
    if suite == "dialogue":
        config.update(metric="scripted dialogue assertions", customer="seeded variants",
                      agent="scripted Responses", retrieval="bm25", max_turns=3, judges="disabled")
    if suite in MODEL_SUITES:
        import compare
        import models
        import plata

        text = plata.instruction() if prompt is None else prompt.strip()
        task_count = 12 if suite == "openrouter" else 6
        if not text or len(cases(suite)) != task_count:
            raise ValueError("Expected a nonempty prompt and registered development tasks")
        files += plata.INPUTS + [HERE / "compare.py", HERE / "replay.go"]
        config = dict(schema=2, suite=suite, repetitions=4, limits=LIMITS,
                      purpose="local development", metric="grounded Plata v2",
                      models=[models.metadata(size) for size in compare.SIZES],
                      retrieval="bm25", settings=models.SETTINGS, prompt=text,
                      prompt_sha256=digest(text.encode()), bootstrap_draws=compare.DRAWS)
        sizes = compare.SIZES
        if suite in GATEWAYS:
            import paid
            if prompt is not None:
                raise ValueError("Paid runs require the registered development prompt")
            files += [HERE / "paid.py", HERE / "ledger.py", HERE / "run.py"]
            if suite in ROUTER_SUITES:
                import openrouter
                files += [openrouter.CONFIG, openrouter.LOCK, HERE / "openrouter.py"]
                config.update(openrouter.settings(), task_count=task_count)
                if suite == "banking":
                    import banking
                    files += [HERE / "banking.py", banking.DOCS, banking.PROMPT]
                    text = banking.PROMPT.read_text().strip()
                    config.update(prompt=text, prompt_sha256=digest(text.encode()), turns=2)
            else:
                files.append(paid.CONFIG)
                config.update(paid.settings())
            config.update(purpose="paid development", metric="grounded Plata paid v3" if suite == "openrouter" else "grounded Plata paid v2",
                          settings={k: v for k, v in models.SETTINGS.items()
                                    if k not in ("sampling", "max_output_tokens")})
            if suite == "banking":
                config["metric"] = "Synthetic banking knowledge v1"
            sizes = paid.variants(config)
    snapshot = freeze(ROOT, files, config, seed)
    # Same randomization across matched candidates, even when the code SHA changes.
    ids = [case["id"] for case in cases(suite)]
    seed_group = "paid" if suite in GATEWAYS else suite
    schedule = [{"scenario": name, "repetition": n, "seed": trial_seed(f"{seed_group}/{seed}", name, n)}
                for n in range(1, 5) for name in ids]
    if suite in MODEL_SUITES:
        schedule = [{**trial, "size": size, "case": trial["scenario"],
                     "scenario": size + "/" + trial["scenario"]}
                    for size in sizes for trial in schedule]
    return dict(snapshot, seed=seed, config=config, schedule=schedule)


def write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, path)


def summarize(plan, rows, budget):
    scheduled = plan["schedule"]
    if len(rows) > len(scheduled) or any(
        any(row[k] != v for k, v in spec.items()) for spec, row in zip(scheduled, rows)
    ):
        raise ValueError("trial order or seed mismatch")
    summary = report(rows, [r["scenario"] for r in scheduled if r["repetition"] == 1])
    if plan["config"]["suite"] in GATEWAYS:
        import paid
        paid.verify_costs(plan["config"], rows, budget)
    summary["data_valid"] = summary["promotion_eligible"] and not budget["pending"]
    if plan["config"]["suite"] in MODEL_SUITES and summary["complete"]:
        import compare
        summary.update(compare.summarize(rows, plan["config"]))
    summary["promotion_eligible"] = False  # Development runs cannot qualify a candidate.
    summary["budget"] = budget
    summary["metric"] = plan["config"]["metric"]
    summary["fingerprint"] = plan["fingerprint"]
    stable = [{k: v for k, v in row.items() if k != "latency_ms"} for row in rows]
    for row in stable:
        if "size" in row:
            row["result"] = {k: v for k, v in row["result"].items() if k != "latency_ms"}
    summary["outcome_sha256"] = digest(encode(stable))
    return summary


def execute(plan, out, limit=None, *, approval=None):
    if plan["config"]["suite"] in GATEWAYS:
        if not approval or approval != plan["fingerprint"] or plan != build_plan(plan["config"]["suite"], plan["seed"]):
            raise ValueError("Approve the exact paid plan fingerprint with --approve")
        key = GATEWAYS[plan["config"]["suite"]]
        if not os.getenv(key, "").strip():
            raise ValueError(f"{key} required")
    if out.resolve().is_relative_to(ROOT):
        raise ValueError("choose an output directory outside the checkout")
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (out / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return _execute(plan, out, limit)


def _execute(plan, out, limit):
    suite, seed = plan["config"]["suite"], plan["seed"]
    if limit is not None and limit < 1:
        raise ValueError("limit must be positive")
    manifest, database = out / "manifest.json", out / "ledger.sqlite"
    sealed = (out / "SHA256SUMS").exists()
    if manifest.exists():
        if json.loads(manifest.read_bytes())["plan"] != plan or not database.exists():
            raise ValueError("run changed or checkpoint missing, use a fresh directory")
        if sealed:
            sealed_report = verify(out)
    elif any(f.name != ".lock" for f in out.iterdir()):
        raise ValueError("use a dedicated empty run directory")
    db = Ledger(database, plan["fingerprint"], plan["config"]["limits"])
    meter = None
    if suite in GATEWAYS:
        if suite in ROUTER_SUITES:
            from openrouter import Meter
        else:
            from paid import Meter
        meter = Meter(db, plan["config"])
    if not manifest.exists():
        write(manifest, encode({"created_utc": datetime.now(timezone.utc).isoformat(), "plan": plan}))
    if sealed and db.summary() != sealed_report["budget"]:
        raise ValueError("checkpoint disagrees with sealed budget")
    for token, pending in db.pending().items():
        if pending["amount"] != 0:
            raise BudgetPause("Outstanding charge requires reconciliation")
        db.reconcile(token, 0, "recovered interrupted offline trial")
    completed = db.results()
    schedule = plan["schedule"]
    ids = [f"{s['scenario']}/{s['repetition']}" for s in schedule]
    if set(completed) != set(ids[:len(completed)]):
        raise ValueError("noncontiguous ledger")
    if sealed:
        stored = b"".join(encode(completed[key]) for key in ids[:len(completed)])
        if stored != (out / "trials.jsonl").read_bytes():
            raise ValueError("checkpoint disagrees with sealed trials")
    todo = list(zip(ids, schedule))[len(completed):][:limit]
    by_id = {case["id"]: case for case in cases(suite)}
    if todo:
        if suite in MODEL_SUITES:
            import plata
            if suite == "banking":
                import banking
                banking.preflight()
            else:
                plata.preflight(SUITES[suite])
        if suite in ROUTER_SUITES:
            import openrouter
            openrouter.check_prices(plan["config"]["models"])
        (out / "SHA256SUMS").unlink(missing_ok=True)
        for size, group in groupby(todo, key=lambda pair: pair[1].get("size")):
            if suite in MODEL_SUITES:
                model = meter.models[size]["id"] if meter else size
                worker = banking.model_worker if suite == "banking" else plata.model_worker
                runner = worker(model, plan["config"]["prompt"], meter)
            elif suite == "bank":
                runner = nullcontext(exercise)
            else:
                start = simulate if suite == "dialogue" else offline
                runner = start(ROOT, list(by_id.values()))
            with runner as run:
                for key, spec in group:
                    case = by_id[spec.get("case", spec["scenario"])]
                    role = "simulator" if suite == "bank" else "agent"
                    if meter:
                        script = (case["query"], case["followup"]) if suite == "banking" else case["query"]
                        result = meter.run(key, size, script, lambda: run(case, spec["seed"]))
                        # Per-call charges are settled. Commit only the trial result here.
                        db.finish(db.reserve(key, role, 0), 0, {**result, **spec})
                    else:
                        token = db.reserve(key, role, 0)
                        result = run(case, spec["seed"])
                        db.finish(token, 0 if suite == "plata" else result["cost"], {**result, **spec})
    override = plan["config"].get("prompt") if suite == "plata" else None
    if build_plan(suite, seed, override) != plan:
        raise ValueError("inputs changed during execution, discard run")
    completed = db.results()
    rows = [completed[key] for key in ids[:len(completed)]]
    summary = summarize(plan, rows, db.summary())
    write(out / "trials.jsonl", b"".join(map(encode, rows)))
    write(out / "report.json", encode(summary))
    write(out / "SHA256SUMS", checksums(out))
    return summary


def checksums(out):
    return "".join(f"{digest((out / name).read_bytes())}  {name}\n" for name in ARTIFACTS).encode()


def verify(out):
    if checksums(out) != (out / "SHA256SUMS").read_bytes():
        raise ValueError("artifact checksum mismatch")
    plan = json.loads((out / "manifest.json").read_bytes())["plan"]
    rows = [json.loads(line) for line in (out / "trials.jsonl").read_bytes().splitlines()]
    saved = json.loads((out / "report.json").read_bytes())
    if summarize(plan, rows, saved["budget"]) != saved:
        raise ValueError("report does not match recorded trials")
    return saved


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=[*SUITES, "verify"])
    parser.add_argument("--out", type=Path)
    parser.add_argument("--seed", type=int, default=1729)
    parser.add_argument("--limit", type=int, help="pause after this many new trials")
    parser.add_argument("--plan", action="store_true", help="preflight without running")
    parser.add_argument("--prompt", type=Path, help="Plata only. Store resolved text in the manifest")
    parser.add_argument("--approve", help="Exact fingerprint of the paid development plan")
    args = parser.parse_args()
    if args.approve and args.suite not in GATEWAYS:
        parser.error("--approve requires paid, openrouter or banking")
    if args.prompt and args.suite != "plata":
        parser.error("--prompt requires plata")
    if args.suite == "verify":
        if not args.out or args.limit or args.plan:
            parser.error("verify requires --out only")
        result = verify(args.out)
    else:
        plan = build_plan(args.suite, args.seed, args.prompt.read_text() if args.prompt else None)
        if args.plan:
            print(json.dumps(plan, indent=2))
            return
        if not args.out:
            parser.error("provide --out or --plan")
        try:
            result = execute(plan, args.out, args.limit, approval=args.approve)
        except (BudgetPause, ValueError) as exc:
            parser.error(str(exc))
    print(json.dumps(result, indent=2))
    if not result["data_valid"] and not (args.limit and not result["complete"]):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
