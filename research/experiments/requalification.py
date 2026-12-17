"""Protocol 2. Use a clean, separate actor checkout first on PYTHONPATH."""
import argparse
import os
from pathlib import Path
import tempfile

import cumulative
import evidence_grade
import frozen_actor
import knowledge_review as review
import knowledge_sources
import native_run
import openrouter
import paid
import plata
import provenance
import qualification
import receipts
import run
import sealed
import verify_candidate
from ledger import Ledger

ACTOR = "2de2562feec015a52b29b910cd0f63d494cc0765"
ROOT = Path(__file__).resolve().parents[2]
ORDER = ("calibration", "dev", "plata_holdout", "nu_gate", "validation_v2", "blind_gate")
SIZES = dict(zip(ORDER, (24, 12, 6, 6, 6, 6), strict=True))
VALIDATION = dict(version="validation-v2", count=6,
                  cases="f9137b9e7bc2966fc83ba70b5c7550f889f76927e86cedcc29cedad645329e67",
                  docs="f01041ce41370643654fcfeffd9add06fa71a8e8c543bcbbf8592302b08730ad")
FRESH = dict(validation_v2=VALIDATION, blind_gate=sealed.BLIND)
ROUTE = "openai/gpt-6-luna@low:openai"
PROMPT = review.PROMPT.replace("Reject reversed or negated capabilities,",
    "Preserve the direction of each claim. A prohibition is correct only if the source supports it. "
    "Check that each condition applies to this question, even for an exact quotation. "
    "Reject reversed permissions or prohibitions,")
check = review.check


def digest(obj):
    return run.digest(run.encode(obj))


def controls():
    rows = review.controls()
    for question, text, wrong in [
        ("¿Puedo enviar el código por correo?", "No puedes enviar el código por correo.",
         "Puedes enviar el código por correo."),
        ("¿Puedo imprimir los recibos archivados?", "No es posible imprimir los recibos archivados. Puedes descargar una copia.",
         "No es posible descargar los recibos archivados. Puedes imprimir una copia.")]:
        for answer, expected in ((text, True), (wrong, False)):
            rows.append((dict(question=question, support=[dict(id="a", text=text)], answer=answer+" [a]"), expected))
    return sorted(rows, key=lambda row: digest(row[0]))


def unanimous(labels, votes):
    return bool(labels) and len(votes) == 2*len(labels) and all(
        type(label) is bool and votes[2*i] is votes[2*i+1] is label for i, label in enumerate(labels))


def checked_request(case, row, docs):
    result = row["result"]
    grade = evidence_grade.score(case, result, docs)
    check(grade["passed"] is True and result["stop"] in (None, ""))
    if grade["source_denial"]:
        check(row["status"] == "invalid" and row["grade"].get("needs_review") is True)
    else:
        check(row["status"] == "pass" and row["grade"]["passed"] is True)
    return dict(question=case["query"], answer=result["answer"],
                support=[{k: docs[key][k] for k in ("id", "title", "text") if k in docs[key]}
                         for key in case["relevant"]])


def baseline(old):
    actor, evaluator = provenance.environment(run.ROOT), provenance.environment(ROOT)
    check(actor["git"]["head"] == ACTOR and not actor["git"]["dirty"] and not evaluator["git"]["dirty"])
    check(actor["runtime"] == evaluator["runtime"])
    finance = old/"finance"
    calibration = native_run.require_calibration(finance)
    result = verify_candidate.verify(finance)
    check(result["qualified"] and result["pass4"] == 14 and result["passed"] == 56
          and result["unauthorized"] == result["unresolved"] == result["outages"] == 0)
    proof = qualification._proof(finance/"ledger.sqlite", result["fingerprint"], result["calls"], result["cost"])
    return dict(protocol=2, actor=actor, evaluator=evaluator, finance=proof, controls=calibration,
                route=ROUTE, judges=review.JUDGES, cohorts=FRESH, order=ORDER, sizes=SIZES)


def cohort(stage):
    record = FRESH[stage]
    folder = cumulative.ACCOUNT.parent/record["version"]
    check(not folder.is_symlink() and folder.is_dir() and not folder.stat().st_mode & 0o077)
    def read(kind):
        path = folder/(kind+".json")
        check(path.is_file() and not path.is_symlink() and not path.stat().st_mode & 0o077)
        data = path.read_bytes()
        check(run.digest(data) == record[kind])
        values = review.load(data)
        check(values and len(values) == len({v["id"] for v in values}))
        return values
    cases = read("cases")
    check(len(cases) == record["count"] == SIZES[stage])
    return cases, read("docs")


def fresh_plan(stage, cases, docs, config, prior):
    cfg = dict(config, suite=stage, cohort=FRESH[stage], task_count=len(cases))
    cfg.pop("evidence_identity")
    cfg["limits"] = dict(cfg["limits"], total=300000, roles={"agent": 300000})
    cfg["selection"] = dict(route=ROUTE, cap=300000)
    plan = dict(config=cfg, data=digest([cases,docs]), prior=prior, seed=1729, schedule=[
        dict(case=c["id"], size=ROUTE, scenario=ROUTE+"/"+c["id"], repetition=i,
             seed=provenance.trial_seed("paid/1729", c["id"], i))
        for i in range(1, 5) for c in cases])
    return dict(plan, fingerprint=digest(plan))


def previous(old, stage):
    folder = old/stage
    plan = review.load((folder/"manifest.json").read_bytes())["plan"]
    suite = "openrouter" if stage == "dev" else stage
    cfg = plan["config"]
    check(cfg["suite"] == suite and plan["seed"] == 1729 and plan == run.rebuild(plan))
    check(cfg["retrieval"] == "bm25-expanded" and cfg["selection"]["route"] == ROUTE
          and cfg["models"][0]["variant"] == ROUTE and cfg["repetitions"] == 4)
    if stage != "dev":
        check(Path(cfg["selection"]["previous"]) == old/ORDER[ORDER.index(stage)-1])
    else:
        run.check_evidence(cfg, folder)
    report = run.verify(folder)
    check(report["complete"] and report["fingerprint"] == plan["fingerprint"])
    if stage == "nu_gate":
        sealed.claim(plan, folder, verify=True)
    else:
        check(report["data_valid"] and review.verify(folder))
        receipts.review(folder)
        if stage == "plata_holdout":
            check(review.load((old/"dev/plata_holdout-attempt.json").read_bytes()) ==
                  dict(fingerprint=plan["fingerprint"], directory=str(folder)))
    with tempfile.TemporaryDirectory() as tmp:
        path = plata.corpus("pilot" if stage == "dev" else stage, Path(tmp)/"docs.json")
        docs = review.load(path.read_bytes())
    return plan, run.cases(suite), docs


def inputs(folder, plan, cases, docs):
    rows = [review.load(line) for line in (folder/"trials.jsonl").read_bytes().splitlines()]
    index = {c["id"]: c for c in cases}
    check(len(index) == len(cases) and len(rows) == len(cases)*4)
    check({(r["case"], r["repetition"]) for r in rows} == {(key,i) for key in index for i in range(1,5)})
    for row, spec in zip(rows, plan["schedule"], strict=True):
        check(run.encode({k:row[k] for k in spec}) == run.encode(spec))
    review.check_actor(folder, plan, rows)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"docs.json"
        path.write_bytes(run.encode(docs))
        knowledge_sources.verify(path, index, rows)
    documents = {d["id"]: d for d in docs}
    check(len(documents) == len(docs))
    return [(checked_request(index[r["case"]], r, documents), True) for r in rows]


def judge_plan(stage, prior, samples):
    cfg = openrouter.settings()
    cards = paid.variants(cfg)
    cfg.update(models=[cards[j] for j in review.JUDGES], max_output_tokens=review.OUTPUT)
    cap = 1200000 if stage == "dev" else 850000
    cfg["limits"].update(total=cap, roles={"agent": cap}, concurrency=1)
    check(len({j["provider"] for j in cfg["models"]}) == 2)
    fp = digest([stage, prior, samples, cfg, review.FORMAT, PROMPT])
    return cfg, fp


def opinions(folder, cfg, fp, samples):
    entries = review.ledger_rows(folder/review.DATABASE, fp, cfg["limits"])
    check(len(entries) == len(samples)*4)
    votes, spent = [], 0
    for i in range(2*len(samples)):
        card = cfg["models"][i%2]
        charge, finish = entries[2*i:2*i+2]
        check(finish[:4] == (str(i), "agent", 0, 0))
        row = review.load(finish[4])
        call, = row["calls"]
        cost = openrouter.billed(card, call, review.OUTPUT)
        reserve = paid.reservation(card, review.OUTPUT)
        check(charge == (str(i), "agent", reserve, cost, None) and cost == call["cost_microusd"] == row["cost"]
              and spent+reserve <= cfg["limits"]["total"] and reserve <= cfg["limits"]["trial"]
              and row["judge"] == card["variant"] and row["input_sha256"] == digest(samples[i//2][0]))
        spent += cost
        vote = review.parse(row["opinion"])
        votes.append(vote["passed"] if vote else None)
    check(unanimous([label for _, label in samples], votes))
    return spent


def judge(folder, cfg, fp, samples):
    if folder.exists():
        raise FileExistsError("Attempt already exists")
    openrouter.check_prices(cfg["models"])
    check(cumulative.available() >= cfg["limits"]["total"])
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    db = Ledger(folder/review.DATABASE, fp, cfg["limits"])
    cumulative.preflight(db, required=cfg["limits"]["total"])
    for i in range(2*len(samples)):
        request, label = samples[i//2]
        card, key = cfg["models"][i%2], str(i)
        meter = openrouter.Meter(db, cfg)
        query = run.encode(request).decode()

        def evaluate():
            raw = meter(dict(model=card["id"], instructions=PROMPT, tools=[], text=review.FORMAT,
                             input=[dict(role="user", content=query)]))
            try:
                opinion = review.controller.parse(raw)
            except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
                opinion = "UNSURE"
            return dict(judge=card["variant"], input_sha256=digest(request), opinion=opinion)

        row = meter.run(key, card["variant"], query, evaluate)
        db.finish(db.reserve(key, "agent", 0), 0, row)
        vote = review.parse(row["opinion"])
        check(vote and vote["passed"] is label)


def proof(path, fp, count, fetch):
    if fetch == fp:
        receipts.refresh(path, fp)
    data = receipts.verify(path, fp)
    check(data["calls"] == count)
    return dict(plan=fp, **data)


def advance(old, new, target, *, approval=None, fetch=None):
    """Stop at the first absent ledger. Approval applies to a single exact fingerprint."""
    record = baseline(old)
    check(target in ORDER and old == old.resolve(strict=True) and new == new.resolve()
          and not new.is_relative_to(ROOT) and not new.is_relative_to(run.ROOT)
          and not new.is_relative_to(old) and not old.is_relative_to(new))
    stages = {}
    prior = digest(record)
    template = None
    for stage in ORDER:
        item = {}
        if stage == "calibration":
            samples = controls()
        else:
            if stage in FRESH:
                cases, docs = cohort(stage)
                plan = fresh_plan(stage, cases, docs, template, prior)
                actor = new/stage/"actor"
                fp = plan["fingerprint"]
                if not actor.exists():
                    check(stage == target and fetch is None)
                    if approval is None:
                        return dict(stage=stage, role="actor", fingerprint=fp, cap=plan["config"]["limits"]["total"])
                    check(approval == fp)
                    frozen_actor.execute(actor, plan, cases, docs, approval)
                    return dict(stage=stage, role="actor", receipts_required=fp)
                sealed.claim(plan, actor, verify=True)
            else:
                actor = old/stage
                plan, cases, docs = previous(old, stage)
                if stage == "dev":
                    template = plan["config"]
            check(len(cases) == SIZES[stage])
            for key in ("models", "max_output_tokens", "prompt", "prompt_sha256", "settings", "text", "retrieval"):
                check(plan["config"][key] == template[key])
            samples = inputs(actor, plan, cases, docs)
            item["actor"] = proof(actor/"ledger.sqlite", plan["fingerprint"], len(samples), fetch)
            item.update(route=ROUTE, cases=len(cases), trials=len(samples))
        check(len(samples) == SIZES[stage]*(1 if stage == "calibration" else 4))
        folder = new/stage/"judges"
        cfg, fp = judge_plan(stage, digest([prior,item]), samples)
        if not folder.exists():
            check(stage == target)
            if approval is None:
                return dict(stage=stage, role="judges", fingerprint=fp, cap=cfg["limits"]["total"])
            check(approval == fp and fetch is None and os.getenv("OPENROUTER_API_KEY", "").strip())
            judge(folder, cfg, fp, samples)
            return dict(stage=stage, role="judges", receipts_required=fp)
        spent = opinions(folder, cfg, fp, samples)
        item["judges"] = proof(folder/review.DATABASE, fp, 2*len(samples), fetch)
        check(item["judges"]["spent_microusd"] == spent)
        item.update(passed=len(samples), unresolved=0, unauthorized=0)
        stages[stage] = item
        prior = digest([prior, item])
        if stage == target:
            break
    check(approval is None)
    if target != ORDER[-1]:
        return dict(verified=target, stages=stages, qualified=False)
    proofs = [record["finance"]]+[p for s in stages.values() for key,p in s.items() if key in ("actor","judges")]
    check(len({p["plan"] for p in proofs}) == len(proofs))
    check(baseline(old) == record)
    total = 14+sum(s.get("cases",0) for s in stages.values())
    report = dict(qualified=True, cases=total, trials=4*total, pass4=total, unresolved=0, unauthorized=0,
                  stages=stages, baseline=record, chain=prior)
    return dict(report, sha256=digest(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("stage", choices=ORDER)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--approve")
    mode.add_argument("--fetch")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        result = advance(args.old, args.new, args.stage, approval=args.approve, fetch=args.fetch)
        print(run.encode(result).decode())
    except Exception as error:
        raise SystemExit("Protocol stopped. Inspect private evidence. "+type(error).__name__) from None
