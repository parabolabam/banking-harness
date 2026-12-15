"""Compare independent blind and adversarial reviews without modifying the paid suite."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

import case_critic as critic


def validate(row):
    def strings(items):
        return isinstance(items, list) and all(isinstance(s, str) and s.strip() for s in items)

    if not isinstance(row, dict) or not strings(row.get("concerns")):
        raise ValueError("Expected a list of nonempty concerns")
    answers = row.get("answers")
    if not isinstance(answers, list) or len(answers) != 2:
        raise ValueError("Review must cover both turns")
    for turn in answers:
        if (not isinstance(turn, list) or len(turn) != 2 or not isinstance(turn[0], str)
                or not turn[0].strip() or not turn[1] or not strings(turn[1])):
            raise ValueError("Expected an answer and source IDs")


def decide(docs, cases, blind, adversarial):
    checks = critic.inspect(docs, cases)
    findings = {}
    for role, review in (("blind", blind), ("adversarial", adversarial)):
        if not isinstance(review, dict) or not isinstance(review.get("reviews"), dict):
            raise ValueError("Missing reviews")
        for row in review["reviews"].values():
            validate(row)
        findings[role] = critic.evaluate(docs, cases, review)
    flagged = set(findings["blind"]) | set(findings["adversarial"])
    groups = defaultdict(list)
    for case in cases:
        groups[critic.normal(case["followup"])].append(case["id"])
    cleared, held = [], []
    for ids in groups.values():
        if not checks["ready_for_review"] or flagged.intersection(ids):
            held.append(ids)
        else:
            cleared.append(ids)
    return dict(packet_digest=blind["digest"], draft_digest=critic.digest([docs, cases]),
                review_digests=dict(blind=critic.digest(blind), adversarial=critic.digest(adversarial)),
                findings=findings, structural_errors=checks["errors"], mutations=checks["mutations"],
                mutation_failures=checks["mutation_failures"], citation_review=checks["citation_review"],
                held_pairs=held, cleared_pairs=cleared,
                ready_for_human_signoff=bool(cleared) and not held, promotion_eligible=False)


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate review field")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("blind", type=Path)
    parser.add_argument("adversarial", type=Path)
    args = parser.parse_args()
    if args.blind.samefile(args.adversarial):
        parser.error("Supply two independent review files")
    docs, cases = critic.load(paired=True)
    critic.check_topics(cases)
    votes = [json.loads(p.read_bytes(), object_pairs_hook=unique) for p in (args.blind, args.adversarial)]
    report = decide(docs, cases, *votes)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not report["ready_for_human_signoff"]:
        raise SystemExit(2)
