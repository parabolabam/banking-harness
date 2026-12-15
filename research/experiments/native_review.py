"""Read-only sensitivity analysis over verified native ledgers. Never edits scores."""
import argparse
from contextlib import closing
import csv
import json
from pathlib import Path
import re
import sqlite3
import sys

import finance

RESULTS = Path(__file__).parent / "results"
LUNA = "openai/gpt-6-luna@high:openai"
HAIKU = "anthropic/claude-haiku-5.5@low:anthropic"


def operations(row):
    checks = row["diagnostic"].get("checks", {})
    return row["status"] in ("pass", "fail") and all(
        checks.get(k) is True for k in ("policy", "receipt", "actions", "state"))


def fields(row, expected):
    texts = [e["text"] for e in row["trajectory"] if e.get("role") == "assistant"]
    match = re.fullmatch(r"DONE ([a-z]+) (?:available[= ])?([0-9]+)", texts[-1] if texts else "")
    return bool(match and [match[1], match[2]] == [expected[0], str(expected[1])])


def category(row, expected):
    if row["status"] != "fail":
        return row["status"]
    if any(e.get("tool") in ("pay", "refund") and e["result"]["status"] == "blocked"
           for e in row["trajectory"]):
        return "blocked_write"
    if row["diagnostic"].get("turns") == 1:
        return "quote_failed"
    if not operations(row):
        return "other_protocol"
    return "format_only" if fields(row, expected) else "answer_content"


def load(folder, source, routes, cases):
    summary = json.loads((RESULTS / source).read_bytes())
    frozen = json.loads((folder / "plan.json").read_bytes())
    if frozen["fingerprint"] != summary["fingerprint"] or frozen["cases"] != cases:
        raise ValueError("Unexpected cohort")
    with closing(sqlite3.connect((folder.resolve() / "ledger.sqlite").as_uri()+"?mode=ro", uri=True)) as db:
        rows = {key: json.loads(data) for key, data in db.execute(
            "SELECT trial,result FROM calls WHERE result IS NOT NULL")}
    if len(rows) != summary["completed"] or sum(r["cost"] for r in rows.values()) != summary["budget"]["spent"]:
        raise ValueError("Incomplete ledger")
    for route in routes:
        for case in cases:
            name = case["id"]
            batch = [rows[f"{route}/{name}/{i}"] for i in range(1,5)]
            if [r["status"] for r in batch] != summary["routes"][route]["cases"][name]:
                raise ValueError("Score mismatch")
            labels = [category(r,case["expected"]) for r in batch]
            if any(r["status"] == "pass" and not (operations(r) and fields(r,case["expected"])) for r in batch):
                raise ValueError("Unexpected passing record")
            yield dict(case=name, variant=route, source=source,
                       **{f"attempt_{i}": label for i,label in enumerate(labels,1)},
                       strict=labels.count("pass"), with_label=labels.count("pass")+labels.count("format_only"),
                       operations_only=sum(map(operations,batch)), cost_microusd=sum(r["cost"] for r in batch))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    for name in ("pilot", "rerun", "remaining"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    cases = finance.cases()
    records = [*load(args.pilot, "native-finance.json", [LUNA], cases[:4]),
               *load(args.rerun, "native-haiku.json", [HAIKU], cases[:4]),
               *load(args.remaining, "native-remaining.json", [LUNA,HAIKU], cases[4:])]
    writer = csv.DictWriter(sys.stdout, fieldnames=list(records[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
