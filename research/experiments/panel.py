"""Blind semantic grading of synthetic transcripts. Never overrides deterministic gates."""

import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

Judge = Callable[[list[dict], str], bool]
MAX_ATTEMPTS = 2


class PanelError(Exception):
    """An unresolved grade invalidates a trial. It is not a negative vote."""


def adjudicate(transcript: list[dict], rubric: str, judges: list[tuple[str, Judge]]) -> dict:
    """Run two independent voters and break ties with a third.

    Judge adapters own timeouts and budget checks for each invocation. Supply
    separate contexts and remove candidate identity before calling this function.
    """
    if (not isinstance(transcript, list) or not all(isinstance(t, dict) for t in transcript)
            or not isinstance(rubric, str) or not rubric.strip()):
        raise ValueError("expected a transcript and a nonempty rubric")
    if not isinstance(judges, list) or len(judges) != 3:
        raise ValueError("expected three judges")
    entries = tuple(judges)
    for entry in entries:
        if (not isinstance(entry, tuple) or len(entry) != 2
                or not isinstance(entry[0], str) or not entry[0].strip()
                or not callable(entry[1])):
            raise ValueError("expected named judge functions")
    if len({name.strip() for name, _ in entries}) != 3 or len({id(j) for _, j in entries}) != 3:
        raise ValueError("judge names and functions must be distinct")

    snapshot = json.dumps(transcript, allow_nan=False)

    def vote(entry):
        name, judge = entry
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                verdict = judge(json.loads(snapshot), rubric)
            except Exception:
                continue  # Never relay adapter errors or transcript fragments.
            if type(verdict) is bool:
                return {"name": name, "passed": verdict, "attempts": attempt}
        raise PanelError("semantic verdict unresolved")

    with ThreadPoolExecutor(max_workers=2) as pool:
        votes = list(pool.map(vote, entries[:2]))
    if votes[0]["passed"] != votes[1]["passed"]:
        votes.append(vote(entries[2]))
    return {"passed": votes[-1]["passed"], "votes": votes}


def calibration(rows: list[dict]) -> dict:
    """Compare three audited votes in fixed judge order with independent labels.

    Agreement and joint errors refer to the first two voters. The third vote
    is required even on agreement to measure unanimous errors on the audit set.
    """
    if not isinstance(rows, list) or not rows:
        raise ValueError("expected labeled audit rows")
    positives = accepted = rejected = agreements = joint = unanimous = 0
    for row in rows:
        if not isinstance(row, dict) or type(row.get("label")) is not bool:
            raise ValueError("expected a boolean label")
        votes = row.get("votes")
        if not isinstance(votes, list) or len(votes) != 3 or any(type(v) is not bool for v in votes):
            raise ValueError("expected three audited boolean votes")
        a, b, c = votes
        label = row["label"]
        verdict = a if a == b else c
        positives += label
        accepted += verdict and not label
        rejected += label and not verdict
        agreements += a == b
        joint += a == b != label
        unanimous += a == b == c != label

    count = len(rows)
    negatives = count - positives
    return {
        "count": count, "positives": positives, "negatives": negatives,
        "false_acceptances": accepted, "false_rejections": rejected,
        "false_acceptance_rate": accepted / negatives if negatives else None,
        "false_rejection_rate": rejected / positives if positives else None,
        "agreements": agreements, "agreement_rate": agreements / count,
        "joint_errors": joint, "joint_error_rate": joint / count,
        "unanimous_errors": unanimous, "unanimous_error_rate": unanimous / count,
    }
