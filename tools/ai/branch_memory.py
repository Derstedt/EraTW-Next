"""Private branch memory for a trusted host. Not a model/JSONL/VM interface."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
import re
import sqlite3

_APP_ID = 0x45524136
_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,95}")
_SHA = re.compile(r"[0-9a-f]{64}")
_SCHEMA = (
    "CREATE TABLE grant_state(scope TEXT PRIMARY KEY, epoch INTEGER NOT NULL, enabled INTEGER NOT NULL)",
    "CREATE TABLE branches(scope TEXT NOT NULL, name TEXT NOT NULL, parent TEXT, cutoff INTEGER NOT NULL,"
    "PRIMARY KEY(scope,name))",
    "CREATE TABLE checkpoints(scope TEXT NOT NULL, name TEXT NOT NULL, branch TEXT NOT NULL,"
    "cutoff INTEGER NOT NULL, fingerprint TEXT NOT NULL, PRIMARY KEY(scope,name))",
    "CREATE TABLE events(seq INTEGER PRIMARY KEY AUTOINCREMENT, scope TEXT NOT NULL, branch TEXT NOT NULL,"
    "event TEXT NOT NULL, provenance TEXT NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL,"
    "UNIQUE(scope,branch,event))",
    "CREATE INDEX event_branch_order ON events(scope,branch,seq)",
)
_VISIBLE = """WITH RECURSIVE lineage(branch,cutoff) AS (
    VALUES (?,9223372036854775807)
    UNION ALL SELECT b.parent,b.cutoff FROM lineage l
    JOIN branches b ON b.scope=? AND b.name=l.branch WHERE b.parent IS NOT NULL
)
SELECT e.seq,e.event,e.provenance,e.kind,e.text FROM lineage l
JOIN events e ON e.scope=? AND e.branch=l.branch AND e.seq<=l.cutoff
"""


def _checked(value: str, pattern: re.Pattern) -> str:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ValueError("Invalid opaque memory identity.")
    return value


def _scope(profile: str, viewer: str) -> str:
    return _checked(profile, _KEY) + "\x1f" + _checked(viewer, _KEY)


@dataclass(frozen=True)
class Lease:
    profile: str
    viewer: str
    epoch: int


@dataclass(frozen=True)
class Observation:
    """Attested by the trusted host, never a model-provided assertion."""

    event: str
    provenance: str
    kind: str
    text: str
    viewers: tuple[str, ...]
    settled: bool


class BranchMemory:
    """Explicit local opt-in; do not construct on the classic or provider path."""

    def __init__(self, path: Path):
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        try:
            with self._transaction():
                app = self.db.execute("PRAGMA application_id").fetchone()[0]
                if app == 0 and not self.db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
                    for statement in _SCHEMA:
                        self.db.execute(statement)
                    self.db.execute(f"PRAGMA application_id={_APP_ID}")
                    self.db.execute("PRAGMA user_version=1")
                elif app != _APP_ID or self.db.execute("PRAGMA user_version").fetchone()[0] != 1:
                    raise ValueError("Use a dedicated branch-memory database.")
            self.db.execute("PRAGMA secure_delete=ON")
        except BaseException:
            self.close()
            raise

    def close(self):
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    @contextmanager
    def _transaction(self, *, write=True):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield

    def _rotate(self, scope: str, enabled: bool) -> int:
        last = self.db.execute("SELECT epoch FROM grant_state WHERE scope=?", (scope,)).fetchone()
        epoch = last[0] + 1 if last else 1
        self.db.execute("INSERT OR REPLACE INTO grant_state VALUES (?,?,?)", (scope, epoch, enabled))
        return epoch

    def grant(self, profile: str, viewer: str) -> Lease:
        """Explicit local operator action; revokes any older lease."""
        with self._transaction():
            return Lease(profile, viewer, self._rotate(_scope(profile, viewer), True))

    def revoke(self, profile: str, viewer: str, *, erase=False) -> None:
        scope = _scope(profile, viewer)
        with self._transaction():
            self._rotate(scope, False)
            if erase:
                self.db.execute("DELETE FROM events WHERE scope=?", (scope,))

    def _require(self, lease: Lease) -> str:
        scope = _scope(lease.profile, lease.viewer)
        identity = self.db.execute("SELECT enabled,epoch FROM grant_state WHERE scope=?", (scope,)).fetchone()
        if identity is None or not identity["enabled"] or type(lease.epoch) is not int or identity["epoch"] != lease.epoch:
            raise ValueError("Memory access is not authorized for this generation.")
        return scope

    def _branch(self, scope: str, name: str) -> str:
        name = _checked(name, _KEY)
        if self.db.execute("SELECT 1 FROM branches WHERE scope=? AND name=?", (scope, name)).fetchone() is None:
            raise ValueError("Unknown branch in this authorized scope.")
        return name

    def _create(self, scope: str, branch: str, parent: str | None, cutoff: int):
        try:
            self.db.execute("INSERT INTO branches VALUES (?,?,?,?)",
                            (scope, _checked(branch, _KEY), parent, cutoff))
        except sqlite3.IntegrityError as error:
            raise ValueError("Memory branch already exists.") from error

    def start(self, lease: Lease, branch: str) -> None:
        with self._transaction():
            self._create(self._require(lease), branch, None, 0)

    def checkpoint(self, lease: Lease, branch: str, name: str, native_save_fingerprint: str) -> None:
        """Called only after the host confirms a save; no game file is read."""
        with self._transaction():
            scope = self._require(lease)
            branch = self._branch(scope, branch)
            cut = self.db.execute("SELECT COALESCE(MAX(seq),0) FROM events WHERE scope=? AND branch=?",
                                  (scope, branch)).fetchone()[0]
            try:
                self.db.execute("INSERT INTO checkpoints VALUES (?,?,?,?,?)",
                                (scope, _checked(name, _KEY), branch, cut, _checked(native_save_fingerprint, _SHA)))
            except sqlite3.IntegrityError as error:
                raise ValueError("Confirmed memory checkpoint already exists.") from error

    def restore(self, lease: Lease, name: str, native_save_fingerprint: str, new_branch: str) -> None:
        """Open a different branch from the confirmed immutable save prefix."""
        with self._transaction():
            scope = self._require(lease)
            point = self.db.execute("SELECT branch,cutoff,fingerprint FROM checkpoints WHERE scope=? AND name=?",
                                    (scope, _checked(name, _KEY))).fetchone()
            if point is None or point["fingerprint"] != _checked(native_save_fingerprint, _SHA):
                raise ValueError("No bound memory checkpoint for the confirmed save.")
            self._create(scope, new_branch, point["branch"], point["cutoff"])

    def record(self, lease: Lease, branch: str, observed: Observation) -> None:
        if (observed.settled is not True or type(observed.viewers) is not tuple
                or not observed.viewers or len(observed.viewers) > 64
                or not all(type(viewer) is str and _KEY.fullmatch(viewer) for viewer in observed.viewers)
                or lease.viewer not in observed.viewers
                or observed.kind not in ("fact", "impression")
                or not isinstance(observed.text, str) or not observed.text.strip()
                or len(observed.text.encode("utf-8")) > 1024):
            raise ValueError("Only bounded, confirmed observations visible to this role are allowed.")
        event = _checked(observed.event, _KEY)
        provenance = _checked(observed.provenance, _SHA)
        with self._transaction():
            scope = self._require(lease)
            branch = self._branch(scope, branch)
            prior = self.db.execute(_VISIBLE + " WHERE e.event=? LIMIT 1",
                                    (branch, scope, scope, event)).fetchone()
            if prior is not None:
                if tuple(prior[key] for key in ("provenance", "kind", "text")) != (
                        provenance, observed.kind, observed.text):
                    raise ValueError("Observation disagrees with the recorded event.")
                return
            self.db.execute("INSERT INTO events(scope,branch,event,provenance,kind,text) VALUES (?,?,?,?,?,?)",
                            (scope, branch, event, provenance, observed.kind, observed.text))

    def read(self, lease: Lease, branch: str, limit: int = 32) -> list[dict]:
        if type(limit) is not int or not 1 <= limit <= 128:
            raise ValueError("Memory read limit must be 1–128.")
        with self._transaction(write=False):
            scope = self._require(lease)
            branch = self._branch(scope, branch)
            rows = self.db.execute(_VISIBLE + " ORDER BY e.seq DESC LIMIT ?", (branch, scope, scope, limit))
            return [{key: row[key] for key in ("event", "provenance", "kind", "text")}
                    for row in reversed(rows.fetchall())]
