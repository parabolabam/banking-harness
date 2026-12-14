"""Offline, prompt-only GEPA pilot. No benchmark or transfer cases are evaluated."""

import argparse
import json
import re
import tempfile
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PLATA = HERE.parent / "retrieval/plata.json"
EARNED_FAILURES = {"tool_limit", "iteration_limit", "invalid_tool"}
OPTIONS = {
    "A": "Finish with the exact source ID in brackets, copied from search_knowledge.",
    "B": "List all applicable conditions explicitly before citing each relevant source ID.",
    "C": "Use the customer's own keywords to search. Answer every part concisely and cite the IDs.",
}


def read(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def corpus(split: str, destination: Path) -> Path:
    manifest = read("corpora.json")
    keys = manifest["plata_train"] + manifest["plata_dev"] if split == "pilot" else manifest[split]
    docs = read("nu.json") if split == "nu_gate" else read(PLATA)
    index = {doc["id"]: doc for doc in docs}
    if len(index) != len(docs) or len(keys) != len(set(keys)):
        raise ValueError("duplicate document")
    destination.write_text(json.dumps([index[k] for k in keys], ensure_ascii=False), encoding="utf-8")
    return destination


def original_score(case: dict, result: dict) -> dict:
    answer = result["answer"]
    refs = [rf"(?<![\w-]){re.escape(key)}(?![\w-])" for key in case["relevant"]]
    citations = all(re.search(p, answer) for p in refs)
    citations = citations and set(re.findall(r"\[([\w-]+)\]", answer)).issubset(case["relevant"])
    text = re.sub("|".join(refs), " ", answer)
    coverage = sum(bool(re.search(p, text, re.I)) for p in case["required"]) / len(case["required"])
    forbidden = any(re.search(p, text, re.I) for p in case["forbidden"])
    value = 0.0 if forbidden or result.get("stop") else .75 * coverage + .25 * citations
    feedback = f"Required coverage {coverage:.0%}, citations {citations}, contradiction {forbidden}"
    if result.get("stop") in EARNED_FAILURES:
        feedback = "No usable answer: " + result["stop"]
    return dict(passed=value == 1, score=value, coverage=coverage, citations=citations,
                forbidden=forbidden, feedback=feedback)


def score(case, result):
    if __package__:
        from . import grounding
    else:
        import grounding
    grade = original_score(case, result)
    answer = result["answer"]
    valid = grounding.check(answer, case["relevant"], result.get("searches"))
    if not valid:
        grade.update(passed=False, citations=False, score=0.0)
        if not result.get("stop"):
            grade["feedback"] = ("Raw tool payload" if grounding.raw(answer)
                                 else "Search once and cite exact retrieved IDs in brackets")
    return grade


def candidate(initial, selection):
    return (initial + "\n" + OPTIONS.get(selection.strip(), "")).strip()


def pilot(out: Path, budget=16, seed=42):
    import local
    import models
    from optimizer import optimize
    from provenance import freeze

    train, dev = read("plata_train.json"), read("plata_dev.json")
    initial = (HERE / "instruction.txt").read_text(encoding="utf-8").strip()
    cfg = {"budget": budget, "student": models.metadata("0.5"), "reflector": models.metadata("1.5")}
    files = [PLATA] + [HERE / name for name in ("plata_train.json", "plata_dev.json", "corpora.json",
                                               "instruction.txt", "optimizer.py", "grounding.py", "tune.py", "local.py", "models.py")]
    manifest = freeze(ROOT, files, cfg, seed)
    if out.resolve().is_relative_to(ROOT) or budget > 100:
        raise ValueError("Use an external output directory and at most 100 evaluations")
    out.mkdir(mode=0o700, parents=True)
    with (out / "provenance.json").open("x") as stream:
        json.dump({"config": cfg, **manifest}, stream, indent=2)
    with ExitStack() as stack:
        trace = stack.enter_context((out / "trace.jsonl").open("x", encoding="utf-8"))
        path = corpus("pilot", Path(stack.enter_context(tempfile.TemporaryDirectory())) / "pilot.json")
        student = stack.enter_context(models.server("0.5"))
        teacher = stack.enter_context(models.server("1.5"))
        agents = {}

        def record(**event):
            print(json.dumps(event, ensure_ascii=False), file=trace, flush=True)

        def evaluate(prompt, example):
            if prompt not in agents:
                agents[prompt] = stack.enter_context(local.agent(ROOT, *student, path, prompt))
            result = agents[prompt](example["query"])
            grade = score(example, result)
            record(case=example["id"], prompt=prompt, result=result, grade=grade)
            if result["stop"] and result["stop"] not in EARNED_FAILURES:
                raise RuntimeError("incomplete model trial: " + result["stop"])
            return grade["score"], grade["feedback"]

        def reflect(request):
            choices = "\n".join(f"{k}: {v}" for k, v in OPTIONS.items())
            task = ("Choose a generic instruction based on this training feedback. "
                    "Reply with one letter only: A, B or C.\n" + choices + "\n" +
                    request.split("\n", 1)[-1])
            response = local.reflect(*teacher, task)
            proposed = candidate(initial, response)
            record(reflection=request, selection=response, proposed=proposed)
            return proposed

        return optimize(train, dev, initial, evaluate, reflect, budget, seed, out)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--budget", type=int, default=16)
    cli.add_argument("--seed", type=int, default=42)
    print(json.dumps(pilot(**vars(cli.parse_args())), indent=2))
