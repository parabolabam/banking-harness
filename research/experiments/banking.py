"""Two-turn synthetic knowledge trials. No customer data or mutation tools."""
from contextlib import contextmanager
import json
from pathlib import Path
import re
import tempfile
import unicodedata

import grounding
import local
import plata

DOCS = plata.DATA / "banking_docs.json"
PROMPT = plata.HERE / "prompts/banking.txt"


def instruction():
    """Apply the Responses envelope to the independently reviewed answer policy."""
    return (PROMPT.read_text().strip() + "\nUse native tool calls. After receiving the search results, "
            "put the specified answer and citations in the required JSON message field.")


def preflight(cases=None, docs=DOCS):
    probes = []
    for case in (plata.read("banking.json") if cases is None else cases):
        for i, (topic, (_, refs)) in enumerate(zip(case["topics"], case["expected"], strict=True)):
            probes.append(dict(id=f"{case['id']}-{i}", query=topic, relevant=refs))
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "probes.json"
        path.write_text(json.dumps(probes))
        plata.check_retrieval(docs, path)


def score(case, result):
    turns = result["turns"]
    checks = []
    for turn, (value, refs) in zip(turns, case["expected"]):
        text = turn["answer"]
        cited = grounding.check(text, refs, turn["searches"])
        answer = re.sub(r"\[[\w-]+\]", " ", text).strip().rstrip(".").casefold()
        matches = unicodedata.normalize("NFC", answer) == unicodedata.normalize("NFC", value.casefold())
        checks.append((cited, cited and not turn["stop"] and matches))
    complete = len(checks) == len(turns) == len(case["expected"]) == 2
    passed = complete and all(ok for _, ok in checks)
    return dict(passed=passed, score=float(passed), citations=complete and all(c for c, _ in checks),
                forbidden=any(grounding.raw(t["answer"]) for t in turns),
                turn_passes=[ok for _, ok in checks])


@contextmanager
def model_worker(model, prompt, meter, docs=DOCS, scorer=score):
    with local.agent(plata.ROOT, None, model, docs, prompt, meter=meter) as ask:
        def evaluate(case, seed):
            turns = [ask(case["query"])]
            if not turns[0]["stop"]:
                turns.append(ask(case["followup"], followup=True))
            stop = turns[-1]["stop"]
            result = dict(turns=turns, stop=stop, answer="\n".join(t["answer"] for t in turns),
                          searches=[t["searches"] for t in turns],
                          latency_ms=sum(t["latency_ms"] for t in turns))
            for key in ("input_tokens", "output_tokens"):
                values = [t[key] for t in turns]
                result[key] = None if None in values else sum(values)
            grade = scorer(case, result)
            status = "pass" if grade["passed"] else "fail"
            if stop and stop not in plata.EARNED_FAILURES:
                status = "outage"
            return dict(result=result, grade=grade, status=status, latency_ms=result["latency_ms"], cost=None)
        yield evaluate
