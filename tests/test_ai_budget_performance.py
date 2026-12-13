"""Q03/A03 query equivalence and v1-ledger compatibility, not VM/HTTP tests."""
from contextlib import closing, contextmanager
from pathlib import Path
import random
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from tools.ai.budget import Limits, SharedBudget
from tools.ai.providers import ProviderFailure

SCOPE = "0"*64

# Exact pre-optimization predicate from #120, independent of the new union.
LEGACY_TOTALS = """SELECT COUNT(*) AS calls, COALESCE(SUM(input_bytes),0) AS input_bytes,
    COALESCE(SUM(output_charged),0) AS output_tokens,
    COALESCE(SUM(state IN ('reserved','sent','unknown')),0) AS unresolved,
    COALESCE(SUM(output_charged>output_reserved),0) AS overruns FROM reservations
    WHERE account=? AND state!='cancelled'
    AND (window_start=? OR state IN ('reserved','sent','unknown'))"""


def seed_history(budget, count):
    """Original accounting fixture; never game text or real provider usage."""
    with closing(sqlite3.connect(budget.path)) as con:
        con.executemany("INSERT INTO reservations VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            ((f"history-{i}", budget.account, "narration", SCOPE, -1, 0,
              "settled" if i % 2 else "cancelled", 10, 4, 2,
              '{"input":3,"output":2}') for i in range(count)))
        con.commit()


class BudgetQueryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.budget = SharedBudget(Path(temp.name)/"budget.sqlite", "original-account",
                                   clock=lambda: 200)
        self.budget.configure(Limits(100, 1, 65536, 64), expected_revision=0)

    def test_history_totals_match_old_query_and_independent_oracle(self):
        rng = random.Random(125)
        states = ("reserved", "sent", "unknown", "settled", "cancelled")
        with self.budget._transaction() as con:
            # Include every state in old/current/future windows for both accounts.
            # The old predicate deliberately admits *all* noncurrent unknowns.
            rows = [(f"mixed-{i}", account, "narration", SCOPE, window, 0,
                     state, rng.randrange(1000), 64, rng.randrange(130), None)
                    for i, (account, window, state) in enumerate(
                        (a, w, s) for a in (self.budget.account, "other")
                        for w in (0, 100, 200, 300) for s in states)]
            con.executemany("INSERT INTO reservations VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
            for start in (0, 100, 200, 300, 400):
                selected = [r for r in rows if r[1] == self.budget.account
                            and r[6] != "cancelled"
                            and (r[4] == start or r[6] in states[:3])]
                expected = dict(calls=len(selected), input_bytes=sum(r[7] for r in selected),
                                output_tokens=sum(r[9] for r in selected),
                                unresolved=sum(r[6] in states[:3] for r in selected),
                                overruns=sum(r[9] > r[8] for r in selected))
                self.assertEqual(self.budget._totals(con, start), expected)
                self.assertEqual(dict(con.execute(LEGACY_TOTALS,
                                 (self.budget.account, start)).fetchone()), expected)
            # State changes must immediately affect the partial index, not a
            # cached total: late reconciliation, cancellation, and redispatch.
            for i in range(80):
                row = rng.choice(rows)
                con.execute("UPDATE reservations SET state=?,window_start=?,output_charged=? WHERE id=?",
                            (rng.choice(states), rng.choice((0, 100, 200, 300)), rng.randrange(130), row[0]))
                for start in (100, 200):
                    self.assertEqual(self.budget._totals(con, start),
                                     dict(con.execute(LEGACY_TOTALS, (self.budget.account, start)).fetchone()))
        empty = SharedBudget(self.budget.path, "empty")
        empty.configure(Limits(), expected_revision=0)
        self.assertEqual(empty.status()["charged_or_reserved"],
                         dict(calls=0, input_bytes=0, output_tokens=0, unresolved=0, overruns=0))
        # Retain SQLite's integer-overflow failure; never round to REAL or zero.
        with self.budget._transaction() as con:
            con.execute("UPDATE reservations SET state='settled',window_start=200,input_bytes=? "
                        "WHERE account=?", (2**62, self.budget.account))
            for compute in (lambda: self.budget._totals(con, 200),
                            lambda: con.execute(LEGACY_TOTALS, (self.budget.account, 200)).fetchone()):
                with self.assertRaises(sqlite3.OperationalError):
                    compute()

    def test_optional_index_upgrade_preserves_rows_and_bounded_query_work(self):
        seed_history(self.budget, 20000)
        r = self.budget.reserve(task="authoring", scope=SCOPE, input_bytes=10, output_tokens=64)
        self.budget.dispatch(r["id"])
        with closing(sqlite3.connect(self.budget.path)) as con:
            con.execute("DROP INDEX budget_account_unresolved")
            con.commit()
            account_before = con.execute("SELECT * FROM accounts").fetchall()
        # Workers can read/write a v1 ledger and must NOT migrate it on a request.
        unknown = self.budget.settle(r["id"], None)
        with self.budget._transaction() as con:
            self.assertIsNone(con.execute("SELECT 1 FROM sqlite_master WHERE name='budget_account_unresolved'").fetchone())
            before = con.execute("SELECT * FROM reservations ORDER BY rowid").fetchall()
            before = [tuple(row) for row in before]
            start = con.execute("SELECT window_start FROM accounts WHERE account=?",
                                (self.budget.account,)).fetchone()[0]
            self.assertEqual(self.budget._totals(con, start)["calls"], 1)

        with self.assertRaisesRegex(ProviderFailure, "shared_budget_config_conflict"):
            self.budget.configure(Limits(), expected_revision=0)
        # DDL within a failed configuration transaction is rolled back as well.
        transaction = self.budget._transaction
        @contextmanager
        def abort_after_write(**kwargs):
            with transaction(**kwargs) as con:
                yield con
                raise RuntimeError("injected failure after configuration/index writes")
        with patch.object(self.budget, "_transaction", side_effect=abort_after_write):
            with self.assertRaisesRegex(RuntimeError, "injected failure"):
                self.budget.configure(Limits(100, 1, 65536, 64), expected_revision=1)
        with closing(sqlite3.connect(self.budget.path)) as con:
            self.assertIsNone(con.execute("SELECT 1 FROM sqlite_master WHERE name='budget_account_unresolved'").fetchone())
            self.assertEqual(con.execute("SELECT * FROM accounts").fetchall(), account_before)
            self.assertEqual(con.execute("SELECT * FROM reservations ORDER BY rowid").fetchall(), before)
        self.budget.configure(Limits(100, 1, 65536, 64), expected_revision=1)
        with self.budget._transaction() as con:
            self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertEqual(con.execute("PRAGMA synchronous").fetchone()[0], 2)  # FULL unchanged.
            self.assertEqual([tuple(row) for row in con.execute("SELECT * FROM reservations ORDER BY rowid")], before)
            start = con.execute("SELECT window_start FROM accounts WHERE account=?", (self.budget.account,)).fetchone()[0]
            counts = []
            for compute in (lambda: self.budget._totals(con, start),
                            lambda: con.execute(LEGACY_TOTALS, (self.budget.account, start)).fetchone()):
                steps = [0]
                def progress():
                    steps[0] += 1
                    return 0
                con.set_progress_handler(progress, 100)
                try:
                    compute()
                finally:
                    con.set_progress_handler(None, 0)
                counts.append(steps[0])
            # Structural regression, not a flaky millisecond CI threshold.
            self.assertLess(counts[0], 100)
            self.assertGreater(counts[1], 1000)
            self.assertEqual(con.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual(self.budget.status(first=20000, limit=1)["records"][0], unknown)
        with self.assertRaisesRegex(ProviderFailure, "shared_budget"):
            self.budget.reserve(task="narration", scope=SCOPE, input_bytes=1, output_tokens=1)


if __name__ == "__main__":
    unittest.main()
