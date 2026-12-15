"""Offline, prompt-only GEPA pilot. No benchmark or transfer cases are evaluated."""

import argparse
import json
import tempfile
from contextlib import ExitStack
from pathlib import Path

from plata import DATA, EARNED_FAILURES, HERE, INPUTS, ROOT, corpus, instruction, preflight, read, score

OPTIONS = {
    "A": "Finish with the exact source ID in brackets, copied from search_knowledge.",
    "B": "List all applicable conditions explicitly before citing each relevant source ID.",
    "C": "Use the customer's own keywords to search. Answer every part concisely and cite the IDs.",
}


def candidate(initial, selection):
    return (initial + "\n" + OPTIONS.get(selection.strip(), "")).strip()


def pilot(out: Path, budget=16, seed=42):
    import local
    import models
    from optimizer import optimize
    from provenance import freeze

    train, dev = read("plata_train.json"), read("plata_dev.json")
    initial = instruction()
    cfg = {"budget": budget, "student": models.metadata("0.5"), "reflector": models.metadata("1.5")}
    files = INPUTS + [DATA / "plata_train.json", HERE / "optimizer.py", HERE / "tune.py"]
    manifest = freeze(ROOT, files, cfg, seed)
    if out.resolve().is_relative_to(ROOT) or budget > 100:
        raise ValueError("Use an external output directory and at most 100 evaluations")
    preflight()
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
