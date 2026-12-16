"""Replay all internal gates offline. A successful report grants no execution authority."""
import argparse
import hashlib
import json
from pathlib import Path
import re

import cumulative
import knowledge_review as review
import native_run
import provenance
import receipts
import run
import sealed
import verify_candidate

STAGES = ("openrouter", "plata_holdout", "nu_gate", "blind_gate")


def _require(ok):
    if not ok:
        raise ValueError("Incomplete or inconsistent internal qualification evidence")


def _match(data, **expected):
    _require(run.encode({k: data[k] for k in expected}) == run.encode(expected))


def _digest(path):
    _require(path.is_file() and not path.is_symlink())
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _proof(path, fingerprint, calls, spent):
    _require(re.fullmatch("[a-f0-9]{64}", fingerprint) and type(calls) is type(spent) is int
             and 0 < calls <= spent <= cumulative.CAP)
    digest = _digest(path)
    proof = receipts.verify(path, fingerprint)
    _match(proof, calls=calls, spent_microusd=spent)
    _require(re.fullmatch("[a-f0-9]{64}", proof["sha256"]) and _digest(path) == digest)
    return dict(plan=fingerprint, ledger_sha256=digest, receipts_sha256=proof["sha256"],
                calls=calls, spent_microusd=spent)


def _chain(folder):
    chain = {}
    for name in reversed(STAGES):
        _require(folder.is_dir() and not folder.is_relative_to(run.ROOT) and folder not in chain)
        plan = review.load((folder / "manifest.json").read_bytes())["plan"]
        cfg = plan["config"]
        _match(cfg, suite=name)
        chain[folder] = plan
        if name != "openrouter":
            previous = Path(cfg["selection"]["previous"])
            _require(previous.is_absolute() and previous == previous.resolve(strict=True))
            folder = previous
    return list(reversed(chain.items()))


def _judgments(folder, trials, *, calibration=False):
    # The review verifier replays the actor, source selection, claims and both opinions.
    check = review.verify_calibration if calibration else review.verify
    path = folder / review.RESULT
    digest = _digest(path)
    _require(check(folder) is True)
    data = review.load(path.read_bytes())
    _match(data, calibration=calibration, judges=list(review.JUDGES), qualified=True,
           trials=trials, passed=trials, completed_calls=2 * trials, failed=0, unresolved=0)
    proof = _proof(folder / review.DATABASE, data["fingerprint"], 2 * trials, data["spent_microusd"])
    _require(digest == _digest(path))
    return dict(proof, review_sha256=digest, concurrency=data["concurrency"])


def _stage(ledgers, **counts):
    return dict(**counts, ledgers=ledgers, unresolved=0, unauthorized=0,
                calls=sum(p["calls"] for p in ledgers),
                spent_microusd=sum(p["spent_microusd"] for p in ledgers))


def verify(blind_folder):
    chain = _chain(Path(blind_folder).resolve(strict=True))
    dev = chain[0][0]
    root = dev.parent
    finance = root / "finance"
    environment = provenance.environment(run.ROOT)
    _match(environment["git"], dirty=False)
    stages = {}

    controls = native_run.require_calibration(finance)
    _match(controls, qualified=True, completed=16, correct=16, calls=32)
    control = _proof(root / "finance-calibration" / "ledger.sqlite", controls["fingerprint"],
                     32, controls["spent_microusd"])
    stages["finance-calibration"] = _stage([control], controls=16)

    result = verify_candidate.verify(finance)
    _match(result, qualified=True, planned=56, completed=56, passed=56, pass4=14,
           failed=0, incomplete=0, unresolved=0, unauthorized=0, outages=0)
    plan = review.load((finance / "plan.json").read_bytes())
    _match(plan, fingerprint=result["fingerprint"], **environment)
    _require([j["variant"] for j in plan["config"]["judges"]] == list(review.JUDGES))
    actor, = plan["config"]["models"]
    proof = _proof(finance / "ledger.sqlite", result["fingerprint"], result["calls"], result["cost"])
    stages["finance"] = _stage([proof], cases=14, trials=56, pass4=14, route=actor["variant"],
                               judge_calls=result["judge_calls"])

    calibration = _judgments(root / "calibration", 20, calibration=True)
    stages["calibration"] = _stage([calibration], controls=20)
    identity = dict(finance=result["fingerprint"], controls=controls, directory=str(dev),
                    ledger=proof["ledger_sha256"], calibration=calibration["review_sha256"])
    baseline = chain[0][1]
    cfg = baseline["config"]
    _match(cfg, evidence_identity=identity, retrieval="bm25-expanded")
    route = cfg["selection"]["route"]
    _require(len(cfg["models"]) == 1 and cfg["models"][0]["variant"] == route)
    fixed = {k: cfg[k] for k in ("models", "settings", "retrieval", "text", "prompt",
                                  "prompt_sha256", "max_output_tokens")}
    previous = None
    for folder, plan in chain:
        current = plan["config"]
        name = current["suite"]
        size = sealed.registration(name)["count"] if name == "blind_gate" else (
            12 if name == "openrouter" else 6)
        n = 4 * size
        _match(plan, seed=baseline["seed"], **environment)
        _match(current, task_count=size, repetitions=4, **fixed)
        _match(current["selection"], route=route)
        _match(current["limits"], concurrency=1, trial=cfg["limits"]["trial"])
        _require(len(plan["schedule"]) == n)
        if previous:
            _match(current, prerequisite=previous)
        if name == "plata_holdout":
            marker = dict(fingerprint=plan["fingerprint"], directory=str(folder))
            _require((dev / "plata_holdout-attempt.json").read_bytes() == run.encode(marker))
        report = run.verify(folder)
        _match(report, complete=True, data_valid=True, fingerprint=plan["fingerprint"],
               counts={"pass": n, "fail": 0, "invalid": 0, "outage": 0})
        _match(report["operational"], scenarios=size, trials=n)
        _require(type(report["operational"]["pass4"]) in (int, float) and report["operational"]["pass4"] == 1)
        judges = _judgments(folder, n)
        _require(judges["concurrency"] == calibration["concurrency"])
        proof = _proof(folder / "ledger.sqlite", plan["fingerprint"], n, report["cost_microusd"])
        stages[name] = _stage([proof, judges], cases=size, trials=n, pass4=size, route=route,
                              judge_calls=2*n, outcome_sha256=report["outcome_sha256"])
        previous = dict(plan=plan["fingerprint"], outcome=report["outcome_sha256"],
                        review=judges["review_sha256"])
    proofs = [p for stage in stages.values() for p in stage["ledgers"]]
    for key in ("plan", "receipts_sha256", "ledger_sha256"):
        _require(len({p[key] for p in proofs}) == len(proofs))
    totals = {k: sum(s.get(k, 0) for s in stages.values())
              for k in ("cases", "trials", "pass4", "calls", "spent_microusd", "unauthorized", "unresolved")}
    _require(totals["spent_microusd"] <= cumulative.CAP and environment == provenance.environment(run.ROOT))
    report = dict(qualified=True, stages=stages, environment_sha256=run.digest(run.encode(environment)), **totals)
    return dict(report, sha256=run.digest(run.encode(report)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("blind_folder", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.blind_folder), sort_keys=True))
    except Exception:
        raise SystemExit("Internal qualification failed. Inspect the private evidence offline.") from None
