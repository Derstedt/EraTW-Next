"""Real process exclusion and lifetime, not PID heuristics or lock-file deletion."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools.authoring.document import AuthoringError
from tools.authoring.workspace import Workspace


class AuthorLockTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.workspace = Workspace(self.root, writable=True)
        self.path = self.root / ".eratw-next" / (self.workspace._path_id("scene.erb") + ".lock")

    def test_active_process_excludes_child_then_releases(self):
        code = '''import sys
from pathlib import Path
from tools.authoring.document import AuthoringError
from tools.authoring.workspace import Workspace
try:
    with Workspace(Path(sys.argv[1]),writable=True)._lock("scene.erb"): pass
except AuthoringError as error:
    if error.code != "busy": raise
    sys.exit(76)
'''
        args = [sys.executable, "-c", code, str(self.root)]
        with self.workspace._lock("scene.erb"):
            child = subprocess.run(args, capture_output=True, timeout=15)
            self.assertEqual(76, child.returncode, child.stderr)
        child = subprocess.run(args, capture_output=True, timeout=15)
        self.assertEqual(0, child.returncode, child.stderr)

    def test_lock_exception_releases_without_unlinking_inode(self):
        with self.assertRaisesRegex(RuntimeError, "body failed"):
            with self.workspace._lock("scene.erb"):
                inode = self.path.stat().st_ino
                raise RuntimeError("body failed")
        for _ in range(3):
            with self.workspace._lock("scene.erb"):
                self.assertEqual(inode, self.path.stat().st_ino)
                with self.assertRaises(AuthoringError) as caught:
                    with self.workspace._lock("scene.erb"): pass
                self.assertEqual("busy", caught.exception.code)
        self.assertEqual(0, self.path.stat().st_size)

    def test_other_documents_are_not_serialized_globally(self):
        with self.workspace._lock("scene.erb"):
            with self.workspace._lock("another.erb"):
                pass

    def test_legacy_directory_requires_explicit_migration(self):
        self.path.mkdir(parents=True)
        (self.path / "owner.json").write_text('{"pid":123}', encoding="utf-8")
        with self.assertRaises(AuthoringError) as caught:
            with self.workspace._lock("scene.erb"): pass
        self.assertEqual("legacy_lock", caught.exception.code)
        self.assertTrue((self.path / "owner.json").is_file())

    def test_io_failure_inside_body_is_not_misreported_as_busy(self):
        with self.assertRaises(PermissionError):
            with self.workspace._lock("scene.erb"):
                raise PermissionError("source write refused")
        with self.workspace._lock("scene.erb"): pass

    def test_native_lock_unavailable_is_not_a_silent_success(self):
        function = "msvcrt.locking" if os.name == "nt" else "fcntl.flock"
        with patch(function, side_effect=OSError(38, "unsupported")):
            with self.assertRaises(OSError):
                with self.workspace._lock("scene.erb"): self.fail("Unprotected body executed")
        with self.workspace._lock("scene.erb"): pass


if __name__ == "__main__": unittest.main()
