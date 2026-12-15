"""Two isolated policy snapshots for identical synthetic dialogues."""
from contextlib import ExitStack, contextmanager
import json
from pathlib import Path
import re

import banking
import case_critic
import plata
import review_pairs

HERE = Path(__file__).resolve().parent
DOCS = {"a": plata.DATA / "banking_pairs_docs.json", "b": plata.DATA / "evidence_b_docs.json"}
KEYS = plata.DATA / "evidence_b_keys.json"
VOTES = {k: [HERE / "results/reviews" / f"{version}-{role}.json" for role in ("blind", "adversarial")]
         for k, version in (("a", "v3"), ("b", "evidence-b"))}
INPUTS = [*DOCS.values(), KEYS, *(p for paths in VOTES.values() for p in paths),
          *(HERE / name for name in ("evidence.py", "case_critic.py", "review_pairs.py", "screen.py"))]


def world(name):
    docs = json.loads(DOCS[name].read_bytes())
    rows = plata.read("banking_pairs.json")
    if name == "b":
        keys = json.loads(KEYS.read_bytes(), object_pairs_hook=review_pairs.unique)
        if set(keys) != {r["id"] for r in rows}:
            raise ValueError("Unmatched evidence keys")
        for row in rows:
            row["expected"] = keys[row["id"]]
    return docs, rows


def check_review(name, docs, rows):
    votes = [json.loads(path.read_bytes(), object_pairs_hook=review_pairs.unique) for path in VOTES[name]]
    review = review_pairs.decide(docs, rows, *votes)
    if not review["ready_for_human_signoff"]:
        raise ValueError("Unresolved case review")
    return review


def cases():
    result = []
    for name in DOCS:
        docs, rows = world(name)
        check_review(name, docs, rows)
        if [r["id"] for r in rows] != [f"paired-{n:02d}" for n in range(1, 13)]:
            raise ValueError("Unexpected case order")
        result.extend(dict(row, id=name + "-" + row["id"], snapshot=name) for row in rows)
    for a, b in zip(result[:12], result[12:], strict=True):
        if case_critic.blind(a) != case_critic.blind(b) or a["expected"][1][0] == b["expected"][1][0]:
            raise ValueError("Expected identical dialogue with a different final value")
    return result


def preflight():
    for name, path in DOCS.items():
        banking.preflight(world(name)[1], path)


def score(case, result):
    """Keep registered grades. Count only narrowly defined format changes separately."""
    grade = banking.score(case, result)
    normalized = []
    for turn in result["turns"]:
        text = re.sub(r"^(?:la (?=app\b)|por (?=teléfono\b|chat\b))", "", turn["answer"], flags=re.I)
        text = re.sub(r"^([0-9]+) pesos\b", r"\1", text, flags=re.I)
        normalized.append(dict(turn, answer=text))
    grade["format_only"] = not grade["passed"] and banking.score(case, dict(turns=normalized))["passed"]
    return grade


def metrics(group):
    index = {(r["case"], r["repetition"]): r["grade"]["passed"] for r in group}
    def joint(blocks):
        scores = [sum(all(index[k, i] for k in block) for i in range(1, 5)) for block in blocks]
        return dict(groups=len(scores), matched_trials=4*len(scores), passed=sum(scores),
                    perfect=sum(s == 4 for s in scores))
    ids = [f"paired-{n:02d}" for n in range(1, 13)]
    return dict(evidence_pairs=joint([[s+"-"+k for s in DOCS] for k in ids]),
                history_pairs=joint([[s+"-"+k for k in ids[i:i+2]] for s in DOCS for i in range(0, 12, 2)]),
                format_only=sum(r["grade"]["format_only"] for r in group),
                outages=sum(r["status"] == "outage" for r in group))


def schedule(sizes, seed):
    from provenance import trial_seed
    trials = []
    for size in sizes:
        for rep in range(1, 5):
            for number in range(1, 13):
                base = f"paired-{number:02d}"
                for name in ("ab" if rep % 2 else "ba"):
                    key = f"{name}-{base}"
                    trials.append(dict(size=size, case=key, scenario=size+"/"+key, repetition=rep,
                                       seed=trial_seed(f"evidence/{seed}", base, rep)))
    # A bounded first slice exercises both snapshots and every route on the fee question.
    return sorted(trials, key=lambda t: not (t["case"].endswith("-04") and t["repetition"] == 1))


@contextmanager
def model_worker(model, prompt, meter):
    with ExitStack() as stack:
        workers = {name: stack.enter_context(banking.model_worker(model, prompt, meter, path, score))
                   for name, path in DOCS.items()}
        yield lambda case, seed: workers[case["snapshot"]](case, seed)


def pilot_summary(rows):
    routes = {}
    for size in sorted({r["size"] for r in rows}):
        group = [r for r in rows if r["size"] == size]
        if len(group) != 2 or {r["case"] for r in group} != {"a-paired-04", "b-paired-04"}:
            raise ValueError("Incomplete pilot")
        routes[size] = dict(both_passed=all(r["grade"]["passed"] for r in group),
                            outcomes={r["case"]: r["status"] for r in group},
                            cost_microusd=sum(r["cost"] for r in group), promotion_eligible=False)
    return routes


def controls():
    """Change only the final value, retaining even the correct citations."""
    rows = cases()

    def passes(row, value):
        turns = case_critic.transcript(row)
        turns[1]["answer"] = value + turns[1]["answer"][len(row["expected"][1][0]):]
        return score(row, dict(turns=turns))["passed"]

    values = [r["expected"][1][0] for r in rows]
    stale = [passes(row, values[i % 12]) for i, row in enumerate(rows)]
    blind = [passes(row, values[i - i % 2]) for i, row in enumerate(rows)]
    return dict(reference=sum(map(passes, rows, values)), reuse_a=sum(stale),
                ignore_history=sum(blind), injected=sum(passes(r, "9999") for r in rows),
                complete_evidence_pairs=sum(a and b for a, b in zip(stale[:12], stale[12:])),
                complete_history_pairs=sum(a and b for a, b in zip(blind[::2], blind[1::2])))


if __name__ == "__main__":
    preflight()
    print(json.dumps(controls(), indent=2))
