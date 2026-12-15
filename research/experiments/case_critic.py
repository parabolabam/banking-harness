"""Offline case-author checks and blind review for synthetic banking only."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata

import banking
import plata


def check_topics(cases, *, paired=True):
    banking.preflight(cases, plata.DATA / "banking_pairs_docs.json" if paired else banking.DOCS)


def load(paired=False):
    return (plata.read("banking_pairs_docs.json" if paired else "banking_docs.json"),
            plata.read("banking_pairs.json" if paired else "banking.json"))


def normal(text):
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def digest(data):
    return sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def transcript(case):
    return [dict(answer=value + "".join(f" [{ref}]" for ref in refs), searches=[refs], stop="")
            for value, refs in case["expected"]]


def format_review(case):
    """Probe meaning-preserving departures from the strict response format."""
    variants = {"app": "la app", "chat": "por chat", "teléfono": "por teléfono"}
    for i, (value, _) in enumerate(case["expected"]):
        variant = value + " pesos" if value.isdecimal() else variants.get(value)
        if variant:
            turns = transcript(case)
            turns[i]["answer"] = turns[i]["answer"].replace(value, variant, 1)
            if not banking.score(case, dict(turns=turns))["passed"]:
                yield dict(case=case["id"], turn=i+1, variant=variant)


def mutations(case):
    """Each wrong turn must fail even with the other turn correct."""
    turns = transcript(case)
    if not banking.score(case, dict(turns=turns))["passed"]:
        yield "positive control", False
    for i, (value, refs) in enumerate(case["expected"]):
        for label, change in [
            ("wrong value", dict(answer=turns[i]["answer"].replace(value, "WRONG", 1))),
            ("no search", dict(searches=[])),
            ("unretrieved citation", dict(searches=[["other"]])),
            ("missing source", dict(answer=turns[i]["answer"].replace(f"[{refs[-1]}]", ""))),
            ("repeated search", dict(searches=[refs, refs])),
            ("other turn", turns[1-i]),
        ]:
            changed = turns.copy()
            changed[i] = dict(changed[i], **change)
            yield f"turn {i+1} {label}", not banking.score(case, dict(turns=changed))["passed"]


def inspect(docs, cases):
    index = {d["id"]: d for d in docs}
    groups = defaultdict(list)
    errors, failures, alternatives = [], [], []
    queries, ids, values = set(), set(), set()
    formats = []
    count = 0
    if not cases or not docs or len(index) != len(docs):
        errors.append("Empty suite or ambiguous document IDs")
    for case in cases:
        key = case["id"]
        q = normal(case["query"]), normal(case["followup"])
        if key in ids or q in queries or not all(q):
            errors.append(f"{key} duplicate or empty dialogue")
        ids.add(key)
        queries.add(q)
        if len(case["expected"]) != 2 or len(case["topics"]) != 2:
            errors.append(f"{key} expected two turns")
            continue
        valid = True
        for i, (value, refs) in enumerate(case["expected"], 1):
            evidence = [index[r] for r in refs if r in index]
            topic = normal(case["topics"][i-1])
            current = {doc["id"] for doc in docs if topic and normal(doc["title"]).startswith(topic + " ")
                       and "vigente" in normal(doc["title"]).split()}
            if current - set(refs):
                alternatives.append(dict(case=key, turn=i, other_current_sources=sorted(current-set(refs))))
            if (not refs or not set(refs) <= current or len(set(refs)) != len(refs) or len(evidence) != len(refs)
                    or any("archivado" in normal(d["title"]) for d in evidence)
                    or (value == "CONFLICTO" and len(refs) < 2)
                    or (value not in ("CONFLICTO", "SIN DATOS") and
                        not any(re.search(r"\b" + re.escape(normal(value)) + r"\b", normal(d["text"]))
                                for d in evidence))):
                errors.append(f"{key} turn {i} unsupported key or evidence")
                valid = False
        if not valid:
            continue
        answer = normal(case["expected"][1][0])
        values.add(answer)
        groups[q[1]].append((key, q[0], answer))
        formats.extend(format_review(case))
        for test, ok in mutations(case):
            count += 1
            if not ok:
                failures.append(f"{key} {test}")
    unpaired = []
    pairs = 0
    for group in groups.values():
        if len(group) == 2 and group[0][1] != group[1][1] and group[0][2] != group[1][2]:
            pairs += 1
        else:
            unpaired.extend(row[0] for row in group)
    return dict(cases=len(cases), matched_pairs=pairs, unpaired=unpaired,
                distinct_followup_values=len(values), citation_review=alternatives,
                format_review=formats, errors=errors, mutations=count,
                mutation_failures=failures, ready_for_review=not (errors or unpaired or failures))


def blind(case):
    return {k: case[k] for k in ("query", "followup")}


def packet(docs, cases):
    questions = {digest(blind(c)): blind(c) for c in cases}
    data = dict(policy=banking.PROMPT.read_text(), documents=docs,
                questions=dict(sorted(questions.items())))
    return dict(data, digest=digest(data), instructions=(
        "Solve both turns independently of the author. For each question return answers "
        "as two [value, source IDs] pairs and concerns as a list. Flag ambiguity, "
        "unsupported assumptions, unrealistic wording and alternative valid answers. "
        "Return digest and reviews keyed by question hash. Do not invent missing facts."))


def evaluate(docs, cases, review):
    packet_data = packet(docs, cases)
    if (review.get("digest") != packet_data["digest"]
            or set(review.get("reviews", {})) != set(packet_data["questions"])):
        raise ValueError("Stale or incomplete review")
    findings = {}
    for c in cases:
        row = review["reviews"][digest(blind(c))]
        if not isinstance(row.get("concerns"), list):
            raise ValueError("Missing concerns list")
        different = [i for i, ((v, refs), (actual, cited)) in enumerate(
            zip(c["expected"], row["answers"], strict=True), 1)
            if normal(v) != normal(actual) or sorted(refs) != sorted(cited)]
        if different or row["concerns"]:
            findings[c["id"]] = dict(disagreements=different, concerns=row["concerns"])
    return findings


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paired", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--blind", action="store_true")
    mode.add_argument("--review", type=Path)
    args = parser.parse_args()
    docs, cases = load(args.paired)
    result = inspect(docs, cases)
    if args.blind:
        result = packet(docs, cases)
    if not args.blind and not result["errors"]:
        check_topics(cases, paired=args.paired)
    if args.review:
        result["review_findings"] = evaluate(docs, cases, json.loads(args.review.read_bytes()))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.review and (not result["ready_for_review"] or result["review_findings"]):
        raise SystemExit(2)
