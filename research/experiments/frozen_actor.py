"""Run one fresh cohort after the caller verifies the frozen plan and both input files."""
import json
import os
from pathlib import Path
import re
import tempfile

import cumulative
import provenance
import knowledge_sources as sources
from ledger import Ledger
import local
import openrouter
import paid
import plata
import run
import sealed


def _check(condition):
    if not condition:
        raise ValueError("Invalid frozen actor plan or trial")


def _evaluate(ask, query, selector, meter, case):
    selector.selection = ""
    result = ask(query)
    _check(len(meter.calls) == 1)
    for key in ("input_tokens", "output_tokens"):
        result[key] = meter.calls[0][key]
    result["selection"] = selector.selection
    grade = plata.score(case, result)
    status = "pass" if grade["passed"] else "fail"
    if grade.get("needs_review"):
        status = "invalid"
    if result["stop"] and result["stop"] not in plata.EARNED_FAILURES:
        status = "outage"
    return dict(result=result, grade=grade, status=status, latency_ms=result["latency_ms"], cost=None)


def execute(folder, plan, cases, docs, approval):
    """Preserve the initial grades. Do not resume a previous attempt."""
    cfg, schedule = plan["config"], plan["schedule"]
    cohort, limits = cfg["cohort"], cfg["limits"]
    _check(approval == plan["fingerprint"] and isinstance(approval, str) and re.fullmatch("[0-9a-f]{64}", approval)
           and not folder.resolve().is_relative_to(plata.ROOT) and os.getenv("OPENROUTER_API_KEY", "").strip())
    _check(cfg["suite"] in ("validation_v2", "blind_gate") and cfg["prompt"] == sources.PROMPT
           and len(cfg["models"]) == 1 and limits["concurrency"] == 1
           and all(re.fullmatch("[0-9a-f]{64}", cohort[k]) for k in ("cases", "docs")))
    payload = {k:v for k,v in plan.items() if k != "fingerprint"}
    _check(run.digest(run.encode(payload)) == approval
           and plan["data"] == run.digest(run.encode([cases, docs])) and plan["seed"] == 1729)
    card = cfg["models"][0]
    variant = card["variant"]
    reserve = paid.reservation(card, cfg["max_output_tokens"])
    by_id = {case["id"]: case for case in cases}
    _check(0 < len(cases) == len(by_id) == cohort["count"] and 0 < len(docs) == len({d["id"] for d in docs})
           and len(schedule) == len(cases) * 4 and reserve <= limits["trial"]
           and len(schedule) * reserve <= min(limits["total"], limits["roles"]["agent"]))
    _check(all(set(s) == {"case", "repetition", "scenario", "size", "seed"}
               and s["size"] == variant and s["scenario"] == variant + "/" + s["case"]
               and type(s["repetition"]) is int and type(s["seed"]) is int
               and s["seed"] == provenance.trial_seed("paid/1729", s["case"], s["repetition"]) for s in schedule)
           and {(s["case"], s["repetition"]) for s in schedule} == {(k, r) for k in by_id for r in range(1, 5)})

    _check(not folder.exists())
    openrouter.check_prices(cfg["models"])
    _check(cumulative.available() >= limits["total"])
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    db = Ledger(folder / "ledger.sqlite", approval, limits)
    cumulative.preflight(db, required=limits["total"])
    meter = openrouter.Meter(db, cfg)
    selector = sources.Selector(meter, docs)
    with tempfile.TemporaryDirectory() as tmp:
        corpus = Path(tmp) / "docs.json"
        corpus.write_text(json.dumps(docs, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        with local.agent(plata.ROOT, None, card["id"], corpus, cfg["prompt"],
                         meter=selector, search_limit=sources.DEPTH) as ask:
            sealed.claim(plan, folder)
            with (folder / "trials.jsonl").open("xb") as stream:
                for spec in schedule:
                    key = f'{spec["scenario"]}/{spec["repetition"]}'
                    case = by_id[spec["case"]]
                    query = case["query"]
                    row = meter.run(key, variant, query, lambda: _evaluate(ask, query, selector, meter, case))
                    row.update(spec)
                    db.finish(db.reserve(key, "agent", 0), 0, row)
                    stream.write(run.encode(row))
                    stream.flush()
                    os.fsync(stream.fileno())
