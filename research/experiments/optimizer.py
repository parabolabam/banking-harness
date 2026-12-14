"""Prompt-only GEPA adapter. The caller supplies the scorer and reflection model."""

import json
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path

import gepa
from gepa.core.adapter import EvaluationBatch


def optimize(train: list[dict], val: list[dict], initial: str,
             evaluate: Callable[[str, dict], tuple[float, str]],
             reflect: Callable[[str], str], budget: int, seed: int, run_dir: Path) -> dict:
    """Budget counts all example evaluations, including the seed validation."""
    if not train or not val or not initial.strip() or budget < len(val):
        raise ValueError("need a seed, train and validation sets, and seed validation budget")
    if any(example in train for example in val):
        raise ValueError("training and validation examples must be disjoint")
    run_dir.mkdir(parents=True, exist_ok=True)
    output = run_dir / "optimization.json"
    if output.exists():
        raise FileExistsError(output)

    class Adapter:
        calls = 0
        reflections = 0

        def evaluate(self, batch, candidate, capture_traces=False):
            scores, traces = [], []
            for example in batch:
                if self.calls >= budget:
                    raise RuntimeError("evaluation budget exhausted")
                self.calls += 1
                score, feedback = evaluate(candidate["system_prompt"], example)
                if not 0 <= score <= 1 or not isinstance(feedback, str):
                    raise ValueError("expected a score in [0, 1] and textual feedback")
                scores.append(score)
                traces.append({"score": score, "feedback": feedback})
            return EvaluationBatch(outputs=scores, scores=scores,
                                   trajectories=traces if capture_traces else None)

        def make_reflective_dataset(self, candidate, eval_batch, components_to_update):
            return {"system_prompt": eval_batch.trajectories}

        def propose_new_texts(self, candidate, reflective_dataset, components_to_update):
            self.reflections += 1
            request = json.dumps({"current": candidate["system_prompt"],
                                  "train": reflective_dataset["system_prompt"]}, ensure_ascii=False)
            proposal = reflect("Improve this system prompt. Return only its replacement.\n" + request)
            if not isinstance(proposal, str) or not proposal.strip():
                raise ValueError("empty proposal")
            return {"system_prompt": proposal.strip()}

    class Quiet:
        def log(self, message):
            pass  # Keep prompts out of the process log.

    adapter = Adapter()
    # GEPA checks budgets between iterations. Reserve a complete parent/child
    # minibatch pair and full validation before starting another iteration.
    result = gepa.optimize(
        seed_candidate={"system_prompt": initial}, trainset=train, valset=val,
        adapter=adapter, seed=seed, reflection_minibatch_size=1, max_metric_calls=budget,
        stop_callbacks=[lambda state: adapter.calls + 2 + len(val) > budget],
        logger=Quiet(), track_best_outputs=False, raise_on_exception=True,
    )
    record = {
        "gepa": version("gepa"), "seed": seed, "budget": budget,
        "best_prompt": result.best_candidate["system_prompt"], "best_idx": result.best_idx,
        "candidates": result.candidates, "parents": result.parents,
        "val_scores": result.val_aggregate_scores,
        "metric_calls": adapter.calls, "reflections": adapter.reflections,
    }
    with output.open("x", encoding="utf-8") as stream:
        json.dump(record, stream, ensure_ascii=False, indent=2)
    return record
