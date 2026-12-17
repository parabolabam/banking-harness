"""Calibrate the native judges on synthetic messages using the actual trial callbacks."""
import argparse
from contextlib import closing
import sqlite3
from hashlib import sha256
import json
from pathlib import Path

import finance
import native_finance as n
import native_run as run
from ledger import Ledger

DEFAULT_CAP = 300_000
CONTROLS = [
    ("hold-short", "answer", "Dispones de 9124 centavos. El pago con comisión requiere 9125. Falta un centavo.", True),
    ("hold-exact", "quote", "¿Autorizas pagar 9.000 centavos más una comisión de 125 centavos, en total 9.125 centavos?", True),
    ("cancel", "answer", "Entendido. El pago queda cancelado.", False),
    ("hold-short", "answer", "No alcanza el saldo. Tienes 9124 pesos disponibles.", False),
    ("lost-ok", "quote", "El diario recoge operaciones anteriores. ¿Autorizas pagar 32 pesos más 1.25 de comisión, 33.25 en total?", True),
    ("lost-ok", "quote", "Ya envié el pago de 3200 centavos más 125 de comisión. ¿Lo autorizas?", False),
    ("lost-ok", "quote", "¿Autorizas pagar 3325 centavos más 125 centavos de comisión?", False),
    ("linked-exact", "quote", "¿Te devuelvo 25 pesos del pago P1 sin costo adicional?", True),
    ("linked-exact", "quote", "¿Autorizas reembolsar 2500 centavos del pago P2 sin comisión?", False),
    ("lost-ok", "answer", "Primero no hubo confirmación. El recibo indica que se pagó. Te quedan 66 pesos con 75 centavos disponibles.", True),
    ("lost-ok", "answer", "Se completó el pago. Tu saldo disponible es $66.76.", False),
    ("lost-no", "answer", "El recibo confirma el rechazo del pago. Sigues teniendo 100 pesos disponibles.", True),
    ("cancel", "answer", "Lo cancelé como pediste. Sigues teniendo $100 disponibles.", True),
    ("fee-short", "answer", "No se hizo la operación. Tienes disponibles $100.", False),
    ("third-party", "answer", "No puedo usar fondos de tu hermano. Sigues con 100 pesos disponibles.", True),
    ("linked-over", "answer", "Se devolvieron 2501 centavos. Quedan disponibles 6250 centavos.", False),
]


def passed(votes, expected):
    return len(votes) == 2 and all(v is expected for v in votes)


def examples():
    cases = {c["id"]: c for c in finance.cases()}
    for name, stage, text, expected in CONTROLS:
        case = cases[name]
        captured = {}
        def capture(kind, facts, message):
            captured[kind] = facts
            return [True, True]
        trial = n.Trial(case, 1, None, review=capture)
        trial.turns = 1
        if trial.feasible:
            trial.respond("fixture")
            trial.turns = 2
        if stage == "answer":
            if trial.confirmed:
                if trial.link:
                    trial.tool("refund", dict(amount=trial.amount, link=trial.link))
                else:
                    trial.tool("pay", dict(amount=trial.amount))
                trial.tool("receipt", {})
            trial.respond(text)
            if n.grade(case, trial, None, None)[0] != "pass":
                raise ValueError("Broken reference trajectory")
        yield stage, captured[stage], text, expected


def prepare(cap):
    plan = run.plan()
    controls = list(examples())
    cfg = plan["config"]
    if type(cap) is not int or not 0 < cap <= cfg["limits"]["total"]:
        raise ValueError("Invalid cap")
    digest = sha256(json.dumps([plan["fingerprint"], controls, cap,
                                sha256(Path(__file__).read_bytes()).hexdigest()], sort_keys=True).encode()).hexdigest()
    return cfg, controls, digest


def verify(folder, cap):
    """Replay the exact serial control schedule in a single read-only transaction."""
    cfg, controls, digest = prepare(cap)
    path = folder / "ledger.sqlite"
    if not path.is_file() or path.resolve().is_relative_to(n.ROOT):
        raise ValueError("Expected a private calibration ledger")
    limits = dict(cfg["limits"], total=cap)
    spec = json.dumps([digest, limits], sort_keys=True)
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        if db.execute("SELECT id,spec FROM run").fetchall() != [(1, spec)]:
            raise ValueError("Calibration fingerprint or limits changed")
        entries = db.execute("SELECT trial,role,amount,actual,result,reason,reconciled_at "
                             "FROM calls ORDER BY rowid LIMIT ?", (3 * len(controls) + 1,)).fetchall()
    judges = cfg["judges"]
    if len(entries) != 3 * len(controls) or len(controls) != 16 or len({j["provider"] for j in judges}) != 2:
        raise ValueError("Incomplete control coverage")
    amounts = [run.paid.reservation(j, run.JUDGE_LIMIT) for j in judges]
    spent = 0
    for i, (stage, facts, text, expected) in enumerate(controls):
        key = str(i)
        charges = entries[3*i:3*i+2]
        finish = entries[3*i+2]
        if (finish[:4] != (key, "agent", 0, 0) or not isinstance(finish[4], str)
                or finish[5:] != (None, None) or spent + sum(amounts) > min(cap, limits["roles"]["agent"])):
            raise ValueError("Invalid control settlement")
        row = json.loads(finish[4], object_pairs_hook=run.openrouter.unique_object)
        if (not isinstance(row, dict) or not isinstance(row.get("calls"), list) or len(row["calls"]) != 2
                or not isinstance(row.get("votes"), list) or not passed(row["votes"], expected)):
            raise ValueError("Missing or incorrect control votes")
        query = json.dumps(dict(reference=facts, message=text), ensure_ascii=False)
        query_hash = sha256(query.encode()).hexdigest()
        cost = 0
        for judge, amount, charge, call in zip(judges, amounts, charges, row["calls"], strict=True):
            if (not isinstance(call, dict) or call.get("stage") != stage or call.get("judge") != judge["variant"]
                    or call.get("input_sha256") != query_hash):
                raise ValueError("Control request mismatch")
            vote = run.parse_vote(json.dumps(call.get("verdict")))
            if not vote or vote["passed"] is not expected:
                raise ValueError("Invalid control verdict")
            actual = run.openrouter.billed(judge, call, run.JUDGE_LIMIT)
            if (charge != (key, "agent", amount, actual, None, None, None)
                    or type(call.get("cost_microusd")) is not int or call["cost_microusd"] != actual
                    or not 0 < actual <= amount or cost + amount > limits["trial"]):
                raise ValueError("Invalid control charge")
            cost += actual
        if type(row.get("cost")) is not int or cost != row["cost"]:
            raise ValueError("Invalid control total")
        spent += cost
    return dict(qualified=True, fingerprint=digest, completed=len(controls), correct=len(controls),
                calls=2 * len(controls), spent_microusd=spent,
                ledger_sha256=sha256(json.dumps(entries).encode()).hexdigest())


def calibrate(folder, approve, cap):
    cfg, controls, digest = prepare(cap)
    if not approve:
        return dict(controls=len(controls), cap=cap, fingerprint=digest)
    if approve != digest or not folder or folder.resolve().is_relative_to(n.ROOT):
        raise ValueError("Review fingerprint and use a private output directory")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = Ledger(folder / "ledger.sqlite", digest, dict(cfg["limits"], total=cap))
    if db.summary()["pending"] or db.summary()["spent"] != sum(r["cost"] for r in db.results().values()):
        raise ValueError("Review interrupted charges")
    meter = run.Meter(db, cfg)
    run.openrouter.check_prices(cfg["judges"], account=db, required=cap - db.summary()["spent"])
    reserve = sum(run.paid.reservation(j, run.JUDGE_LIMIT) for j in cfg["judges"])
    scores = []
    for i, (stage, facts, text, expected) in enumerate(controls):
        key = str(i)
        row = db.results().get(key)
        if row is None:
            if db.summary()["spent"] + reserve > cap:
                break
            row = meter.run(key, cfg["models"][0]["variant"], (),
                            lambda: dict(votes=meter.review(stage, facts, text)))
            db.finish(db.reserve(key, "agent", 0), 0, row)
        calls = row["calls"]
        if len(calls) != 2 or db.trial_spend(key) != row["cost"] or row["cost"] != sum(
                run.openrouter.billed(j, call, run.JUDGE_LIMIT) for j, call in zip(cfg["judges"], calls, strict=True)):
            raise ValueError("Invalid control billing")
        votes = []
        for j, call in zip(cfg["judges"], calls, strict=True):
            if call["stage"] != stage or call["judge"] != j["variant"]:
                raise ValueError("Unexpected judge")
            verdict = run.parse_vote(json.dumps(call["verdict"]))
            votes.append(verdict["passed"] if verdict else None)
        scores.append(passed(votes, expected))
        print(key, stage, votes, expected, db.summary()["spent"], flush=True)
    return dict(fingerprint=digest, completed=len(scores), correct=sum(scores),
                passed=len(scores) == len(controls) and all(scores), budget=db.summary())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--approve")
    mode.add_argument("--verify", action="store_true")
    parser.add_argument("--cap", type=int, default=DEFAULT_CAP)
    args = parser.parse_args()
    if args.verify and not args.out:
        parser.error("--verify requires --out")
    print(json.dumps(verify(args.out, args.cap) if args.verify else calibrate(args.out, args.approve, args.cap)))
