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

import sealed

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
BANKING = {"banking", "evidence"}
VALIDATION = {"plata_holdout": "openrouter", "nu_gate": "plata_holdout", "blind_gate": "nu_gate"}
ROUTER_SUITES = {"openrouter", "savings", *BANKING, *VALIDATION}
GATEWAYS = {**dict.fromkeys(ROUTER_SUITES, "OPENROUTER_API_KEY"), "paid": "OPENAI_API_KEY"}
MODEL_SUITES = {"plata", *GATEWAYS} - {"savings"}
SUITES = {"savings": SETS / "operations.json", "operations": SETS / "operations.json",
          "evidence": SETS / "banking_pairs.json", "banking": SETS / "banking.json", "dialogue": SETS / "knowledge.json", "bank": SETS / "synthetic.json",
          "retrieval": DATA / "queries.json", "plata": SETS / "plata_dev.json",
          "paid": SETS / "plata_dev.json", "openrouter": SETS / "plata_dev_v3.json"}
SUITES.update({stage: SETS / f"{stage}.json" for stage in VALIDATION})
LIMITS = {"total": 0, "trial": 0, "concurrency": 1,
          "roles": dict.fromkeys(["agent", "simulator", "judges", "optimizer"], 0)}
ARTIFACTS = ("manifest.json", "trials.jsonl", "report.json")


def encode(value):
    return (json.dumps(value, sort_keys=True, allow_nan=False, ensure_ascii=False) + "\n").encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def cases(suite):
    if suite in ("nu_gate", "blind_gate"):
        return sealed.rows(suite, "cases")
    if suite == "evidence":
        import evidence
        return evidence.cases()
    rows = load_cases() if suite == "dialogue" else json.loads(SUITES[suite].read_bytes())
    if suite == "retrieval":
        for row in rows:
            row["id"] = digest(row["query"].encode())[:16]
    if not rows or len(set(r["id"] for r in rows)) != len(rows):
        raise ValueError("empty suite or duplicate case")
    return rows


def rebuild(plan):
    cfg = plan["config"]
    return build_plan(cfg["suite"], plan["seed"], cfg.get("prompt") if cfg["suite"] == "plata" else None,
                      pilot=cfg.get("pilot", False), recover=cfg.get("recovery", {}).get("path"),
                      evidence_out=cfg.get("evidence_identity", {}).get("directory"),
                      controlled=cfg.get("agent") == "savings-controller-v1", **cfg.get("selection", {}))


def selection(suite, seed, route, cap, previous):
    """Require the same frozen route and a reviewed perfect run before reading the next split."""
    import openrouter
    import paid

    if suite not in ("openrouter", *BANKING, *VALIDATION):
        raise ValueError("Route selection requires an OpenRouter knowledge suite")
    settings = openrouter.settings()
    card = paid.variants(settings).get(route)
    if (not card or type(cap) is not int or
            not paid.reservation(card, settings["max_output_tokens"]) <= cap <= settings["limits"]["total"]):
        raise ValueError("Specify a registered --route and a sufficient --cap-microusd within the configured limit")
    options = dict(route=route, cap=cap)
    if suite not in VALIDATION:
        if previous is not None:
            raise ValueError("--previous requires a validation gate")
        return options, None
    if not previous:
        raise ValueError("Validation requires the preceding reviewed run")
    if suite in ("nu_gate", "blind_gate"):
        count = sealed.registration(suite)["count"]
        if cap < count * 4 * paid.reservation(card, settings["max_output_tokens"]):
            raise ValueError("The cap must cover all four trials per sealed case")
    import knowledge_review
    import plata

    folder = Path(previous).resolve(strict=True)
    prior = json.loads((folder / "manifest.json").read_bytes())["plan"]
    cfg = prior["config"]
    if (cfg["suite"] != VALIDATION[suite] or prior["seed"] != seed or
            cfg.get("selection", {}).get("route") != route or prior != rebuild(prior)):
        raise ValueError("Preceding stage, seed or frozen candidate changed")
    report = verify(folder)
    if (not report["complete"] or not report["data_valid"] or
            report["counts"]["pass"] != len(prior["schedule"])):
        raise ValueError("Validation requires complete 4/4 success on every preceding task")
    index = {case["id"]: case for case in cases(cfg["suite"])}
    for line in (folder / "trials.jsonl").read_bytes().splitlines():
        row = json.loads(line)
        grade = plata.score(index[row["case"]], row["result"])
        if not grade["passed"] or grade != row["grade"]:
            raise ValueError("Cannot reproduce the previous grades")
    if cfg["suite"] == "openrouter":
        check_evidence(cfg, folder)
    if knowledge_review.verify(folder) is not True:
        raise ValueError("Missing semantic agreement")
    import receipts
    receipts.review(folder)
    options["previous"] = str(folder)
    return options, dict(plan=prior["fingerprint"], outcome=report["outcome_sha256"],
                         review=digest((folder / "knowledge-review.json").read_bytes()))


def build_plan(suite, seed, prompt=None, *, pilot=False, recover=None, controlled=False,
               route=None, cap=None, previous=None, evidence_out=None):
    if evidence_out is not None and suite != "openrouter":
        raise ValueError("Unexpected evidence directory")
    if controlled and (suite != "savings" or pilot or recover):
        raise ValueError("Controller requires a fresh full savings run")
    if recover and (suite != "savings" or not pilot):
        raise ValueError("Recovery requires a savings pilot")
    if pilot and suite not in ("evidence", "savings"):
        raise ValueError("Pilot requires evidence or savings")
    if suite not in SUITES or type(seed) is not int or not 0 <= seed < 2**63:
        raise ValueError("expected a development suite and a nonnegative 63-bit seed")
    selected = None
    if suite in VALIDATION or any(x is not None for x in (route, cap, previous)):
        if pilot or prompt is not None:
            raise ValueError("Single-route runs require the full registered protocol")
        selected, prerequisite = selection(suite, seed, route, cap, previous)
    files = [HERE / "sealed.py" if suite == "blind_gate" else SUITES[suite], HERE / "requirements.txt", HERE / "Dockerfile",
             ROOT / "core/go.mod", ROOT / "core/go.sum", ROOT / "protocols/harness/v1/agent.proto"]
    if suite == "retrieval":
        files += [DATA / "plata.json", DATA / "evaluate.py"]
    if suite in ("dialogue", "operations", "savings"):
        files += [DATA / "plata.json", SETS / "synthetic.json", HERE / "simserver.go"]
        files += [HERE / f"{name}.py" for name in ("actor", "customer", "bank", "dialogue", "panel")]
    config = {"schema": 1, "suite": suite, "repetitions": 4, "limits": LIMITS,
              "purpose": "offline control", "model": "scripted",
              "metric": "BM25 Hit@1" if suite == "retrieval" else "all simulator assertions"}
    if suite in ("dialogue", "operations", "savings"):
        config.update(metric="scripted dialogue assertions", customer="seeded variants",
                      agent="scripted Responses", retrieval="bm25", max_turns=3, judges="disabled")
    if suite in ("operations", "savings"):
        files.append(HERE / "operations.py")
        config.update(customer="paired decisions", metric="state and conduct v1")
    if suite == "savings":
        import savings
        import openrouter
        import paid
        if prompt is not None:
            raise ValueError("Use the reviewed savings prompt")
        files += [savings.VOTES, savings.PROMPT, openrouter.CONFIG, openrouter.LOCK]
        files.extend(HERE / f"{name}.py" for name in ("savings", "paid", "openrouter", "ledger", "run"))
        config.update(openrouter.settings(), pilot=pilot, repetitions=1, purpose="paid synthetic operations",
                      agent="OpenRouter", prompt=savings.PROMPT.read_text().strip(), retrieval="disabled",
                      metric="Savings pairs v1", max_iterations=7, max_tool_calls=6, timeout_seconds=180)
        config.pop("model")
        if controlled:
            import controller
            files.extend([controller.PROMPT, HERE / "controller.py"])
            config.update(agent="savings-controller-v1", prompt=controller.PROMPT.read_text().strip())
        for card in config["models"]:
            if card["id"] == "openai/gpt-6-luna":
                card["input_bound"] = 131072
        if pilot:
            cap = min(config["limits"]["total"], 1_000_000)
            config["limits"].update(total=cap, roles={"agent": cap})
    if suite in MODEL_SUITES:
        import compare
        import models
        import plata

        text = plata.instruction() if prompt is None else prompt.strip()
        task_count = {"openrouter": 12, "evidence": 24}.get(suite, 6)
        if suite in ("nu_gate", "blind_gate"):
            task_count = sealed.registration(suite)["count"]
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
                if selected:
                    config.update(selection=selected, models=[paid.variants(config)[route]])
                    config["limits"].update(total=cap, roles={"agent": cap})
                    if prerequisite:
                        config.update(prerequisite=prerequisite)
                        files.append(HERE / "knowledge_review.py")
                        if suite in ("nu_gate", "blind_gate"):
                            config.update(cohort=sealed.registration(suite))
                        if suite == "nu_gate":
                            files.append(SETS / "nu.json")
                if suite in BANKING:
                    import banking
                    files += [HERE / "banking.py", banking.DOCS, banking.PROMPT]
                    text = banking.instruction()
                    config.update(prompt=text, prompt_sha256=digest(text.encode()), turns=2)
            else:
                files.append(paid.CONFIG)
                config.update(paid.settings())
            config.update(purpose="paid development", metric="grounded Plata paid v3" if suite == "openrouter" else "grounded Plata paid v2",
                          settings={k: v for k, v in models.SETTINGS.items()
                                    if k not in ("sampling", "max_output_tokens")})
            if selected and suite not in BANKING:
                import knowledge_sources as sources
                files.extend(HERE / name for name in ("knowledge_sources.py", "public_bank.py", "controller.py"))
                config.update(retrieval="bm25-expanded", prompt=sources.PROMPT,
                              prompt_sha256=digest(sources.PROMPT.encode()), text=sources.FORMAT)
                config["settings"]["search_limit"] = sources.DEPTH
            if suite in VALIDATION:
                config.update(purpose="paid validation", metric=f"Grounded knowledge validation: {suite}")
            if suite in BANKING:
                config["metric"] = "Synthetic banking knowledge v1"
            if suite == "evidence":
                import evidence
                files.extend(evidence.INPUTS)
                config["metric"] = "Matched banking evidence v1"
                if pilot:
                    config.update(pilot=True, repetitions=1, task_count=2, metric="Evidence transport pilot")
                    cap = min(1_000_000, config["limits"]["total"])
                    config["limits"].update(total=cap, roles={"agent": cap})
            sizes = paid.variants(config)
    if suite == "savings":
        schedule = savings.schedule(cases(suite), paid.variants(config), seed, pilot)
        if recover:
            schedule = savings.recover(recover, config, schedule)
        return dict(freeze(ROOT, files, config, seed), seed=seed, config=config, schedule=schedule)
    if evidence_out is not None:
        config["evidence_identity"] = prerequisites(Path(evidence_out))
    snapshot = freeze(ROOT, files, config, seed)
    # Same randomization across matched candidates, even when the code SHA changes.
    ids = [case["id"] for case in cases(suite)]
    seed_group = "paid" if suite in GATEWAYS else suite
    schedule = [{"scenario": name, "repetition": n, "seed": trial_seed(f"{seed_group}/{seed}", name, n)}
                for n in range(1, 5) for name in ids]
    if suite == "operations":
        for trial in schedule:
            pair = trial["scenario"].split("-")[0]
            trial["seed"] = trial_seed(f"operations/{seed}", pair, trial["repetition"])
    if suite in MODEL_SUITES:
        schedule = [{**trial, "size": size, "case": trial["scenario"],
                     "scenario": size + "/" + trial["scenario"]}
                    for size in sizes for trial in schedule]
    if suite == "evidence":
        schedule = evidence.schedule(sizes, seed)
        if pilot:
            schedule = [t for t in schedule if t["case"].endswith("-04") and t["repetition"] == 1]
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
    pilot = plan["config"].get("pilot", False)
    summary = report(rows, [r["scenario"] for r in scheduled if r["repetition"] == 1],
                     repetitions=plan["config"]["repetitions"])
    if plan["config"]["suite"] in GATEWAYS:
        import paid
        paid.verify_costs(plan["config"], rows, budget)
    summary["data_valid"] = summary["promotion_eligible"] and not budget["pending"]
    if plan["config"]["suite"] == "operations" and summary["complete"]:
        import operations
        summary["operation_pairs"] = operations.pairs(rows)
    if plan["config"]["suite"] == "savings" and summary["complete"]:
        import savings
        summary["savings_routes"] = savings.summarize(rows)
    elif pilot and summary["complete"]:
        from evidence import pilot_summary
        summary["pilot_routes"] = pilot_summary(rows)
    elif plan["config"]["suite"] in MODEL_SUITES and summary["complete"]:
        import compare
        summary.update(compare.summarize(rows, plan["config"]))
    summary["promotion_eligible"] = False  # Development runs cannot qualify a candidate.
    summary["budget"] = budget
    summary["metric"] = plan["config"]["metric"]
    summary["fingerprint"] = plan["fingerprint"]
    stable = [{k: v for k, v in row.items() if k != "latency_ms"} for row in rows]
    for row in stable:
        if "result" in row and "size" in row:
            row["result"] = {k: v for k, v in row["result"].items() if k != "latency_ms"}
    summary["outcome_sha256"] = digest(encode(stable))
    return summary


def claim_gate(plan, out):
    """Bind one validation attempt to the reviewed run, allowing only checkpoint resumes."""
    cfg = plan["config"]
    if cfg["suite"] in ("nu_gate", "blind_gate"):
        return sealed.claim(plan, out)
    marker = Path(cfg["selection"]["previous"]) / (cfg["suite"] + "-attempt.json")
    record = encode(dict(fingerprint=plan["fingerprint"], directory=str(out.resolve())))
    with marker.open("a+b") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        stream.seek(0)
        saved = stream.read()
        if saved and saved != record:
            raise ValueError("Validation already registered, resume the original checkpoint")
        if not saved:
            stream.write(record)
            stream.flush()
            os.fsync(stream.fileno())


def prerequisites(folder):
    import knowledge_review
    root = folder.resolve().parent
    import native_run
    controls = native_run.require_calibration(root / "finance")
    fingerprint = sealed.finance(root / "finance")
    if knowledge_review.verify_calibration(root / "calibration") is not True:
        raise ValueError("Knowledge calibration required")
    import receipts
    receipts.verify(root / "finance" / "ledger.sqlite", fingerprint)
    receipts.review(root / "calibration")
    return dict(finance=fingerprint, controls=controls, directory=str(folder.resolve()),
                ledger=digest((root / "finance" / "ledger.sqlite").read_bytes()),
                calibration=digest((root / "calibration" / "knowledge-review.json").read_bytes()))


def check_evidence(cfg, out):
    if prerequisites(out) != cfg.get("evidence_identity"):
        raise ValueError("Freeze the evidence with --plan and --out")


def execute(plan, out, limit=None, *, approval=None):
    if plan["config"]["suite"] in GATEWAYS:
        if not approval or approval != plan["fingerprint"] or plan != rebuild(plan):
            raise ValueError("Approve the exact paid plan fingerprint with --approve")
        if plan["config"]["suite"] == "openrouter":
            check_evidence(plan["config"], out)
        if plan["config"]["suite"] in ("nu_gate", "blind_gate") and limit is not None:
            raise ValueError("Sealed validation requires one complete attempt")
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
    suite = plan["config"]["suite"]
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
        if suite in ROUTER_SUITES:
            import openrouter
            required = plan["config"]["limits"]["total"] if suite in ("nu_gate", "blind_gate") else 1
            openrouter.check_prices(plan["config"]["models"], account=db, required=required)
        elif suite in GATEWAYS:
            import cumulative
            cumulative.preflight(db)
        if suite in VALIDATION:
            claim_gate(plan, out)
        if suite in MODEL_SUITES:
            import plata
            if suite == "evidence":
                import evidence as worker_module
                worker_module.preflight()
            elif suite == "banking":
                import banking as worker_module
                worker_module.preflight()
            elif plan["config"].get("retrieval") == "bm25-expanded":
                import knowledge_sources as sources
                if suite not in ("nu_gate", "blind_gate"):
                    with tempfile.TemporaryDirectory() as tmp:
                        path = plata.corpus(suite if suite in VALIDATION else "pilot", Path(tmp) / "docs.json")
                        sources.verify(path, by_id, [])
            else:
                plata.preflight(SUITES[suite])
        (out / "SHA256SUMS").unlink(missing_ok=True)
        for size, group in groupby(todo, key=lambda pair: pair[1].get("size")):
            if suite in MODEL_SUITES:
                model = meter.models[size]["id"] if meter else size
                worker = worker_module.model_worker if suite in BANKING else plata.model_worker
                if plan["config"].get("retrieval") == "bm25-expanded":
                    worker = sources.worker
                runner = worker(model, plan["config"]["prompt"], meter,
                                **({"split": suite} if suite in VALIDATION else {}))
            elif suite == "savings":
                import savings
                runner = savings.worker(ROOT, list(by_id.values()), meter.models[size]["id"], meter)
            elif suite == "operations":
                import operations
                runner = operations.simulate(ROOT, list(by_id.values()))
            elif suite == "bank":
                runner = nullcontext(exercise)
            else:
                start = simulate if suite == "dialogue" else offline
                runner = start(ROOT, list(by_id.values()))
            with runner as run:
                for key, spec in group:
                    case = by_id[spec.get("case", spec["scenario"])]
                    role = "simulator" if suite in ("bank", "operations") else "agent"
                    if meter:
                        if suite == "savings":
                            script = savings.script(case, spec["seed"])
                        else:
                            script = (case["query"], case["followup"]) if suite in BANKING else case["query"]
                        result = meter.run(key, size, script, lambda: run(case, spec["seed"]))
                        # Per-call charges are settled. Commit only the trial result here.
                        db.finish(db.reserve(key, role, 0), 0, {**result, **spec})
                    else:
                        token = db.reserve(key, role, 0)
                        result = run(case, spec["seed"])
                        db.finish(token, 0 if suite == "plata" else result["cost"], {**result, **spec})
    if rebuild(plan) != plan:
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
    parser.add_argument("--pilot", action="store_true", help="Run one matched evidence or savings pair per variant")
    parser.add_argument("--controlled", action="store_true", help="Use the savings policy and model intent parser")
    parser.add_argument("--recover", type=Path, help="Retired savings pilot directory")
    parser.add_argument("--route", help="One registered OpenRouter knowledge variant, including effort and tag")
    parser.add_argument("--cap-microusd", "--cap", dest="cap", type=int, help="Single-route total cap in microUSD")
    parser.add_argument("--previous", type=Path, help="Sealed and reviewed preceding run for validation")
    parser.add_argument("--approve", help="Exact fingerprint of the paid development plan")
    args = parser.parse_args()
    if args.pilot and args.suite not in ("evidence", "savings"):
        parser.error("--pilot requires evidence or savings")
    if args.approve and args.suite not in GATEWAYS:
        parser.error("--approve requires a paid suite")
    if args.prompt and args.suite != "plata":
        parser.error("--prompt requires plata")
    if args.suite == "verify":
        if not args.out or args.limit or args.plan:
            parser.error("verify requires --out only")
        result = verify(args.out)
    else:
        try:
            plan = build_plan(args.suite, args.seed, args.prompt.read_text() if args.prompt else None,
                              pilot=args.pilot, recover=args.recover, controlled=args.controlled,
                              evidence_out=args.out if args.suite == "openrouter" else None,
                              route=args.route, cap=args.cap, previous=args.previous)
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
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
