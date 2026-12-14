"""Durable, local account reservations shared by authoring and play processes.

The VM is not involved. SQLite transactions never span HTTP. Provider-reported
token counters are not a currency bill; unknown deliveries keep their allowance.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
import sqlite3
import time
import uuid

from .context import canonical, parse_json
from .providers import ProviderFailure

APPLICATION_ID = 0x45544E42  # ETNB; do not initialize an unrelated SQLite file.


@dataclass(frozen=True)
class Limits:
    window_seconds: int = 86400
    max_calls: int = 20
    max_input_bytes: int = 1048576
    max_output_tokens: int = 8192

    def __post_init__(self):
        for name, value in asdict(self).items():
            if type(value) is not int or not (1 if name == "window_seconds" else 0) <= value < 2**63:
                raise ValueError("Budget limits must be bounded nonnegative integers.")


class SharedBudget:
    """One trusted local file/account, not one file per model, save or process.

    Workers read limits in each transaction. Only the explicit local configure
    operation changes them, using a revision comparison and retaining consumption.
    Deletion/restoration of the ledger is an administrative action, not a reset API.
    """
    def __init__(self, path: Path, account: str, *, clock=time.time):
        if (not isinstance(account, str) or not account.strip() or len(account) > 128
                or any(ord(c) < 32 for c in account)):
            raise ValueError("Use a short, non-secret local account label.")
        self.path, self.account, self.clock = Path(path).resolve(), account, clock

    def _now(self):
        value = self.clock()
        if type(value) not in (int, float) or not 0 <= value < 2**62:
            raise ValueError("Invalid budget clock.")
        return int(value)

    @contextmanager
    def _transaction(self, *, create=False):
        con = None
        try:
            # Normal workers must not silently create a fresh empty budget.
            con = sqlite3.connect(self.path.as_uri() + ("?mode=rwc" if create else "?mode=rw"),
                                  uri=True, timeout=.25, isolation_level=None)
            con.row_factory = sqlite3.Row
            con.execute("PRAGMA synchronous=FULL")
            con.execute("BEGIN IMMEDIATE")
            application = con.execute("PRAGMA application_id").fetchone()[0]
            version = con.execute("PRAGMA user_version").fetchone()[0]
            if create and application == version == 0 and not con.execute(
                    "SELECT 1 FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'").fetchone():
                con.execute(f"PRAGMA application_id={APPLICATION_ID}")
                con.execute("PRAGMA user_version=1")
                con.execute("""CREATE TABLE accounts (
                    account TEXT PRIMARY KEY, revision INTEGER NOT NULL, limits TEXT NOT NULL,
                    window_start INTEGER NOT NULL, window_end INTEGER NOT NULL, last_now INTEGER NOT NULL)""")
                con.execute("""CREATE TABLE reservations (
                    id TEXT PRIMARY KEY, account TEXT NOT NULL, task TEXT NOT NULL, scope TEXT NOT NULL,
                    window_start INTEGER NOT NULL, created INTEGER NOT NULL,
                    state TEXT NOT NULL, input_bytes INTEGER NOT NULL,
                    output_reserved INTEGER NOT NULL, output_charged INTEGER NOT NULL,
                    usage TEXT)""")
                con.execute("CREATE INDEX budget_account_window ON reservations(account, window_start, state)")
            elif application != APPLICATION_ID or version != 1:
                raise ProviderFailure("shared_budget_format")
            yield con
            con.commit()
        except sqlite3.Error as exc:
            raise ProviderFailure("shared_budget_unavailable") from exc
        finally:
            if con is not None:
                con.close()  # Roll back unfinished transactions, including exceptions.

    def _account(self, con):
        row = con.execute("SELECT * FROM accounts WHERE account=?", (self.account,)).fetchone()
        if row is None:
            raise ProviderFailure("shared_budget_unconfigured")
        account = dict(row)
        limits = Limits(**parse_json(account["limits"]))
        now = max(self._now(), account["last_now"])
        start, end = account["window_start"], account["window_end"]
        if now >= end:
            start = end + ((now-end)//limits.window_seconds)*limits.window_seconds
            end = start + limits.window_seconds
        if (start, end, now) != (account["window_start"], account["window_end"], account["last_now"]):
            con.execute("UPDATE accounts SET window_start=?,window_end=?,last_now=? WHERE account=?",
                        (start, end, now, self.account))
        account.update(window_start=start, window_end=end, last_now=now)
        return account, limits

    def configure(self, limits: Limits, *, expected_revision: int) -> dict:
        if not isinstance(limits, Limits) or type(expected_revision) is not int or expected_revision < 0:
            raise ValueError("Explicit limits and expected revision are required.")
        with self._transaction(create=True) as con:
            old = con.execute("SELECT revision FROM accounts WHERE account=?", (self.account,)).fetchone()
            revision = old["revision"] if old else 0
            if revision != expected_revision:
                raise ProviderFailure("shared_budget_config_conflict")
            if old:
                # Changing the window duration applies after the existing end:
                # editing a configuration can never create a fresh current allowance.
                self._account(con)
                con.execute("UPDATE accounts SET revision=?,limits=? WHERE account=?",
                            (revision+1, canonical(asdict(limits)), self.account))
            else:
                now = self._now()
                start = now//limits.window_seconds*limits.window_seconds
                con.execute("INSERT INTO accounts VALUES (?,?,?,?,?,?)",
                            (self.account, 1, canonical(asdict(limits)), start,
                             start+limits.window_seconds, now))
            # Add only a derived index, during explicit local configuration.
            # Existing workers keep working without it; never build a large
            # index while sending a player's model request or rewrite receipts.
            con.execute("""CREATE INDEX IF NOT EXISTS budget_account_unresolved
                ON reservations(account, window_start)
                WHERE state IN ('reserved','sent','unknown')""")
            return {"account": self.account, "revision": revision+1, "limits": asdict(limits)}

    def _totals(self, con, start):
        # Disjoint sets let SQLite use the window index and the small unresolved
        # index instead of scanning all settled history. Other-window unknowns
        # still count, including after clock/config changes; current ones count once.
        # Aggregate each set first: UNION then carries two rows, not every
        # current receipt. This also avoids a regression for busy current windows.
        row = con.execute("""SELECT SUM(calls) AS calls, SUM(input_bytes) AS input_bytes,
            SUM(output_tokens) AS output_tokens, SUM(unresolved) AS unresolved, SUM(overruns) AS overruns FROM (
                SELECT COUNT(*) AS calls, COALESCE(SUM(input_bytes),0) AS input_bytes,
                    COALESCE(SUM(output_charged),0) AS output_tokens,
                    COALESCE(SUM(state IN ('reserved','sent','unknown')),0) AS unresolved,
                    COALESCE(SUM(output_charged>output_reserved),0) AS overruns FROM reservations
                WHERE account=? AND window_start=? AND state!='cancelled'
                UNION ALL
                SELECT COUNT(*), COALESCE(SUM(input_bytes),0), COALESCE(SUM(output_charged),0),
                    COUNT(*), COALESCE(SUM(output_charged>output_reserved),0) FROM reservations
                WHERE account=? AND state IN ('reserved','sent','unknown') AND window_start!=?
            )""", (self.account, start, self.account, start)).fetchone()
        return dict(row)

    @staticmethod
    def _within(totals, limits, calls=0, input_bytes=0, output=0):
        return (totals["calls"]+calls <= limits.max_calls
                and totals["input_bytes"]+input_bytes <= limits.max_input_bytes
                and totals["output_tokens"]+output <= limits.max_output_tokens)

    def reserve(self, *, task: str, scope: str, input_bytes: int, output_tokens: int) -> dict:
        if task not in {"authoring", "narration", "decision"}:
            raise ValueError("Unknown budget task.")
        if not isinstance(scope, str) or len(scope) != 64 or any(c not in "0123456789abcdef" for c in scope):
            raise ValueError("Budget scope must be an opaque digest, not private context.")
        if any(type(n) is not int or not 0 <= n < 2**63 for n in (input_bytes, output_tokens)):
            raise ValueError("Invalid request allowance.")
        with self._transaction() as con:
            account, limits = self._account(con)
            totals = self._totals(con, account["window_start"])
            if not self._within(totals, limits, 1, input_bytes, output_tokens):
                raise ProviderFailure("shared_budget")
            identifier = uuid.uuid4().hex
            con.execute("INSERT INTO reservations VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (identifier, self.account, task, scope, account["window_start"],
                         account["last_now"], "reserved", input_bytes, output_tokens, output_tokens, None))
            return self._receipt(con, identifier)

    def _receipt(self, con, identifier):
        row = con.execute("SELECT * FROM reservations WHERE id=? AND account=?",
                          (identifier, self.account)).fetchone()
        if row is None:
            raise ProviderFailure("shared_budget_receipt")
        result = dict(row)
        result["usage"] = parse_json(result["usage"]) if result["usage"] is not None else None
        result["output_limit_exceeded"] = result["output_charged"] > result["output_reserved"]
        result["billing"] = "unverified"  # No invented prices or zero-cost assertion.
        return result

    def dispatch(self, identifier: str) -> dict:
        with self._transaction() as con:
            receipt = self._receipt(con, identifier)
            if receipt["state"] != "reserved":
                raise ProviderFailure("shared_budget_receipt")
            account, limits = self._account(con)
            # A configuration reduction or another unresolved overrun may have
            # happened since reserve. Unsent work may not bypass the new cap.
            if not self._within(self._totals(con, account["window_start"]), limits):
                raise ProviderFailure("shared_budget")
            con.execute("UPDATE reservations SET state='sent',window_start=? WHERE id=?",
                        (account["window_start"], identifier))
            return self._receipt(con, identifier)

    def cancel(self, identifier: str) -> dict:
        with self._transaction() as con:
            receipt = self._receipt(con, identifier)
            if receipt["state"] not in {"reserved", "cancelled"}:
                raise ProviderFailure("shared_budget_already_sent")
            con.execute("UPDATE reservations SET state='cancelled' WHERE id=?", (identifier,))
            return self._receipt(con, identifier)

    def settle(self, identifier: str, usage: dict | None) -> dict:
        if usage is not None and not isinstance(usage, dict):
            raise ValueError("Usage must be an object or explicitly unknown.")
        counters = {}
        for key in ("input", "output", "cached", "written"):
            value = (usage or {}).get(key)
            if value is not None and (type(value) is not int or not 0 <= value < 2**63):
                raise ValueError("Invalid reported usage.")
            counters[key] = value
        with self._transaction() as con:
            receipt = self._receipt(con, identifier)
            if receipt["state"] not in {"sent", "unknown", "settled"}:
                raise ProviderFailure("shared_budget_receipt")
            previous = receipt["usage"]
            if previous is not None:
                for key, value in previous.items():
                    if value is not None:
                        if counters[key] is not None and counters[key] != value:
                            raise ProviderFailure("shared_budget_settlement_conflict")
                        counters[key] = value
            if counters["input"] is not None and sum(counters[k] or 0 for k in ("cached", "written")) > counters["input"]:
                raise ValueError("Reported cache tokens exceed input.")
            output = counters["output"]
            state = ("settled" if output is not None and counters["input"] is not None else "unknown")
            con.execute("UPDATE reservations SET state=?,usage=?,output_charged=? WHERE id=?",
                        (state, canonical(counters), receipt["output_reserved"] if output is None else output, identifier))
            return self._receipt(con, identifier)

    def status(self, *, first: int = 0, limit: int = 50) -> dict:
        if type(first) is not int or first < 0 or type(limit) is not int or not 1 <= limit <= 256:
            raise ValueError("Invalid budget page.")
        with self._transaction() as con:
            account, limits = self._account(con)
            rows = con.execute("SELECT id FROM reservations WHERE account=? ORDER BY rowid LIMIT ? OFFSET ?",
                               (self.account, limit, first)).fetchall()
            count = con.execute("SELECT COUNT(*) FROM reservations WHERE account=?", (self.account,)).fetchone()[0]
            return {"account": self.account, "revision": account["revision"], "limits": asdict(limits),
                    "window": {"start": account["window_start"], "end": account["window_end"]},
                    "charged_or_reserved": self._totals(con, account["window_start"]),
                    "billing": "unverified", "records": [self._receipt(con, row["id"]) for row in rows],
                    "total_records": count, "next": first+len(rows) if first+len(rows) < count else None}
