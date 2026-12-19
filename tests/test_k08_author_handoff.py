import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from tools.authoring import pack_preview as pp
from tools.authoring.author_handoff import verify
from test_pack_preview import BASELINE, export_original


def digest(data):
    return hashlib.sha256(data).hexdigest()


class AuthorHandoffTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.old = export_original(self.root, 1)
        self.new = export_original(self.root, 2)
        self.old_id = pp.load_package(self.old).sha256
        self.new_id = pp.load_package(self.new).sha256
        result = pp.create_lab(self.old, BASELINE, self.old_id, experimental_write=True)
        self.lab = Path(result["lab"])
        self.addCleanup(shutil.rmtree, self.lab)
        self.proofs = self.root / "proofs"
        self.proofs.mkdir()
        self.before, self.after = self.root / "before.sav", self.root / "after.sav"
        self.before.write_bytes(b"original test save marker")
        self.after.write_bytes(self.before.read_bytes())
        self.record = {"version": 1, "baseline": BASELINE, "authors": {
            "author": "author-fixture", "reviewer": "reviewer-fixture", "maintainer": "separate-fixture"},
            "stages": []}
        for step, role, version in (
            ("submission", "author", self.old_id), ("revision-request", "reviewer", self.old_id),
            ("revision", "author", self.new_id), ("rights", "reviewer", self.new_id),
            ("positive-trigger", "reviewer", self.new_id), ("negative-trigger", "reviewer", self.new_id),
            ("upgrade", "maintainer", self.new_id), ("withdraw", "maintainer", self.old_id),
            ("save-restore", "maintainer", self.old_id),
        ):
            marker = ("original rehearsal record: " + step).encode()
            (self.proofs / (step + ".txt")).write_bytes(marker)
            self.record["stages"].append({"step": step, "role": role, "package": version,
                                          "evidence_sha256": digest(marker)})
        self.record["save_sha256"] = digest(self.before.read_bytes())

    def inspect(self):
        return verify(self.record, self.old, self.new, self.lab, self.proofs, self.before, self.after)

    def upgrade(self):
        start = pp.status(self.lab, BASELINE)
        pp.upgrade(self.lab, self.new, BASELINE, start["expected_revision"], self.new_id,
                   experimental_write=True)

    def restore(self):
        start = pp.status(self.lab, BASELINE)
        pp.rollback(self.lab, self.old_id, BASELINE, start["expected_revision"], experimental_write=True)

    def test_actual_lab_upgrade_withdraw_and_unchanged_save(self):
        with self.assertRaises(ValueError):
            self.inspect()  # Merely selecting the old package never proved upgrade.
        self.upgrade()
        with self.assertRaises(ValueError):
            self.inspect()  # Withdrawal has not happened.
        self.restore()
        report = self.inspect()
        self.assertEqual(report["active"], self.old_id)
        self.assertFalse(report["release_authorized"])
        receipt = self.root / "receipt.json"
        receipt.write_text(json.dumps(self.record), encoding="utf-8")
        cli = [sys.executable, "-m", "tools.authoring.author_handoff", str(receipt),
               str(self.old), str(self.new), str(self.lab), str(self.proofs),
               str(self.before), str(self.after)]
        verified = json.loads(subprocess.check_output(cli, text=True))
        self.assertEqual(verified, report)

    def test_wrong_binding_and_tampered_evidence_do_not_pass(self):
        self.upgrade()
        self.restore()
        entry = self.record["stages"][4]
        entry["package"] = self.old_id
        with self.assertRaises(ValueError):
            self.inspect()
        entry["package"] = self.new_id
        (self.proofs / "positive-trigger.txt").write_bytes(b"different")
        with self.assertRaises(ValueError):
            self.inspect()

    def test_single_role_or_changed_save_is_rejected(self):
        self.upgrade()
        self.restore()
        self.record["authors"]["maintainer"] = self.record["authors"]["author"]
        with self.assertRaises(ValueError):
            self.inspect()
        self.record["authors"]["maintainer"] = "separate-fixture"
        self.after.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.inspect()
