"""Re-evaluate commands and reconcile charges without network or credentials."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

import finance
import finance_pilot
import openrouter
import paid


def verify(row, case, model, maximum):
    if (row["case"] != case["id"] or row["variant"] != model["variant"]
            or not isinstance(row["commands"], list) or not isinstance(row["calls"], list)
            or len(row["commands"]) != len(row["calls"])):
        raise ValueError("Invalid command log")
    commands = iter(row["commands"])
    replay = finance.run(case, lambda view: next(commands, None))
    if (any(row[k] != value for k, value in replay.items())
            or row["passed"] is not all(replay["checks"].values())):
        raise ValueError("Replay mismatch")
    costs = [openrouter.billed(model, call, maximum) for call in row["calls"]]
    if costs != [call["cost_microusd"] for call in row["calls"]] or sum(costs) != row["cost"]:
        raise ValueError("Cost mismatch")
    return costs


def summarize(folder):
    plan = json.loads((folder / "plan.json").read_bytes())
    if plan != finance_pilot.plan():
        raise ValueError("Plan changed")
    cfg = plan["config"]
    models = paid.variants(cfg)
    cases = {c["id"]: c for c in plan["cases"]}
    expected = {v + "/" + c for v in models for c in cases}
    with closing(sqlite3.connect((folder / "ledger.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        spec, = db.execute("SELECT spec FROM run WHERE id=1").fetchone()
        if json.loads(spec) != [plan["fingerprint"], cfg["limits"]]:
            raise ValueError("Unexpected ledger")
        charges, rows = {}, {}
        for key, amount, actual, result in db.execute("SELECT trial,amount,actual,result FROM calls ORDER BY rowid"):
            if key not in expected or key in rows or actual is None or not 0 <= actual <= amount:
                raise ValueError("Unknown, duplicated or unsettled trial")
            if result is None:
                charges.setdefault(key, []).append(actual)
            elif amount == 0:
                rows[key] = json.loads(result)
            else:
                raise ValueError("Unexpected completion charge")
    if set(charges) != rows.keys():
        raise ValueError("Interrupted trial")
    routes = {}
    for key, row in rows.items():
        variant, name = key.rsplit("/", 1)
        costs = verify(row, cases[name], models[variant], cfg["max_output_tokens"])
        if costs != charges[key] or sum(costs) > cfg["limits"]["trial"]:
            raise ValueError("Ledger mismatch")
        route = routes.setdefault(variant, dict(passed=0, calls=0, cost_microusd=0, outcomes={}))
        route["passed"] += int(row["passed"])
        route["calls"] += len(costs)
        route["cost_microusd"] += sum(costs)
        route["outcomes"][name] = [k for k, ok in row["checks"].items() if not ok]
    spent = sum(r["cost_microusd"] for r in routes.values())
    if spent > cfg["limits"]["total"]:
        raise ValueError("Over budget")
    return dict(fingerprint=plan["fingerprint"], planned=len(expected), completed=len(rows),
                cost_microusd=spent, routes=routes)


if __name__ == "__main__":
    print(json.dumps(summarize(Path(sys.argv[1]).resolve()), indent=2))
