import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from tools.release.candidate_evidence import verify


def sha(data):
    return hashlib.sha256(data).hexdigest()


class CandidateEvidenceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.matrix = self.root / "matrix.json"
        self.lock = self.root / "lock.json"
        self.matrix.write_bytes(b"original example matrix")
        self.lock.write_bytes(b"original dependencies")
        self.identity = {"commit": "a" * 40, "tree": "b" * 40,
                         "matrix_sha256": sha(self.matrix.read_bytes()),
                         "lock_sha256": sha(self.lock.read_bytes())}
        self.plan = {"version": 1, "mode": "OFF", **self.identity, "checks": {}}
        self.off = {"classic_requests": 0, "offline_requests": 0, "revocation": True, "save_restore": True}
        for number in range(9):
            check = f"V{number}"
            data = f"sample {check}; not actual product evidence".encode()
            (self.root / (check + ".evidence")).write_bytes(data)
            self.plan["checks"][check] = {**self.identity, "conclusion": "success", "sha256": sha(data)}
        self.proof("OFF", self.off)

    def proof(self, mode, summary):
        data = json.dumps({"mode": mode, "summary": summary}).encode()
        (self.root / "V8.evidence").write_bytes(data)
        self.plan["checks"]["V8"]["sha256"] = sha(data)

    def report(self):
        return verify(self.plan, self.identity["commit"], self.identity["tree"], self.matrix, self.lock, self.root)

    def test_exact_bundle_is_reviewable_not_release_approved(self):
        report = self.report()
        self.assertEqual(report["status"], "ready-for-human-review")
        self.assertEqual(report["issues"], [])
        self.assertFalse(report["release_authorized"])
        manifest = self.root / "candidate.json"
        manifest.write_text(json.dumps(self.plan), encoding="utf-8")
        cmd = [sys.executable, "-m", "tools.release.candidate_evidence",
               str(manifest), str(self.matrix), str(self.lock), str(self.root),
               "--expected-commit", self.identity["commit"], "--expected-tree", self.identity["tree"]]
        self.assertEqual(json.loads(subprocess.check_output(cmd, text=True)), report)

    def test_old_green_cancel_missing_and_changed_bytes_are_separate_failures(self):
        self.plan["checks"]["V1"]["tree"] = "c" * 40
        self.plan["checks"]["V2"]["conclusion"] = "cancelled"
        self.plan["checks"].pop("V3")
        (self.root / "V4.evidence").write_bytes(b"different")
        self.assertEqual(self.report()["issues"], [
            {"check": "V1", "code": "candidate-mismatch"},
            {"check": "V2", "code": "not-success"},
            {"check": "V3", "code": "missing-evidence"},
            {"check": "V4", "code": "digest-mismatch"},
        ])

    def test_candidate_relabel_keeps_integrity_but_not_producer_provenance(self):
        receipts = {path: path.read_bytes() for path in self.root.glob("V*.evidence")}
        digests = {check: entry["sha256"] for check, entry in self.plan["checks"].items()}
        # Present the same receipts as a new candidate, without producing any new evidence.
        self.identity.update(commit="c" * 40, tree="d" * 40)
        self.plan.update(self.identity)
        for entry in self.plan["checks"].values():
            entry.update(self.identity)
        report = self.report()
        self.assertEqual(report["commit"], "c" * 40)
        self.assertEqual(report["issues"], [])
        self.assertEqual({path: path.read_bytes() for path in receipts}, receipts)
        self.assertEqual({check: entry["sha256"] for check, entry in self.plan["checks"].items()}, digests)
        self.assertEqual(report["status"], "ready-for-human-review")
        self.assertFalse(report["release_authorized"])
        self.assertEqual(report.get("producer_provenance"), "unverified")

    def test_mode_and_pinned_matrix_cannot_be_substituted(self):
        self.proof("OFF", self.off | {"offline_requests": 1})
        self.assertIn({"check": "V8", "code": "mode-evidence"}, self.report()["issues"])
        self.plan["mode"] = "FULL"
        self.assertIn({"check": "V8", "code": "mode-evidence"}, self.report()["issues"])
        self.proof("FULL", {"authorized_model_requests": 1, "target_b": True,
                            "revocation": True, "save_restore": True})
        self.assertEqual(self.report()["status"], "ready-for-human-review")
        self.matrix.write_bytes(b"changed matrix")
        with self.assertRaises(ValueError):
            self.report()
