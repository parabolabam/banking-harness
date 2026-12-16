"""Check private trial charges against independent provider metadata."""
import argparse
from collections import defaultdict
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3

import cumulative
from ledger import BudgetPause
import openrouter
import provider_receipts


def _snapshot(path, fingerprint, account):
    path = path.resolve(strict=True)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as local:
        local.execute("BEGIN")
        (spec,), = local.execute("SELECT spec FROM run WHERE id=1")
        if (json.loads(spec)[0] != fingerprint or account.execute(
                "SELECT * FROM plans WHERE fingerprint=?", (fingerprint,)).fetchall()
                != [(fingerprint, str(path), spec)]):
            raise ValueError("Unregistered ledger or plan")
        central = dict(account.execute("""
            SELECT c.token, g.identifier FROM charges c
            LEFT JOIN generations g ON c.token=g.token WHERE c.fingerprint=?""", (fingerprint,)))
        if not central or not all(central.values()):
            raise ValueError("Every charge requires a generation ID")
        try:
            cumulative._history(account, local, fingerprint, resume=True)
        except BudgetPause:
            raise ValueError("The account and ledger disagree") from None
        pending = defaultdict(list)
        pinned = {trial: (token, digest) for trial, token, digest in account.execute(
            "SELECT trial,token,digest FROM results WHERE fingerprint=?", (fingerprint,))}
        complete = set()
        calls = []
        digest = hashlib.sha256(spec.encode())
        for row in local.execute("SELECT token,trial,role,amount,actual,result,reason,reconciled_at FROM calls ORDER BY rowid"):
            token, trial, role, amount, actual, result, reason, stamp = row
            digest.update(json.dumps(row, allow_nan=False).encode())
            if (trial in complete or reason is not None or stamp is not None
                    or type(actual) is not int or type(amount) is not int or not 0 <= actual <= amount):
                raise ValueError("Invalid settlement")
            if result is None:
                if actual <= 0 or token not in central:
                    raise ValueError("Unconfirmed charge")
                pending[trial].append((central.pop(token), actual))
                continue
            if pinned.pop(trial, None) != (token, hashlib.sha256(result.encode()).hexdigest()):
                raise ValueError("The original trial result changed")
            data = json.loads(result, object_pairs_hook=openrouter.unique_object)
            charges = pending.pop(trial, [])
            if amount or not charges or data.get("cost") != sum(cost for _, cost in charges):
                raise ValueError("Inconsistent trial total")
            for (identifier, cost), call in zip(charges, data["calls"], strict=True):
                if type(call.get("cost_microusd")) is not int or call["cost_microusd"] != cost:
                    raise ValueError("Inconsistent call cost")
                digest.update(json.dumps(identifier).encode())
                calls.append((identifier, call))
            complete.add(trial)
        if central or pending or pinned or not calls:
            raise ValueError("Incomplete ledger")
        report = dict(calls=len(calls), spent_microusd=sum(c["cost_microusd"] for _, c in calls),
                      sha256=digest.hexdigest())
        return report, calls


def verify(path, fingerprint):
    """Require an exact match to the last successful independent check. No network."""
    with cumulative._account() as account:
        report, _ = _snapshot(path, fingerprint, account)
        saved = account.execute("SELECT digest FROM attestations WHERE fingerprint=?", (fingerprint,)).fetchone()
        if saved != (report["sha256"],):
            raise ValueError("Independent receipt check required")
        return report


def refresh(path, fingerprint):
    """Fetch metadata only. Do not hold a database lock across network calls."""
    with cumulative._account() as account:
        before, calls = _snapshot(path, fingerprint, account)
    for identifier, call in calls:
        provider_receipts.validate(identifier, call, provider_receipts.generation(identifier))
    with cumulative._account() as account:
        after, _ = _snapshot(path, fingerprint, account)
        if before != after:
            raise ValueError("Ledger changed during receipt check")
        account.execute("INSERT OR IGNORE INTO attestations VALUES(?,?)", (fingerprint, after["sha256"]))
        if account.execute("SELECT digest FROM attestations WHERE fingerprint=?", (fingerprint,)).fetchone() != (after["sha256"],):
            raise ValueError("The first receipt check has a different digest")
        return after


def review(folder):
    import knowledge_review
    saved = knowledge_review.load((folder / knowledge_review.RESULT).read_bytes())
    return verify(folder / knowledge_review.DATABASE, saved["fingerprint"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("ledger", type=Path)
    cli.add_argument("fingerprint")
    cli.add_argument("--fetch", action="store_true", help="Read the provider metadata for this ledger")
    args = cli.parse_args()
    action = refresh if args.fetch else verify
    print(json.dumps(action(args.ledger, args.fingerprint)))
