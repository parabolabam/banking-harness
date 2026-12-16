"""One private account for all real transports. All amounts use microUSD."""
from contextlib import closing, contextmanager
from contextvars import ContextVar
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3

import ledger

CAP = 25_000_000
ACCOUNT = Path.home() / ".banking-harness" / "account.sqlite"
_current = ContextVar("request", default=None)


def initialize(settled, held, credit, proof):
    """Require the digest of a separate, independently reconciled account statement."""
    for amount in (settled, held, credit):
        ledger._amount(amount)
    if not credit or settled + held > CAP or not re.fullmatch("[0-9a-f]{64}", proof):
        raise ValueError("Invalid account statement")
    ACCOUNT.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.close(os.open(ACCOUNT, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    with closing(sqlite3.connect(ACCOUNT)) as db, db:
        db.execute("CREATE TABLE initial(settled INTEGER, held INTEGER, credit INTEGER, proof TEXT)")
        db.execute("INSERT INTO initial VALUES(?,?,?,?)", (settled, held, credit, proof))
        db.execute("CREATE TABLE generations(token TEXT PRIMARY KEY, identifier TEXT UNIQUE NOT NULL)")
        db.execute("""CREATE TABLE results(fingerprint TEXT, trial TEXT, token TEXT UNIQUE,
                    digest TEXT NOT NULL, PRIMARY KEY(fingerprint,trial))""")
        db.execute("CREATE TABLE attestations(fingerprint TEXT PRIMARY KEY, digest TEXT NOT NULL)")
        db.execute("CREATE TABLE plans(fingerprint TEXT PRIMARY KEY, path TEXT UNIQUE, spec TEXT)")
        db.execute("""CREATE TABLE charges(token TEXT PRIMARY KEY, fingerprint TEXT,
                    trial TEXT, role TEXT, amount INTEGER, actual INTEGER)""")


@contextmanager
def _account():
    if not ACCOUNT.is_file() or ACCOUNT.is_symlink() or ACCOUNT.stat().st_mode & 0o077:
        raise ledger.BudgetPause("Private reconciled account required")
    with closing(sqlite3.connect(ACCOUNT.as_uri() + "?mode=rw", uri=True, timeout=10)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        yield db


def _available(db):
    (settled, held, credit, proof), = db.execute("SELECT * FROM initial")
    if not re.fullmatch("[0-9a-f]{64}", proof):
        raise ledger.BudgetPause("Account statement missing")
    used, = db.execute("SELECT coalesce(sum(coalesce(actual,amount)),0) FROM charges").fetchone()
    return min(ledger._amount(credit), CAP - ledger._amount(settled) - ledger._amount(held)) - used


def available():
    with _account() as db:
        return _available(db)


def _identity(local):
    return json.loads(local._run)[0], str(Path(local._path).resolve()), local._run


def preflight(local, required=1):
    """Bind one fresh private ledger to one approved plan."""
    fingerprint, path, spec = _identity(local)
    if not re.fullmatch("[0-9a-f]{64}", fingerprint) or Path(path).is_relative_to(Path(__file__).resolve().parents[2]):
        raise ValueError("Expected a private plan")
    with local._transaction(write=True) as conn:
        with _account() as db:
            if _available(db) < max(1, ledger._amount(required)):
                raise ledger.BudgetPause("No available credit")
            saved = db.execute("SELECT * FROM plans WHERE fingerprint=? OR path=?", (fingerprint, path)).fetchall()
            if saved:
                if saved != [(fingerprint, path, spec)]:
                    raise ledger.BudgetPause("Plan identity changed")
                _history(db, conn, fingerprint, resume=True)
                local._shared_account = ACCOUNT
                return
            if conn.execute("SELECT 1 FROM calls LIMIT 1").fetchone():
                raise ledger.BudgetPause("Registration requires a fresh ledger")
            db.execute("INSERT INTO plans VALUES(?,?,?)", (fingerprint, path, spec))
            local._shared_account = ACCOUNT


def record_result(local, trial, token, result):
    """Pin the exact result before the local completion transaction commits."""
    if ACCOUNT != local._shared_account:
        raise ledger.BudgetPause("Account changed during the run")
    fingerprint, path, spec = _identity(local)
    with _account() as db:
        if db.execute("SELECT * FROM plans WHERE fingerprint=?", (fingerprint,)).fetchone() != (fingerprint, path, spec):
            raise ledger.BudgetPause("Unknown result ledger")
        db.execute("INSERT INTO results VALUES(?,?,?,?)",
                   (fingerprint, trial, token, hashlib.sha256(result.encode()).hexdigest()))


def _history(db, conn, fingerprint, *, resume=False):
    columns = "token,trial,role,amount,actual"
    local = {row[0]: tuple(row[1:]) for row in conn.execute(
        f"SELECT {columns} FROM calls WHERE amount>0")}
    central = {row[0]: row[1:] for row in db.execute(
        f"SELECT {columns} FROM charges WHERE fingerprint=?", (fingerprint,))}
    for token, charge in central.items():
        # Another worker can settle locally just before the account settlement.
        saved = local.get(token)
        if (not saved or saved[:3] != charge[:3]
                or charge[3] is not None and saved[3] != charge[3]
                or resume and charge[3] is None):
            raise ledger.BudgetPause("Missing, changed or interrupted charge")
    if any(token not in central and (resume or row[3] is not None) for token, row in local.items()):
        raise ledger.BudgetPause("Unregistered charge")


def authorize():
    """Reserve before network I/O. A second send requires another local token."""
    request = _current.get()
    if request is None or request["sent"]:
        raise ledger.BudgetPause("Missing or reused request reservation")
    local, token = request["local"], request["token"]
    identity = _identity(local)
    with local._transaction(write=True) as conn:
        row = conn.execute("SELECT trial,role,amount FROM calls WHERE token=? AND actual IS NULL",
                           (token,)).fetchone()
        if not row or row["amount"] <= 0:
            raise ledger.BudgetPause("Missing local reservation")
        with _account() as db:
            if db.execute("SELECT * FROM plans WHERE fingerprint=?", identity[:1]).fetchone() != identity:
                raise ledger.BudgetPause("Unregistered plan")
            _history(db, conn, identity[0])
            if row["amount"] > _available(db) or db.execute(
                    "SELECT 1 FROM charges WHERE token=?", (token,)).fetchone():
                raise ledger.BudgetPause("Cumulative limit or prior request")
            db.execute("INSERT INTO charges VALUES(?,?,?,?,?,NULL)", (token, identity[0], *row))
    request["sent"] = True


def capture(identifier):
    """Keep the provider ID in the private account, outside the trial reports."""
    request = _current.get()
    if not request or not request["sent"]:
        raise ledger.BudgetPause("No active charge")
    if not isinstance(identifier, str) or not re.fullmatch("gen-[A-Za-z0-9_-]{1,252}", identifier):
        raise ValueError("Missing generation identifier")
    try:
        with _account() as db:
            db.execute("INSERT INTO generations VALUES(?,?)", (request["token"], identifier))
    except sqlite3.IntegrityError:
        raise ValueError("Repeated provider generation") from None


def dispatch(local, token, exchange, body):
    request = dict(local=local, token=token, sent=False)
    previous = _current.set(request)
    try:
        data, call = exchange(body)
    finally:
        _current.reset(previous)
    actual = call["cost_microusd"]
    local.settle(token, actual)
    # Test doubles skip the HTTP boundary and never access the private account.
    if request["sent"]:
        with _account() as db:
            if db.execute("UPDATE charges SET actual=? WHERE token=? AND actual IS NULL AND amount>=?",
                          (actual, token, actual)).rowcount != 1:
                raise ledger.BudgetPause("Check cumulative settlement")
    return data, call
