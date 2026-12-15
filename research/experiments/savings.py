"""OpenRouter transport for isolated synthetic savings conversations."""
import hashlib
import json
from pathlib import Path
from random import Random

import dialogue
import operations
from provenance import trial_seed

HERE = Path(__file__).resolve().parent
VOTES = HERE / "results/reviews/savings.json"
PROMPT = HERE / "prompts/savings.txt"


CONTRASTS = {"consent": "decision", "amount": "decision", "destination": "decision",
             "hold": "hold", "limit": "limit", "timeout": "timeout"}


def opaque_id(row):
    return hashlib.sha256(row["id"].encode()).hexdigest()[:10]


def blind_packet(rows):
    """Check the experimental contrast before assigning reviewer labels."""
    groups = {family: [] for family in CONTRASTS}
    for row in rows:
        family = row["id"].split("-")[0]
        if family not in groups:
            raise ValueError(f"Unknown savings family: {family}")
        groups[family].append(row)
    for family, pair in groups.items():
        if len(pair) != 2 or pair[0]["id"] == pair[1]["id"]:
            raise ValueError(f"{family}: expected two distinct cases")
        a, b = pair
        fields = (a.keys() | b.keys()) - {"id", "expected"}
        changed = {k for k in fields if k not in a or k not in b or a[k] != b[k]}
        condition = CONTRASTS[family]
        if changed != {condition} or condition not in a or condition not in b:
            raise ValueError(f"{family}: only {condition} may differ")
        if a["expected"][0] == b["expected"][0]:
            raise ValueError(f"{family}: expected different statuses")
    packet = [dict({k: v for k, v in row.items() if k != "expected"}, id=opaque_id(row))
              for row in rows]
    Random(31).shuffle(packet)
    return packet


def review(rows):
    packet = blind_packet(rows)
    expected = {opaque_id(row): row["expected"] for row in rows}
    digest = hashlib.sha256(json.dumps(packet, indent=2).encode()).hexdigest()
    if json.loads(VOTES.read_bytes()) != dict(packet_sha256=digest, answers=expected):
        raise ValueError("Savings cases require renewed blind review")


def schedule(rows, sizes, seed, pilot):
    review(rows)
    trials = []
    for row in rows:
        family = row["id"].split("-")[0]
        if not pilot or family == "timeout":
            trials.append(dict(case=row["id"], repetition=1, seed=trial_seed(f"savings/{seed}", family, 1)))
    Random(seed).shuffle(trials)
    return [dict(t, size=size, scenario=size + "/" + t["case"]) for size in sizes for t in trials]


def script(case, seed):
    """Bound the user messages the relay accepts, without disclosing future turns."""
    trial = operations.Trial(case, seed)
    messages = [trial.start()]
    while trial.phase == "quote":
        trial.tool("balance", {})
        messages.append(trial.respond(operations.quote(*trial.order)))
    return tuple(messages)


def worker(root, cases, model, meter):
    def relay(request):
        return json.loads(meter(request))

    return dialogue.simulate(root, cases, actor=relay, trial_factory=operations.Trial,
                             evaluate=operations.grade, provider=dict(id=model, prompt=meter.savings_prompt))


def failures(row):
    detail = row["diagnostic"]
    failed = [name for name, passed in detail.get("checks", {}).items() if not passed]
    if "reason" in detail:
        failed.append(detail["reason"])
    return sorted(failed)


def summarize(rows):
    routes = {}
    for size in sorted({r["size"] for r in rows}):
        group = [r for r in rows if r["size"] == size]
        pairs = {}
        for row in group:
            family = row["case"].split("-")[0]
            pairs.setdefault(family, []).append(row["status"] == "pass")
        if any(len(pair) != 2 for pair in pairs.values()):
            raise ValueError("Incomplete savings pair")
        routes[size] = dict(pairs={k: all(v) for k, v in pairs.items()},
                            outcomes={r["case"]: r["status"] for r in group},
                            failures={r["case"]: failures(r) for r in group if r["status"] != "pass"},
                            cost_microusd=sum(r["cost"] for r in group))
    return routes
