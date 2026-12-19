from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from tools.ai.branch_memory import BranchMemory, Observation


def seen(event, viewers=("lee",), *, kind="fact", settled=True):
    return Observation(event, "a" * 64, kind, "Observed " + event, viewers, settled)


class BranchMemoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "private.sqlite"
        self.memory = BranchMemory(self.path)
        self.addCleanup(self.memory.close)
        self.lee = self.memory.grant("profile-a", "lee")
        self.memory.start(self.lee, "begin")

    def events(self, lease, branch):
        return [row["event"] for row in self.memory.read(lease, branch)]

    def test_restore_verified_saved_prefix_in_fresh_connection(self):
        self.memory.record(self.lee, "begin", seen("one"))
        self.memory.checkpoint(self.lee, "begin", "save-a", "1" * 64)
        self.memory.record(self.lee, "begin", seen("future"))
        with BranchMemory(self.path) as reopened:
            with self.assertRaises(ValueError):
                reopened.restore(self.lee, "save-a", "2" * 64, "invalid")
            reopened.restore(self.lee, "save-a", "1" * 64, "alternate")
            reopened.record(self.lee, "alternate", seen("other"))
        self.assertEqual(self.events(self.lee, "begin"), ["one", "future"])
        self.assertEqual(self.events(self.lee, "alternate"), ["one", "other"])
        self.memory.checkpoint(self.lee, "alternate", "save-b", "2" * 64)
        self.memory.restore(self.lee, "save-b", "2" * 64, "third")
        self.assertEqual(self.events(self.lee, "third"), ["one", "other"])
        code = ("import json,sys; from pathlib import Path; "
                "from tools.ai.branch_memory import BranchMemory,Lease; "
                "m=BranchMemory(Path(sys.argv[1])); "
                "print(json.dumps(m.read(Lease('profile-a','lee',int(sys.argv[2])),'third'))); m.close()")
        readback = subprocess.check_output(
            [sys.executable, "-c", code, str(self.path), str(self.lee.epoch)], text=True)
        self.assertEqual([row["event"] for row in json.loads(readback)], ["one", "other"])

    def test_only_confirmed_visible_observations_and_separate_impressions(self):
        for item in (seen("hidden", ("ana",)), seen("queued", settled=False), seen("bad", kind="effect"),
                     seen("invalid-list", "lee")):
            with self.assertRaises(ValueError):
                self.memory.record(self.lee, "begin", item)
        self.memory.record(self.lee, "begin", seen("confirmed"))
        self.memory.record(self.lee, "begin", seen("confirmed"))
        self.memory.record(self.lee, "begin", seen("felt", kind="impression"))
        self.assertEqual([(r["event"], r["kind"]) for r in self.memory.read(self.lee, "begin")],
                         [("confirmed", "fact"), ("felt", "impression")])
        with self.assertRaises(ValueError):
            self.memory.record(self.lee, "begin", seen("confirmed", kind="impression"))
        for other in (self.memory.grant("profile-a", "ana"), self.memory.grant("profile-b", "lee")):
            self.memory.start(other, "begin")
            self.assertEqual(self.events(other, "begin"), [])
            with self.assertRaises(ValueError):
                self.memory.restore(other, "save-a", "1" * 64, "guess")

    def test_revocation_and_erasure_invalidate_all_older_leases(self):
        self.memory.record(self.lee, "begin", seen("saved"))
        self.memory.checkpoint(self.lee, "begin", "save-a", "1" * 64)
        self.memory.revoke("profile-a", "lee")
        with self.assertRaises(ValueError):
            self.memory.read(self.lee, "begin")
        new = self.memory.grant("profile-a", "lee")
        self.assertEqual(self.events(new, "begin"), ["saved"])
        with self.assertRaises(ValueError):
            self.memory.record(self.lee, "begin", seen("late"))
        self.memory.revoke("profile-a", "lee", erase=True)
        fresh = self.memory.grant("profile-a", "lee")
        self.memory.restore(fresh, "save-a", "1" * 64, "new-branch")
        self.assertEqual(self.events(fresh, "new-branch"), [])
        self.assertEqual(self.events(fresh, "begin"), [])

    def test_refuses_to_mount_a_different_local_database(self):
        other = self.path.with_name("other.sqlite")
        with closing(sqlite3.connect(other)) as db, db:
            db.execute("CREATE TABLE budget_example(amount INTEGER)")
            db.execute("INSERT INTO budget_example VALUES (7)")
        with self.assertRaises(sqlite3.ProgrammingError):
            db.execute("SELECT 1")
        before = other.read_bytes()
        with self.assertRaises(ValueError):
            BranchMemory(other)
        self.assertEqual(other.read_bytes(), before)
