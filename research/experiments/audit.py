"""Prepare a blind synthetic panel audit or score three votes per reviewed item."""

import argparse
import hashlib
import json
from pathlib import Path

from panel import calibration


def prepare():
    rows, key = [], {}
    fixtures = json.loads((Path(__file__).parent / "datasets/audit.json").read_bytes())
    for case in fixtures:
        for variant in case["variants"]:
            example = {"messages": [{"role": "user", "text": case["goal"]},
                                    {"role": "assistant", "text": variant["answer"]}],
                       "rubric": case["rubric"]}
            raw = json.dumps(example, sort_keys=True).encode()
            uid = hashlib.sha256(raw).hexdigest()[:16]
            if uid in key or type(variant["label"]) is not bool:
                raise ValueError("invalid audit fixture")
            key[uid] = variant["label"]
            rows.append({"id": uid, **example})
    return sorted(rows, key=lambda r: r["id"]), key


def evaluate(rows, labels, votes):
    expected = {r["id"] for r in rows}
    if not isinstance(labels, dict) or not isinstance(votes, list) or set(labels) != expected:
        raise ValueError("incomplete audit")
    if (any(not isinstance(v, dict) or set(v) != {"id", "votes"} for v in votes)
            or len(votes) != len(expected) or {v["id"] for v in votes} != expected):
        raise ValueError("expected exactly one vote record per example")
    return calibration([{"label": labels[v["id"]], "votes": v["votes"]} for v in votes])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--labels", type=Path)
    parser.add_argument("--votes", type=Path)
    args = parser.parse_args()
    examples, _ = prepare()
    if bool(args.labels) != bool(args.votes):
        parser.error("supply both independent labels and panel votes")
    if args.votes:
        result = evaluate(examples, json.loads(args.labels.read_bytes()),
                          json.loads(args.votes.read_bytes()))
    else:
        result = examples
    print(json.dumps(result, ensure_ascii=False, indent=2))
