"""Exercise the observer on actual Git objects, not asserted commit identities."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "tools/review/observe.py"


class ReviewObserverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.repo = Path(cls.tmp.name) / "repo"
        cls.repo.mkdir()
        cls.git("init", "-qb", "main")
        cls.git("config", "user.name", "Fixture")
        cls.git("config", "user.email", "fixture@example.invalid")
        cls.git("commit", "-qm", "root", "--allow-empty")
        cls.git("branch", "change")
        cls.git("commit", "-qm", "base", "--allow-empty")
        cls.base = cls.git("rev-parse", "HEAD")
        cls.git("switch", "-q", "change")
        cls.git("commit", "-qm", "topic", "--allow-empty")
        cls.head = cls.git("rev-parse", "HEAD")
        cls.git("switch", "-q", "main")
        cls.git("merge", "-q", "--no-ff", "-m", "candidate", cls.head)
        cls.merge = cls.git("rev-parse", "HEAD")
        cls.tree = cls.git("rev-parse", "HEAD^{tree}")
        cls.pr = {
            "action": "synchronize", "number": 16,
            "repository": {"id": 111, "full_name": "example/repo"},
            "pull_request": {
                "number": 16, "state": "open", "draft": True,
                "base": {"ref": "main", "sha": cls.base, "repo": {"id": 111}},
                "head": {"sha": cls.head},
            },
        }

    @classmethod
    def git(cls, *args):
        return subprocess.check_output(["git", *args], cwd=cls.repo, text=True).strip()

    def invoke(self, body, event="pull_request", expected=None):
        p = Path(self.tmp.name) / "event.json"
        p.write_text(json.dumps(body), encoding="utf-8")
        r = subprocess.run([sys.executable, str(SCRIPT), "--repo", str(self.repo),
            "--event-file", str(p), "--event-name", event, "--candidate",
            expected if expected is not None else self.merge],
            capture_output=True, text=True, check=False)
        self.assertTrue(r.stdout, r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual(data["authority"], "none")
        self.assertEqual(data["producer_provenance"], "unverified")
        return r.returncode, data

    def test_pr_binds_actual_merge_tree_and_exact_parents(self):
        code, record = self.invoke(self.pr)
        self.assertEqual(code, 0)
        self.assertEqual(record["checkout"], {"commit": self.merge, "tree": self.tree,
                                             "parents": [self.base, self.head]})
        self.assertTrue(record["subject"]["draft"])

    def test_same_tree_wrong_pr_head_rejected(self):
        body = copy.deepcopy(self.pr)
        body["pull_request"]["head"]["sha"] = self.base
        code, record = self.invoke(body)
        self.assertEqual((code, record["reason"]), (2, "pr_parent_mismatch"))

    def test_wrong_actual_checkout_rejected(self):
        code, record = self.invoke(self.pr, expected=self.head)
        self.assertEqual((code, record["reason"]), (2, "candidate_mismatch"))

    def test_group_members_are_not_inferred_from_ref(self):
        payload = {"action": "checks_requested", "repository": self.pr["repository"],
                   "merge_group": {"base_ref": "refs/heads/main", "base_sha": self.base,
                       "head_sha": self.merge, "head_ref": "refs/heads/gh-readonly-queue/main/pr-16-guess"}}
        code, record = self.invoke(payload, event="merge_group")
        self.assertEqual(code, 0)
        self.assertEqual(record["status"], "incomplete")
        self.assertIsNone(record["subject"]["members"])
        self.assertEqual(record["reason"], "group_members_unverified")
        payload["merge_group"]["base_sha"] = self.head
        code, record = self.invoke(payload, event="merge_group")
        self.assertEqual((code, record["reason"]), (2, "group_base_mismatch"))

    def test_unrelated_event_is_rejected(self):
        code, record = self.invoke(self.pr, event="push")
        self.assertEqual((code, record["reason"]), (2, "unsupported_event"))

    def test_duplicate_event_key_is_rejected(self):
        p = Path(self.tmp.name) / "duplicate.json"
        p.write_text('{"action":"closed","action":"synchronize"}')
        r = subprocess.run([sys.executable, str(SCRIPT), "--repo", str(self.repo),
            "--event-file", str(p), "--event-name", "pull_request", "--candidate", self.merge],
            capture_output=True, text=True, check=False)
        self.assertEqual(r.returncode, 2)
        self.assertEqual(json.loads(r.stdout)["reason"], "invalid_event_json")


if __name__ == "__main__":
    unittest.main()
