"""Frozen native-tool comparison. No access to official evaluation tasks."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess

import finance
from ledger import BudgetPause, Ledger
import native_finance as n
import openrouter
import paid


class Meter(openrouter.Meter):
    """Enforce the exact native catalog, prompt and customer script before spending."""
    def _send(self, request):
        tools = [dict(type="function", strict=False, **{k:v for k,v in t.items() if k != "mutating"})
                 for t in n.TOOLS]
        users = [item for item in request["input"] if item.get("role") == "user"]
        script = [dict(role="user", content=s) for s in self.query]
        if (request["model"] != self.model["id"] or request["instructions"] != n.PROMPT
                or request["tools"] != tools or not users or request["input"][0] != script[0]
                or users != script[:len(users)] or len(self.calls) >= 14):
            raise ValueError("Unexpected native request")
        request.update(store=False, service_tier="default", reasoning={"effort": self.model["effort"]},
                       max_output_tokens=self.maximum)
        self.prepare(request)
        body = json.dumps(request, ensure_ascii=False, allow_nan=False).encode()
        if len(body) > paid.INPUT_BOUND // 2:
            raise BudgetPause("Input bound")
        token = self.db.reserve(self.key, "agent", paid.reservation(self.model, self.maximum))
        data, call = self.exchange(body)
        self.db.settle(token, call["cost_microusd"])
        self.calls.append(call)
        return data


def plan(variant=None, remaining=False):
    config = openrouter.settings()
    names = ["openai/gpt-6-luna@high:openai", "anthropic/claude-haiku-5.5@low:anthropic"]
    if variant is not None:
        if variant not in names:
            raise ValueError("Unknown route")
        names = [variant]
    cards = paid.variants(config)
    config["models"] = [cards[k] for k in names]
    cap = min(config["limits"]["total"], 100000 if variant else 500000)
    config["limits"].update(total=cap, trial=min(config["limits"]["trial"], 100000), roles={"agent":cap})
    cases = finance.cases()[4:] if remaining else finance.cases()[:4]
    schedule = [dict(variant=v, case=c["id"], rep=i, key=f'{v}/{c["id"]}/{i}')
                for i in range(1,5) for c in cases for v in names]
    here = Path(__file__).resolve().parent
    files = [here / name for name in ("native_run.py", "native_finance.py", "finance.py",
             "simserver.go", "dialogue.py", "bridge.py", "openrouter.py", "paid.py", "ledger.py")]
    files += sorted((n.ROOT / "core").rglob("*.go"))
    files += [n.ROOT / "core/go.mod", n.ROOT / "core/go.sum", n.ROOT / "protocols/harness/v1/agent.proto"]
    sources = {str(f.relative_to(n.ROOT)): sha256(f.read_bytes()).hexdigest() for f in files}
    result = dict(config=config, cases=cases, schedule=schedule, sources=sources, tools=n.TOOLS, prompt=n.PROMPT)
    result["fingerprint"] = sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
    return result


def report(frozen, db):
    rows = db.results()
    budget = db.summary()
    schedule = {t["key"]:t for t in frozen["schedule"]}
    if (budget["pending"] or sum(r["cost"] for r in rows.values()) != budget["spent"]
            or set(rows) - set(schedule)):
        raise BudgetPause("Unsettled or incomplete charges")
    cfg = frozen["config"]
    for key, r in rows.items():
        model = paid.variants(cfg)[r["variant"]]
        costs = [openrouter.billed(model, call, cfg["max_output_tokens"]) for call in r["calls"]]
        if (not costs or sum(costs) != r["cost"] or r["cost"] != db.trial_spend(key)
                or any(r[k] != v for k,v in schedule[key].items())
                or (r["status"] == "pass" and not all(r["diagnostic"]["checks"].values()))):
            raise ValueError("Trial verification failed")
    return dict(fingerprint=frozen["fingerprint"], planned=len(schedule), completed=len(rows),
                calls=sum(len(r["calls"]) for r in rows.values()), budget=budget,
                routes=n.summary(list(rows.values())))


def execute(frozen, folder, approval, limit):
    if approval != frozen["fingerprint"] or limit < 1:
        raise ValueError("Review the plan")
    cfg = frozen["config"]
    folder.mkdir(mode=0o700, exist_ok=True, parents=True)
    db = Ledger(folder / "ledger.sqlite", approval, cfg["limits"])
    report(frozen, db)
    (folder / "plan.json").write_text(json.dumps(frozen, indent=2))
    completed = db.results()
    pending = [t for t in frozen["schedule"] if t["key"] not in completed][:limit]
    meter = Meter(db, cfg)
    if pending:
        openrouter.check_prices(cfg["models"])
    cases = {c["id"]:c for c in frozen["cases"]}
    from contextlib import ExitStack
    with ExitStack() as stack:
        workers = {}
        for t in pending:
            variant, key, c = t["variant"], t["key"], cases[t["case"]]
            if variant not in workers:
                workers[variant] = stack.enter_context(n.worker(frozen["cases"],
                    lambda body: json.loads(meter(body)), meter.models[variant]["id"]))
            row = meter.run(key, variant, n.messages(c), lambda: workers[variant](c, t["rep"]))
            row.update(t)
            db.finish(db.reserve(key, "agent", 0), 0, row)
            print(key, row["status"], row["cost"], flush=True)
            if row["status"] == "invalid":
                raise BudgetPause("Invalid fixture")
    return report(frozen, db)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--out", type=Path)
    cli.add_argument("--approve")
    cli.add_argument("--limit", type=int, default=1)
    cli.add_argument("--variant")
    cli.add_argument("--remaining", action="store_true", help="Only cases after the four-case pilot")
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    frozen = plan(args.variant, args.remaining)
    if not args.out:
        print(json.dumps(frozen, indent=2))
    elif args.out.resolve().is_relative_to(n.ROOT):
        cli.error("Use a private directory outside Git")
    elif args.verify:
        if frozen != json.loads((args.out / "plan.json").read_bytes()):
            cli.error("Plan mismatch")
        print(json.dumps(report(frozen, Ledger(args.out / "ledger.sqlite", frozen["fingerprint"],
                                               frozen["config"]["limits"])), indent=2))
    else:
        if subprocess.check_output(["git","status","--porcelain"], cwd=n.ROOT):
            cli.error("Use a clean checkout")
        print(json.dumps(execute(frozen, args.out, args.approve, args.limit), indent=2))
