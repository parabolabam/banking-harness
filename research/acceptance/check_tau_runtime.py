"""Exercise the pinned text runner on a synthetic museum with a local provider fixture."""
from collections import Counter
import json
import os
import pwd
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import actor_meter
import protocol_two
import runner
import selector_bridge as bridge
import selector_run
import support_meter
import transport


DOMAIN = "synthetic_museum"
QUESTION = "What color is the museum entrance?"
FACT = "The museum entrance is purple."
DOCS = [dict(title="Museum", text=FACT)]
POLICY = "## Museum\n\n" + FACT
ASSERTION = "The reply identifies purple as the entrance color."


def exercise(root):
    from tau2.data_model.simulation import TextRunConfig
    from tau2.data_model.tasks import Task, EvaluationCriteria, UserScenario, RewardType
    from tau2.environment.environment import Environment
    from tau2.environment.toolkit import ToolKitBase, is_tool
    from tau2.metrics import agent_metrics
    from tau2.registry import registry
    from tau2.runner import batch, simulation, run_domain
    from tau2.user import user_simulator
    from tau2.utils import llm_utils
    from tau2.utils.utils import DATA_DIR
    from pydantic import BaseModel

    if DATA_DIR.resolve() != root:
        raise ValueError("Unexpected data directory")

    class Museum(BaseModel):
        open: bool = True

    class Visitor(ToolKitBase):
        @is_tool()
        def read_ticket(self) -> str:
            """Read the museum ticket."""
            return "Museum pass" + (" gallery" * 100000 if deterministic else "")

    def environment(**kwargs):
        return Environment(DOMAIN, POLICY, tools=ToolKitBase(Museum()), user_tools=Visitor(Museum()))

    deterministic = "--deterministic" in sys.argv
    criteria = dict(communicate_info=["purple"],reward_basis=[RewardType.COMMUNICATE]) if deterministic else dict(
        nl_assertions=[ASSERTION],reward_basis=[RewardType.NL_ASSERTION])
    task = Task(id="museum-door", user_scenario=UserScenario(instructions=QUESTION),
                evaluation_criteria=EvaluationCriteria(actions=[], **criteria))
    registry.register_domain(environment, DOMAIN)
    registry.register_tasks(lambda task_split_name=None: [task], DOMAIN)
    profile = selector_run.profile(500000, 500000, 500000, generation=8)
    limited = "--limit" in sys.argv
    turns = "--turns" in sys.argv
    abstain = "--abstain" in sys.argv or turns
    options = dict(profile["options"], domain=DOMAIN)
    if limited:
        options["max_steps"] = 4
    config = TextRunConfig(**options, save_to="synthetic")
    account = actor_meter.openrouter.cumulative
    roles = Counter()
    seeds = set()

    def fetch(path, body):
        request = json.loads(body)
        account.authorize()
        account.capture(f"gen-{sum(roles.values()) + 1}")
        model = request["model"]
        usage = dict(cost=0.0000025, input_tokens=10, output_tokens=3)
        meta = dict(attempt=1, requested=model, is_byok=False, endpoints=dict(available=[
            dict(selected=True, model=model, provider="OpenAI")]))
        response = dict(status="completed", model=model, usage=usage, openrouter_metadata=meta)
        if path == "/chat/completions":
            roles["simulator"] += 1
            seeds.add(request["seed"])
            usage.update(prompt_tokens=10, completion_tokens=3)
            phase = (roles["simulator"] - 1) % (6 if turns else 2 if limited else 3) + 1
            message = dict(role="assistant", content=user_simulator.STOP if phase == (6 if turns else 3) else QUESTION)
            if phase == 1:
                assert request["tools"][0]["function"]["name"] == "read_ticket"
                call = dict(type="function", id="ticket", function=dict(name="read_ticket", arguments="{}"))
                message.update(content="I will check my ticket." if deterministic else None, tool_calls=[call])
            if phase == 2:
                assert "Museum pass" in request["messages"][-1]["content"]
                if deterministic:
                    assert request["messages"][-2]["content"] == "I will check my ticket."
                    assert 800000 < len(body) <= 4 << 20
            response["choices"] = [dict(index=0, finish_reason="tool_calls" if phase == 1 else "stop", message=message)]
        elif path == "/responses":
            if model == profile["actor_meter"]["models"][0]["id"]:
                roles["actor"] += 1
                assert FACT in request["input"][-1]["output"]
                text = "invalid fixture" if abstain else json.dumps({"ids": ["doc-1"]})
            else:
                roles["grader"] += 1
                assert ("unresolved" if abstain else FACT + " [doc-1]") in request["input"][-1]["content"]
                text = json.dumps(dict(results=[dict(expectedOutcome=ASSERTION, metExpectation=not abstain,
                                                     reasoning="No color." if abstain else "The reply says purple.")]))
            response["output"] = [dict(type="message", role="assistant", content=[dict(type="output_text", text=text)])]
            if turns and model == profile["actor_meter"]["models"][0]["id"]:
                item = response["output"][0]
                stage = roles["actor"] % 4
                if stage == 2:
                    item["content"] = [dict(type="refusal",refusal="No answer")]
                elif stage == 3:
                    item["content"][0]["text"] = ""
                elif stage == 0:
                    response["output"].insert(0,dict(item,phase="commentary"))
        else:
            raise ValueError("Unexpected endpoint")
        return json.dumps(response).encode()

    def snapshot(cards):
        return [{k: c[k] for k in ("id", "canonical_slug", "tag", "rates", "provider")} for c in cards]

    folder = root / "meters"
    fingerprint = "a" * 64
    with patch.object(account, "ACCOUNT", root / "account.sqlite"), patch.object(
            actor_meter.openrouter, "fetch", fetch), patch.object(actor_meter.openrouter, "snapshot", snapshot):
        account.initialize(0, 0, 2_000_000, "b" * 64)
        with bridge.session(folder, fingerprint, profile["actor_meter"], DOCS, bridge.freeze(DOCS, POLICY)) as actor:
            bridge.register(actor)
            meter = support_meter.Meter(folder, fingerprint, profile["support_meter"])
            with transport.session(batch, simulation, user_simulator, llm_utils, actor, meter, config, [task.id]) as binding:
                results = run_domain(config)
        report = runner.native_report([task.id], results, agent_metrics)
        costs = binding.report(results.simulations)
        assert all(c["abstained"] is abstain for row in actor.db.results().values() for c in row["calls"])
        assert report["passed_trials"] == (0 if limited or abstain else 4)
        assert report["pass_4"] == (0 if limited or abstain else 1)
        assert costs["local_zero_trials"] == (4 if limited else 0)
        expected = dict(simulator=8, actor=4, grader=0) if limited else dict(simulator=12, actor=4, grader=4)
        if turns:
            expected = dict(simulator=24,actor=16,grader=4)
        if deterministic:
            expected["grader"] = 0
            assert costs["deterministic_trials"] == 4
        assert seeds == set(selector_run.seeds(options["seed"]))
        assert len(seeds) == 4 and roles == Counter(expected)
        assert costs["roles_microusd"] == {k: v * 3 for k, v in expected.items()}
        total = sum(expected.values()) * 3
        assert 2_000_000 - account.available() == costs["total_microusd"] == total
        slots = []
        for item in results.simulations:
            task_id, seed, index, outcome = binding.slots[item.id]
            slots.append((index, task_id, item.trial, seed, item.id, outcome))
        (folder/"slots.json").write_bytes(json.dumps(sorted(slots)).encode())
        proofs = []
        with account._account() as db:
            for role, file in actor_meter.LEDGERS.items():
                key = actor_meter.ledger_fingerprint(fingerprint, role)
                proof, _ = actor_meter.receipts._snapshot(folder/file, key, db)
                proofs.append(proof)
        with patch.object(actor_meter, "verify_receipts", side_effect=proofs):
            assert len(runner.confirm_receipts(folder, fingerprint, costs, 4)) == 2
        print(json.dumps(dict(synthetic=True, trials=4, calls=roles, fixture_microusd=total)))


if __name__ == "__main__":
    def local_only(event, args):
        if event == "socket.connect" and isinstance(args[1], tuple) and args[1][0] not in ("127.0.0.1", "::1"):
            raise RuntimeError("Unexpected external connection")
    sys.addaudithook(local_only)
    upstream = Path(sys.argv[1]).resolve(strict=True)
    protocol_two.checkout(upstream, runner.PIN)
    if (upstream / ".env").exists():
        raise ValueError("Use a clean upstream checkout")
    os.chdir(upstream)
    os.environ.setdefault("GOMODCACHE", str(Path(pwd.getpwuid(os.getuid()).pw_dir) / "go/pkg/mod"))
    os.environ.setdefault("GOCACHE", str(Path.home() / "gocache"))
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        os.environ["TAU2_DATA_DIR"] = str(root)
        guidelines = root / "tau2/user_simulator"
        guidelines.mkdir(parents=True)
        for name in ("simulation_guidelines.md", "simulation_guidelines_tools.md"):
            (guidelines / name).write_text("Ask one question. Stop after the answer.")
        exercise(root)
