"""Shared development data, prompt and grades for comparison and GEPA."""
import json
import os
import re
import subprocess
import tempfile
import unicodedata
from contextlib import contextmanager, nullcontext
from pathlib import Path

import grounding
from models import CONFIG, SETTINGS

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PLATA = HERE.parent / "retrieval/plata.json"
EARNED_FAILURES = {"tool_limit", "iteration_limit", "invalid_tool"}
DATA = HERE / "datasets"
PROMPT = HERE / "prompts/instruction.txt"
INPUTS = [CONFIG, PROMPT, PLATA, DATA / "corpora.json", DATA / "plata_dev.json",
          *(HERE / f"{name}.py" for name in ("plata", "grounding", "local", "models", "bridge"))]


def instruction():
    return PROMPT.read_text(encoding="utf-8").strip().format(search_limit=SETTINGS["search_limit"])


def read(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def corpus(split: str, destination: Path) -> Path:
    if split in ("nu_gate", "blind_gate"):
        import sealed
        docs = sealed.rows(split, "docs")
        if split == "blind_gate":
            destination.write_text(json.dumps(docs, ensure_ascii=False), encoding="utf-8")
            return destination
    else:
        docs = read(PLATA)
    manifest = read("corpora.json")
    keys = manifest["plata_train"] + manifest["plata_dev"] if split == "pilot" else manifest[split]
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


_STRESS = str.maketrans({"a": "[aá]", "e": "[eé]", "i": "[ií]", "o": "[oó]", "u": "[uú]"})


def _stem(pattern):
    # An attached pronoun can move the written stress into a literal verb stem.
    # Leave regexes, accented words and short terms untouched.
    if not re.fullmatch(r"[a-z]{4,}", pattern):
        return pattern
    variants = pattern.translate(_STRESS)
    return rf"(?:{pattern}|\b{variants}(?=\w*(?:l[ao]s?|me|te|nos)\b))"


def score(case, result):
    answer = unicodedata.normalize("NFC", result["answer"])
    required = [_stem(p) for p in case["required"]]
    grade = original_score(dict(case, required=required), dict(result, answer=answer))
    valid = grounding.check(result["answer"], case["relevant"], result.get("searches"))
    # Review the whole clause because the denied action may precede the predicate.
    denial = r"(?<!si )\b(?:(?:no|nunca)\s+(?:(?:se|l[oa]s?|te|me|nos)\s+){0,2}(?:pued\w*|podr\w*|es posible|permit\w*)|es imposible)\b"
    clauses = re.split(r"[.;!?\n]", re.sub(r"\[[^\[\]]+\]", " ", answer))
    if valid and grade["passed"] and any(
            re.search(denial, clause, re.I) and any(re.search(p, clause, re.I) for p in required)
            for clause in clauses):
        grade.update(passed=False, score=0.0, needs_review=True, feedback="Possible negated capability")
    if not valid:
        grade.update(passed=False, citations=False, score=0.0)
        if not result.get("stop"):
            grade["feedback"] = ("Raw tool payload" if grounding.raw(answer)
                                 else "Search once and cite exact retrieved IDs in brackets")
    return grade


def preflight(dataset=DATA / "plata_dev.json", *, split="pilot"):
    """Check the fixed BM25 query policy without inference or model downloads."""
    with tempfile.TemporaryDirectory() as tmp:
        path = corpus(split, Path(tmp) / "corpus.json")
        check_retrieval(path, dataset)


def check_retrieval(path, dataset):
    subprocess.run(["go", "run", "-mod=readonly", HERE / "replay.go", path,
                    str(SETTINGS["search_limit"]), dataset], cwd=ROOT / "core",
                   check=True, capture_output=True, timeout=90,
                   env={k: v for k, v in os.environ.items() if k not in ("OPENAI_API_KEY", "OPENROUTER_API_KEY")})


@contextmanager
def model_worker(size, prompt, meter=None, *, split="pilot"):
    import local
    import models

    with tempfile.TemporaryDirectory() as tmp:
        path = corpus(split, Path(tmp) / "corpus.json")
        server = nullcontext((None, size)) if meter else models.server(size)
        options = {"meter": meter} if meter else {}
        with server as spec, local.agent(ROOT, *spec, path, prompt, **options) as ask:
            def evaluate(case, seed):
                result = ask(case["query"])
                grade = score(case, result)
                stop = result["stop"]
                status = "pass" if grade["passed"] else "fail"
                if grade.get("needs_review"):
                    status = "invalid"
                if stop and stop not in EARNED_FAILURES:
                    status = "outage"
                return dict(result=result, grade=grade, status=status,
                            latency_ms=result["latency_ms"], cost=None)

            yield evaluate
