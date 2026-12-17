"""Check exact source text before the mandatory independent semantic reviews."""
import json
import re

import knowledge_sources
import plata


def _exact(case, result, docs):
    searches = result["searches"]
    limits = result["search_limits"]
    required = case["relevant"]
    selection = result["selection"]
    answer = result["answer"]
    if (not isinstance(searches, list) or len(searches) != 1
            or not isinstance(limits, list) or limits != [knowledge_sources.DEPTH]
            or type(limits[0]) is not int or not isinstance(selection, str)
            or not isinstance(answer, str) or not isinstance(required, list) or not required
            or len(set(required)) != len(required)):
        return False
    observed = searches[0]
    if not isinstance(observed, list) or not 0 < len(observed) <= knowledge_sources.DEPTH:
        return False
    passages = []
    for key in observed:
        doc = docs[key]
        if (not isinstance(key, str) or not key or doc["id"] != key
                or not isinstance(doc["text"], str) or not doc["text"].strip()):
            return False
        passages.append(doc)
    if knowledge_sources.render(selection, passages) != answer:
        return False
    # The renderer validates the selector. A citation inside a passage cannot replace a selection.
    selected = json.loads(selection)["ids"]
    citations = re.findall(r"\[([^\[\]]+)\]", answer)
    return (answer.count("[") == answer.count("]") == len(selected)
            and citations == selected and set(selected) == set(required))


def score(case, result, docs):
    """Return an initial grade only. Both judges must approve every initial pass."""
    try:
        exact = _exact(case, result, docs)
    except (KeyError, TypeError, ValueError, RecursionError):
        exact = False
    if not exact:
        return dict(passed=False, score=0.0, coverage=0.0, citations=False, forbidden=False,
                    source_denial=False, feedback="The answer does not match the required observed evidence.")

    grade = plata.score(case, result)
    # The legacy denial flag requires full coverage, valid citations and no stop or contradiction.
    if grade.get("needs_review") is True and grade["feedback"] == "Possible negated capability":
        grade.pop("needs_review")
        return dict(grade, passed=True, score=1.0, source_denial=True,
                    feedback="The cited source contains a denial. Both judges must verify the answer.")
    return dict(grade, source_denial=False)
