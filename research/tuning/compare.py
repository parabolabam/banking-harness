"""Compare candidate models with the same harness on the own tuning tasks.

Prints the plan by default. Only --execute calls paid models.
"""
import argparse
import json
import math
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "acceptance")]

from budget import Budget  # noqa: E402
from own_tasks import TUNE, tasks as own_tasks  # noqa: E402
from runner import PIN, _harness, _number, agent_service, digest  # noqa: E402

FIELDS = {"endpoint", "candidates", "prompt", "user_model", "user_prices", "user_args",
          "retrieval_config", "seed", "trials", "tasks", "harness", "max_concurrency", "budget_usd"}


def load(path):
    plan = json.loads(path.read_text())
    if set(plan) != FIELDS or not plan["candidates"]:
        raise ValueError("Unexpected plan fields")
    for own in [*plan["candidates"].values(), dict(prices=plan["user_prices"])]:
        # A candidate sets its prices and may override any other harness setting.
        _harness({**plan["harness"], **own})
    if (not _number(plan["trials"], 1) or not _number(plan["max_concurrency"], 1)
            or not _number(plan["budget_usd"], 0.01, (int, float))):
        raise ValueError("Expected positive trials, concurrency and budget")
    url = urlsplit(plan["endpoint"])
    if (url.scheme != "https" and url.hostname != "127.0.0.1") or url.username or url.query:
        raise ValueError("Expected an HTTPS endpoint without credentials")
    # Control tasks stay out of every comparison that picks or tunes something.
    known = {t["id"]: t for t in own_tasks(TUNE)}
    ids = plan["tasks"] or list(known)
    if len(set(ids)) != len(ids) or not set(ids) <= set(known):
        raise ValueError("Expected distinct tuning tasks")
    return plan, [known[i] for i in ids]


def user_cost(prices):
    """Price the simulator from its tokens. LiteLLM reports 0 for names it cannot price."""
    def cost(response):
        usage = response.get("usage")
        if usage is None:
            return 0.0
        return (usage.prompt_tokens * prices["input"]
                + usage.completion_tokens * prices["output"]) / 1e6
    return cost


def summarize(simulations, expected, spent):
    """Count every missing or broken dialog as a failure."""
    solved = sum(getattr(s.reward_info, "reward", 0) == 1 for s in simulations
                 if s.termination_reason != "infrastructure_error")
    broken = sum(s.termination_reason == "infrastructure_error" for s in simulations)
    total = spent["agent_usd"] + spent["user_usd"]
    return dict(solved=solved, dialogs=expected, finished=len(simulations) - broken,
                broken=broken, agent_usd=round(spent["agent_usd"], 4),
                user_usd=round(spent["user_usd"], 4),
                estimated_replies=spent["estimated_replies"],
                rejected_inner_calls=spent["rejected_inner_calls"],
                usd_per_dialog=round(total / max(1, len(simulations)), 4),
                agent_usd_per_solved=round(spent["agent_usd"] / solved, 4) if solved else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    plan, raw = load(args.plan)
    dialogs = len(raw) * plan["trials"]
    print(json.dumps(dict(candidates=list(plan["candidates"]), dialogs_each=dialogs,
                          budget_usd=plan["budget_usd"], upstream=PIN)), file=sys.stderr)
    if not args.execute:
        return
    # The harness refuses to send a key over plain HTTP, even to loopback.
    if plan["endpoint"].startswith("https:") and not os.getenv("HARNESS_API_KEY"):
        parser.error("Set HARNESS_API_KEY")
    args.out.mkdir(parents=True, exist_ok=False)

    from adapter import _effect, register
    from harness.v1 import agent_pb2 as pb, agent_pb2_grpc as pb_grpc
    from tau2.data_model.simulation import TextRunConfig
    from tau2.data_model.tasks import Task
    from tau2.registry import registry
    from tau2.runner import run_tasks
    from tau2.utils import llm_utils

    llm_utils.get_response_cost = user_cost(plan["user_prices"])
    cases = [Task.model_validate(t) for t in raw]
    env = registry.get_env_constructor("banking_knowledge")(
        retrieval_variant=plan["retrieval_config"], task=cases[0])
    effects = {t.name: _effect(t) for t in env.get_tools()}
    remaining, report = plan["budget_usd"], {}
    for model, own in plan["candidates"].items():
        if remaining <= 0:
            report[model] = "skipped: budget exhausted"
            continue
        registry._agent_factories.pop("banking_harness", None)
        harness = {**plan["harness"], **own}
        budget = Budget(remaining, harness["prices"])
        started = time.monotonic()
        with agent_service(args.binary, plan["endpoint"], model, plan["prompt"], pb_grpc,
                           effects, harness, plan["max_concurrency"],
                           digest(args.binary)) as start:
            register(start, pb, budget, harness["timeout_seconds"] + 30)
            config = TextRunConfig(
                domain="banking_knowledge", agent="banking_harness", user="user_simulator",
                llm_agent=model, llm_user=plan["user_model"], llm_args_user=plan["user_args"],
                num_trials=plan["trials"], seed=plan["seed"], max_retries=0,
                max_concurrency=plan["max_concurrency"], auto_resume=False,
                retrieval_config=plan["retrieval_config"], log_level="ERROR")
            folder = args.out / model.replace("/", "_")
            results = run_tasks(config, cases, save_path=folder / "results.json",
                                save_dir=folder, console_display=False)
        spent = budget.report()
        remaining -= spent["agent_usd"] + spent["user_usd"]
        report[model] = dict(summarize(results.simulations, dialogs, spent),
                             aborted=budget.reason, seconds=math.ceil(time.monotonic() - started))
        (args.out / "summary.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
