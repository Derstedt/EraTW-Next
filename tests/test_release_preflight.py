import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

from tools.release.preflight import check


class ReleasePreflightTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        self.artifact = folder / "unsigned-test.zip"
        self.artifact.write_bytes(b"original")
        self.tree = "a" * 40
        self.roles = ("download", "staging", "install", "backup")
        self.roots = {role: folder / role for role in self.roles}
        for root in self.roots.values():
            root.mkdir()
        self.plan = {"version": 1, "source_tree": self.tree,
                     "artifact_sha256": hashlib.sha256(b"original").hexdigest(),
                     "reserve_bytes": 4,
                     "phases": {"download": {"download": [8]},
                                "stage": {"download": [8], "staging": [5, 5]},
                                "activate": {"install": [9], "backup": [10]},
                                "rollback": {"backup": [10], "install": [17]}}}

    def test_backup_volume_shortage_is_not_covered_by_install_space(self):
        def measure(path):
            return ("b", 13, 4) if path.name == "backup" else ("a", 64, 4)

        out = check(self.plan, self.tree, self.artifact, self.roots, measure=measure)
        self.assertFalse(out["sufficient"])
        missing = {role: v["missing_bytes"] for v in out["volumes"] for role in v["roles"]}
        self.assertEqual(missing, {"download": 0, "staging": 0, "install": 0, "backup": 3})
        self.assertEqual(self.artifact.read_bytes(), b"original")
        self.assertTrue(all(not any(root.iterdir()) for root in self.roots.values()))

    def test_same_volume_counts_all_paths_at_once_and_one_reserve(self):
        out = check(self.plan, self.tree, self.artifact, self.roots,
                    measure=lambda _: ("same", 36, 4))
        self.assertEqual(len(out["volumes"]), 1)
        self.assertEqual(out["volumes"][0]["peak_bytes"], 32)
        self.assertEqual(out["volumes"][0]["peak_phases"], ["rollback"])
        self.assertTrue(out["sufficient"])

    def test_unknown_phases_measurements_and_wrong_artifacts_fail_closed(self):
        def known(_):
            return ("same", 100, 4)

        with self.assertRaises(ValueError):
            check(self.plan, "b" * 40, self.artifact, self.roots, measure=known)
        with self.assertRaises(ValueError):
            check(self.plan, self.tree, self.artifact, self.roots,
                  measure=lambda _: ("same", None, 4))
        for change in ({"rollback": {"backup": [None], "install": [3]}},
                       {"rollback": {"backup": [True], "install": [3]}},
                       {"rollback": {"backup": [5]}}):
            plan = dict(self.plan, phases=self.plan["phases"] | change)
            with self.assertRaises(ValueError):
                check(plan, self.tree, self.artifact, self.roots, measure=known)
        self.artifact.write_bytes(b"modified")
        with self.assertRaises(ValueError):
            check(self.plan, self.tree, self.artifact, self.roots, measure=known)

    def test_cli_measures_one_real_volume_without_writing_artifact_or_targets(self):
        with zipfile.ZipFile(self.artifact, "w") as archive:
            archive.writestr(zipfile.ZipInfo("original.txt"), "local original fixture")
        before = self.artifact.read_bytes()
        self.plan["artifact_sha256"] = hashlib.sha256(before).hexdigest()
        self.plan["phases"]["download"]["download"] = [len(before)]
        self.plan["phases"]["stage"]["download"] = [len(before)]
        path = self.artifact.with_name("plan.json")
        path.write_text(json.dumps(self.plan), encoding="utf-8")
        cmd = [sys.executable, "-m", "tools.release.preflight", str(path), str(self.artifact),
               "--expected-tree", self.tree]
        for role, directory in self.roots.items():
            cmd.extend(["--" + role, str(directory)])
        result = json.loads(subprocess.check_output(cmd, text=True))
        self.assertTrue(result["sufficient"])
        self.assertEqual(result["volumes"][0]["roles"], sorted(self.roles))
        self.assertEqual(result["artifact_sha256"], self.plan["artifact_sha256"])
        self.assertEqual(self.artifact.read_bytes(), before)
        self.assertTrue(all(not any(root.iterdir()) for root in self.roots.values()))
