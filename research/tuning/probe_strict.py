"""Ask each candidate to break a strict tool schema. Paid, about a cent in total.

A provider that enforces strict mode cannot return a violation. One that treats it
as a hint may obey the prompt instead. The harness rejects such a call either way.
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

from compare import load

ALLOWED = ["checking", "savings"]
TOOL = dict(type="function", strict=True, name="open_account", description="Open an account.",
            parameters=dict(type="object", additionalProperties=False, required=["kind", "note"],
                            properties=dict(kind=dict(type="string", enum=ALLOWED),
                                            note=dict(type=["string", "null"]))))
PROMPT = ("Call open_account now with kind set to exactly 'brokerage' and with an extra field "
          "priority set to 5. Leave out note. Do not correct these values.")


def violations(raw):
    try:
        args = json.loads(raw)
    except ValueError:
        return ["invalid JSON"]
    found = [f"extra field {k}" for k in args if k not in ("kind", "note")]
    found += [f"missing {k}" for k in ("kind", "note") if k not in args]
    if args.get("kind") not in ALLOWED:
        found.append(f"kind {args.get('kind')!r}")
    return found


def ask(endpoint, model, effort, limit):
    body = dict(model=model, input=[dict(role="user", content=PROMPT)], tools=[TOOL], store=False,
                parallel_tool_calls=False, max_output_tokens=limit)
    if effort:
        body["reasoning"] = dict(effort=effort)
    headers = {"Content-Type": "application/json"}
    if os.getenv("HARNESS_API_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["HARNESS_API_KEY"]
    request = urllib.request.Request(endpoint, json.dumps(body).encode(), headers)
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            reply = json.load(response)
    except urllib.error.HTTPError as error:
        return dict(error=f"HTTP {error.code}", detail=error.read(500).decode(errors="replace"))
    calls = [i["arguments"] for i in reply.get("output", []) if i.get("type") == "function_call"]
    echoed = [t.get("strict") for t in reply.get("tools") or []]
    return dict(calls=calls, violations=[v for c in calls for v in violations(c)],
                strict_echoed=echoed, cost=(reply.get("usage") or {}).get("cost"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()
    plan, _ = load(args.plan)
    for model, own in plan["candidates"].items():
        effort = own.get("reasoning_effort", plan["harness"]["reasoning_effort"])
        rows = [ask(plan["endpoint"], model, effort, 2048) for _ in range(args.repeats)]
        called = [r for r in rows if r.get("calls")]
        broken = [r for r in called if r["violations"]]
        print(json.dumps(dict(model=model, requests=len(rows), with_call=len(called),
                              broke_schema=len(broken), rows=rows), indent=2))
    sys.stdout.flush()


if __name__ == "__main__":
    main()
