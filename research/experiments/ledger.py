"""Local experiment checkpoints. All amounts are integer microUSD."""

import json
import sqlite3
from contextlib import closing, contextmanager
from uuid import uuid4


class BudgetPause(Exception):
    """No call may be issued. Inspect the ledger before retrying."""


def _amount(value):
    if type(value) is not int or not 0 <= value < 2**63:
        raise ValueError("expected a nonnegative SQLite integer")
    return value


def _name(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("expected a nonempty string")
    return value


class Ledger:
    def __init__(self, path, fingerprint: str, limits: dict):
        if set(limits) != {"total", "trial", "roles", "concurrency"}:
            raise ValueError("expected total, trial, roles and concurrency limits")
        if not isinstance(limits["roles"], dict) or not limits["roles"]:
            raise ValueError("role budgets required")
        self._roles = {_name(k): _amount(v) for k, v in limits["roles"].items()}
        self._total = _amount(limits["total"])
        self._trial = _amount(limits["trial"])
        self._cap = _amount(limits["concurrency"])
        if not self._cap:
            raise ValueError("positive concurrency required")
        self._shared_account = None
        self._path = path
        self._run = json.dumps([_name(fingerprint), limits], sort_keys=True)
        with self._transaction(init=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS calls(
                token TEXT PRIMARY KEY, trial TEXT NOT NULL, role TEXT NOT NULL,
                amount INTEGER NOT NULL, actual INTEGER, result TEXT,
                reason TEXT, reconciled_at TEXT)""")
            db.execute("CREATE INDEX IF NOT EXISTS by_trial ON calls(trial)")

    @contextmanager
    def _transaction(self, *, write=False, init=False):
        with closing(sqlite3.connect(self._path, timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            # Take the write lock before reading budget or pending state.
            db.execute("BEGIN IMMEDIATE" if write or init else "BEGIN")
            if init:
                db.execute("CREATE TABLE IF NOT EXISTS run(id INTEGER PRIMARY KEY, spec TEXT)")
                db.execute("INSERT OR IGNORE INTO run VALUES (1, ?)", (self._run,))
            if db.execute("SELECT 1 FROM run WHERE id=1 AND spec=?", (self._run,)).fetchone() is None:
                raise ValueError("run fingerprint or limits changed")
            yield db

    def reserve(self, trial: str, role: str, amount: int) -> str:
        _name(trial)
        _amount(amount)
        if _name(role) not in self._roles:
            raise ValueError("unknown budget role")
        with self._transaction(write=True) as db:
            used, blocked = db.execute("""
                SELECT coalesce(sum(actual),0), count(*) FILTER (
                    WHERE result IS NOT NULL OR actual IS NULL)
                FROM calls WHERE trial=?""", (trial,)).fetchone()
            if blocked:
                raise BudgetPause("trial completed or awaiting settlement")
            if used + amount > self._trial:
                raise BudgetPause("trial budget")
            totals = self._summary(db)
            if totals["pending"] >= self._cap:
                raise BudgetPause("concurrency limit")
            for key, costs, cap in [("total", totals, self._total),
                                    (role, totals["roles"][role], self._roles[role])]:
                if costs["spent"] + costs["reserved"] + amount > cap:
                    raise BudgetPause(f"{key} budget")
            token = uuid4().hex
            db.execute("INSERT INTO calls(token,trial,role,amount) VALUES(?,?,?,?)",
                       (token, trial, role, amount))
            return token

    def _charge(self, token, actual, result=None, reason=None):
        with self._transaction(write=True) as db:
            updated = db.execute("""
                UPDATE calls SET actual=?, result=?, reason=?,
                    reconciled_at=CASE WHEN ? IS NOT NULL THEN CURRENT_TIMESTAMP END
                WHERE token=? AND actual IS NULL AND (amount>=? OR ? IS NOT NULL)""",
                (_amount(actual), result, reason, reason, _name(token), actual, reason))
            if updated.rowcount != 1:
                raise ValueError("unknown or settled token, or charge exceeds reservation")
            if self._shared_account is not None and result is not None:
                import cumulative
                trial, = db.execute("SELECT trial FROM calls WHERE token=?", (token,)).fetchone()
                cumulative.record_result(self, trial, token, result)

    def dispatch(self, token, exchange, body):
        import cumulative
        return cumulative.dispatch(self, token, exchange, body)

    def settle(self, token: str, actual: int):
        self._charge(token, actual)

    def finish(self, token: str, actual: int, result: dict):
        if not isinstance(result, dict):
            raise ValueError("expected a result object")
        self._charge(token, actual, result=json.dumps(result, allow_nan=False))

    def reconcile(self, token: str, actual: int, reason: str):
        """Manually post a verified charge, even an overrun. Does not complete the trial."""
        self._charge(token, actual, reason=_name(reason))

    def pending(self):
        with self._transaction() as db:
            rows = db.execute("SELECT token, trial, role, amount FROM calls WHERE actual IS NULL")
            return {k: dict(trial=t, role=r, amount=a) for k, t, r, a in rows}

    def audit(self):
        with self._transaction() as db:
            return [dict(r) for r in db.execute(
                "SELECT * FROM calls WHERE reason IS NOT NULL ORDER BY rowid")]

    def results(self):
        with self._transaction() as db:
            return {k: json.loads(v) for k, v in db.execute(
                "SELECT trial,result FROM calls WHERE result IS NOT NULL")}

    def _summary(self, db):
        roles = {role: dict(spent=0, reserved=0) for role in self._roles}
        spent = reserved = pending = 0
        for role, paid, held, count in db.execute("""
            SELECT role, coalesce(sum(actual),0),
                   coalesce(sum(amount) FILTER (WHERE actual IS NULL),0),
                   count(*) FILTER (WHERE actual IS NULL)
            FROM calls GROUP BY role"""):
            roles[role] = dict(spent=paid, reserved=held)
            spent += paid
            reserved += held
            pending += count
        return dict(spent=spent, reserved=reserved, pending=pending, roles=roles)

    def summary(self):
        with self._transaction() as db:
            return self._summary(db)

    def trial_spend(self, trial):
        with self._transaction() as db:
            return db.execute("SELECT coalesce(sum(actual),0) FROM calls WHERE trial=?",
                              (trial,)).fetchone()[0]
