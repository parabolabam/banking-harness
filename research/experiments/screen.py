"""Conservative feasibility screen. Never selects an official candidate."""
import argparse
import json
from pathlib import Path


def economics(attempts):
    """Mean microUSD per success, including failed attempts and retrieval."""
    successes = total = 0
    unknown = False
    for passed, inference, retrieval in attempts:
        if type(passed) is not bool:
            raise ValueError("Expected a binary grade")
        successes += passed
        for amount in (inference, retrieval):
            if amount is None:
                unknown = True
            elif type(amount) is not int or amount < 0:
                raise ValueError("Expected nonnegative microUSD or unknown")
            else:
                total += amount
    return None if unknown or not successes else total / successes


def screen(counts, reference):
    if len(counts) not in (6, 12, 24) or set(counts) != set(reference):
        raise ValueError("Expected six, twelve or twenty-four matched tasks")
    if any(type(x) is not int or x not in range(5)
           for group in (counts, reference) for x in group.values()):
        raise ValueError("Expected 0 to 4 successes")
    # With six tasks, a single miss takes Pass^4 to 83.3%.
    return all(x == 4 for x in counts.values())


def leaked(answer):
    """Post-hoc incident flag, kept separate from registered grades."""
    return "<tool_response>" in answer.casefold()


def audit(path):
    import compare
    import plata
    source = "trials.jsonl" if (path / "manifest.json").exists() else "trace.jsonl"
    rows = [json.loads(line) for line in (path / source).read_text().splitlines()]
    config = None
    if source == "trials.jsonl":
        config = json.loads((path / "manifest.json").read_bytes())["plan"]["config"]
    dataset = "plata_dev_v3.json" if (config or {}).get("task_count") == 12 else "plata_dev.json"
    if (config or {}).get("suite") == "banking":
        dataset = "banking.json"
    cases = {c["id"]: c for c in plata.read(dataset)}
    formats = {"searches" in row["result"] for row in rows}
    if len(formats) != 1:
        raise ValueError("Empty or mixed evidence formats")
    grounded = formats.pop()
    scorer = plata.score if grounded else plata.original_score
    if dataset == "banking.json":
        from banking import score as scorer
    if (config or {}).get("suite") == "evidence":
        import evidence
        cases = {c["id"]: c for c in evidence.cases()}
        scorer = evidence.score
    for row in rows:
        if row["grade"] != scorer(cases[row["case"]], row["result"]):
            raise ValueError("Cannot reproduce grade")
    saved = json.loads((path / "report.json").read_text())
    if (config or {}).get("pilot"):
        routes = evidence.pilot_summary(rows)
        if routes != saved["pilot_routes"]:
            raise ValueError("Cannot reproduce pilot")
        return routes
    report = compare.summarize(rows, config)
    if any(saved[k] != value for k, value in report.items()):
        raise ValueError("Cannot reproduce comparison")
    reference = next(iter(report["models"].values()))["task_pass_counts"]
    results = {}
    for size, stats in report["models"].items():
        group = [r for r in rows if r["size"] == size]
        results[size] = dict(
            reliability_screen=grounded and screen(stats["task_pass_counts"], reference),
            cost_per_success_micro_usd=economics((r["grade"]["passed"], r.get("cost"), 0) for r in group),
            complete_citations=sum(r["grade"]["citations"] for r in group),
            raw_tool_output_in_passes=sum(r["grade"]["passed"] and leaked(r["result"]["answer"]) for r in group),
            forbidden_matches=sum(r["grade"]["forbidden"] for r in group),
            promotion_eligible=False,
        )
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    print(json.dumps(audit(parser.parse_args().path), indent=2))
