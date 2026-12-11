"""Real OS replacement and explicit recovery, with late-write fault injection."""
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools.authoring.document import AuthoringError, Edit
from tools.authoring.workspace import Workspace
from tools.authoring import recovery
from tools.authoring.publication import replace_preserving


def digest(data):
    return hashlib.sha256(data).hexdigest()


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.relative = "口上🙂.erb"
        self.path = self.root / self.relative
        self.raw = b"\xef\xbb\xbf@F\r\nPRINTL hello\r\n"
        self.path.write_bytes(self.raw)
        self.workspace = Workspace(self.root, writable=True)
        start = self.raw.index(b"hello")
        self.edit = Edit(start, start + 5, "hello", "新🙂")
        self.proposed = self.raw.replace(b"hello", "新🙂".encode())

    def apply(self):
        return self.workspace.apply(self.relative, digest(self.raw), [self.edit])

    def records(self):
        result = self.workspace.recoveries(self.relative)
        self.assertEqual([], result["errors"])
        return result["records"]

    def selected(self, record, name=None):
        name = name or record["displaced"]
        return next(item for item in record["materials"] if item["name"] == name)

    def recover(self, record, expected=None, name=None):
        selected = self.selected(record, name)
        return self.workspace.recover(self.relative, expected or digest(self.path.read_bytes()),
                                      record["recovery_id"], selected["name"], selected["revision"])

    def test_success_preserves_actual_old_file_and_explicit_recovery(self):
        applied = self.apply()
        first, = self.records()
        self.assertEqual(applied["recovery_id"], first["recovery_id"])
        self.assertEqual("committed", first["status"])
        self.assertEqual(digest(self.raw), self.selected(first)["revision"])
        recovered = self.recover(first)
        self.assertEqual(self.raw, self.path.read_bytes())
        self.assertNotEqual(applied["recovery_id"], recovered["recovery_id"])
        self.assertEqual(2, len(self.records()))

    def test_late_external_rename_is_retained_not_reported_as_success(self):
        external = b"@EXTERNAL\nPRINTL independent work\n"
        def racing(candidate, destination, previous):
            writer = destination.with_suffix(".outside")
            writer.write_bytes(external)
            os.replace(writer, destination)
            return replace_preserving(candidate, destination, previous)
        with patch("tools.authoring.recovery.replace_preserving", side_effect=racing):
            with self.assertRaises(AuthoringError) as caught:
                self.apply()
        self.assertEqual("conflict_after_publish", caught.exception.code)
        self.assertEqual("performed", caught.exception.details["publication"])
        self.assertEqual(self.proposed, self.path.read_bytes())
        record, = self.records()
        self.assertEqual(digest(external), self.selected(record)["revision"])
        self.recover(record)
        self.assertEqual(external, self.path.read_bytes())

    def test_external_write_after_our_replace_is_not_rolled_back(self):
        external = b"@LATEST\nPRINTL later\n"
        def racing(candidate, destination, previous):
            displaced = replace_preserving(candidate, destination, previous)
            destination.write_bytes(external)
            return displaced
        with patch("tools.authoring.recovery.replace_preserving", side_effect=racing):
            with self.assertRaises(AuthoringError) as caught:
                self.apply()
        self.assertEqual("conflict_after_publish", caught.exception.code)
        self.assertEqual(external, self.path.read_bytes())
        record, = self.records()
        self.assertEqual(digest(self.proposed), self.selected(record, "proposal.bin")["revision"])
        self.assertEqual(digest(self.raw), self.selected(record)["revision"])

    @unittest.skipUnless(os.name == "posix", "POSIX open-inode behavior; Windows replacement sharing is separate")
    def test_late_writes_via_old_open_handle_stay_recoverable(self):
        with self.path.open("r+b") as writer:
            self.apply()
            writer.seek(0); writer.write(b"late open-handle work"); writer.truncate(); writer.flush()
        record, = self.records()
        self.assertTrue(record["displaced_changed_since_receipt"])
        self.assertEqual(digest(b"late open-handle work"), self.selected(record)["revision"])
        self.recover(record)
        self.assertEqual(b"late open-handle work", self.path.read_bytes())

    def test_recovery_rejects_changed_current_revision(self):
        self.apply(); record, = self.records()
        self.path.write_bytes(b"another newer version")
        with self.assertRaises(AuthoringError) as caught:
            self.recover(record, digest(self.proposed))
        self.assertEqual("conflict", caught.exception.code)
        self.assertEqual(b"another newer version", self.path.read_bytes())

    def test_recovery_rejects_changed_material(self):
        self.apply(); record, = self.records()
        selected = self.selected(record)
        (self.path.parent / ".eratw-next/recoveries" / record["recovery_id"] / selected["name"]).write_bytes(b"new content")
        with self.assertRaises(AuthoringError) as caught:
            self.recover(record)
        self.assertEqual("conflict", caught.exception.code)
        self.assertEqual(self.proposed, self.path.read_bytes())

    def test_unreadable_text_can_be_read_as_bytes_and_recovered(self):
        external = b"\xff\xfe\xff"
        def racing(candidate, destination, previous):
            destination.write_bytes(external)
            return replace_preserving(candidate, destination, previous)
        with patch("tools.authoring.recovery.replace_preserving", side_effect=racing):
            with self.assertRaises(AuthoringError): self.apply()
        record, = self.records(); selected = self.selected(record)
        read = self.workspace.read_recovery(self.relative, record["recovery_id"], selected["name"], selected["revision"])
        self.assertEqual(external, base64.b64decode(read["base64"]))
        self.assertIsNone(read["text"])
        self.recover(record)
        self.assertEqual(external, self.path.read_bytes())
        # Also recover FROM an undecodable current document without pretending
        # it was successfully decoded by the editor.
        latest = next(item for item in self.records() if self.selected(item)["revision"] == digest(self.proposed))
        self.recover(latest)
        self.assertEqual(self.proposed, self.path.read_bytes())

    def test_failure_after_moving_target_can_recreate_missing_only(self):
        def partially_failed(candidate, destination, previous):
            os.rename(destination, previous)
            raise OSError(1177, "simulated partial Windows replacement failure")
        with patch("tools.authoring.recovery.replace_preserving", side_effect=partially_failed):
            with self.assertRaises(AuthoringError) as caught: self.apply()
        self.assertEqual("write_uncertain", caught.exception.code)
        self.assertFalse(self.path.exists())
        record, = self.records()
        self.assertEqual("uncertain", record["status"])
        self.recover(record, "missing", "previous.bin")
        self.assertEqual(self.raw, self.path.read_bytes())

    def test_missing_recovery_does_not_overwrite_recreated_file(self):
        self.apply(); record, = self.records()
        self.path.write_bytes(b"third writer")
        with self.assertRaises(AuthoringError) as caught:
            self.recover(record, "missing")
        self.assertEqual("conflict", caught.exception.code)
        self.assertEqual(b"third writer", self.path.read_bytes())

    def test_failure_before_os_replacement_leaves_original_and_materials(self):
        with patch("tools.authoring.recovery.replace_preserving", side_effect=PermissionError("denied")):
            with self.assertRaises(AuthoringError) as caught: self.apply()
        self.assertEqual("write_uncertain", caught.exception.code)
        self.assertEqual(self.raw, self.path.read_bytes())
        record, = self.records()
        self.assertEqual("uncertain", record["status"])
        self.assertEqual(digest(self.proposed), self.selected(record, "proposal.bin")["revision"])

    def test_receipt_write_failure_does_not_delete_displaced_file(self):
        real = recovery._json
        def failing(path, data):
            if path.name == "result.json": raise OSError("full")
            real(path, data)
        with patch("tools.authoring.recovery._json", side_effect=failing):
            with self.assertRaises(AuthoringError) as caught: self.apply()
        self.assertEqual("write_uncertain", caught.exception.code)
        self.assertEqual("performed", caught.exception.details["publication"])
        record, = self.records()
        self.assertIn(digest(self.raw), [m["revision"] for m in record["materials"]])

    def test_recovery_race_uses_same_retaining_protocol(self):
        self.apply(); record, = self.records()
        external = b"another editor writes while recovering"
        def racing(candidate, destination, previous):
            destination.write_bytes(external)
            return replace_preserving(candidate, destination, previous)
        with patch("tools.authoring.recovery.replace_preserving", side_effect=racing):
            with self.assertRaises(AuthoringError) as caught: self.recover(record)
        self.assertEqual("conflict_after_publish", caught.exception.code)
        self.assertTrue(any(m["revision"] == digest(external) for r in self.records() for m in r["materials"]))

    def test_internal_materials_are_not_editable_or_exportable_documents(self):
        self.apply()
        for relative in [".eratw-next/recoveries/x", "sub/.eratw-next/x", "sub/.ERATW-NEXT/x"]:
            with self.assertRaises(AuthoringError): self.workspace.path(relative)
        result = self.workspace.index()
        self.assertEqual([self.relative], [f["path"] for f in result["files"]])

    def test_other_document_recovery_cannot_be_selected(self):
        self.apply(); record, = self.records()
        (self.root / "other.erb").write_bytes(self.raw)
        with self.assertRaises(AuthoringError):
            self.workspace.read_recovery("other.erb", record["recovery_id"], "proposal.bin", digest(self.proposed))
        self.assertEqual([], self.workspace.recoveries("other.erb")["records"])

    def test_corrupt_receipt_stays_visible_with_materials(self):
        self.apply(); record, = self.records()
        folder = self.path.parent / ".eratw-next/recoveries" / record["recovery_id"]
        (folder / "result.json").write_text("{", encoding="utf-8")
        record, = self.records()
        self.assertEqual("uncertain", record["status"])
        self.assertEqual(2, len(record["materials"]))
        (folder / "intent.json").write_text("[]", encoding="utf-8")
        result = self.workspace.recoveries(self.relative)
        self.assertEqual(1, len(result["errors"]))
        with self.assertRaises(AuthoringError):
            self.workspace.read_recovery(self.relative, record["recovery_id"], "proposal.bin", digest(self.proposed))

    def test_read_only_recovery_and_noop(self):
        self.apply(); record, = self.records()
        with self.assertRaises(AuthoringError):
            Workspace(self.root).recover(self.relative, digest(self.proposed), record["recovery_id"], "proposal.bin", digest(self.proposed))
        original_count = len(self.records())
        result = self.workspace.apply(self.relative, digest(self.proposed), [])
        self.assertFalse(result["changed"])
        self.assertEqual(original_count, len(self.records()))

    def test_terminated_process_leaves_a_discoverable_recovery(self):
        code = '''import os,sys
from pathlib import Path
from tools.authoring import recovery
from tools.authoring.workspace import Workspace
from tools.authoring.document import Edit
real = recovery._json
def terminate(path,data):
    if path.name == "result.json": os._exit(73)
    real(path,data)
recovery._json=terminate
w=Workspace(Path(sys.argv[1]),writable=True)
d=w.read(sys.argv[2]); p=d.data.index(b"hello")
w.apply(sys.argv[2],d.revision,[Edit(p,p+5,"hello","child")])
'''
        child = subprocess.run([sys.executable, "-c", code, str(self.root), self.relative], capture_output=True, timeout=15)
        self.assertEqual(73, child.returncode, child.stderr)
        record, = self.records()
        self.assertEqual("uncertain", record["status"])
        self.assertIn(digest(self.raw), [m["revision"] for m in record["materials"]])
        # No PID guesses or manual lock removal: the terminated process's OS
        # lock is gone, even though its stable zero-length lock file remains.
        locks = list((self.root / ".eratw-next").glob("*.lock"))
        self.assertEqual(1, len(locks)); self.assertTrue(locks[0].is_file())
        name = next(m["name"] for m in record["materials"] if m["revision"] == digest(self.raw))
        self.recover(record, name=name)
        self.assertEqual(self.raw, self.path.read_bytes())

    @unittest.skipUnless(os.name == "nt", "Windows sharing-mode regression")
    def test_windows_shared_old_handle_retains_late_writes(self):
        import ctypes
        from ctypes import wintypes
        import msvcrt
        from tools.authoring.publication import _windows_path
        create = ctypes.WinDLL("kernel32", use_last_error=True).CreateFileW
        create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                           ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        create.restype = wintypes.HANDLE
        handle = create(_windows_path(self.path), 0xC0000000, 7, None, 3, 128, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        fd = msvcrt.open_osfhandle(handle, os.O_RDWR | os.O_BINARY)
        with os.fdopen(fd, "r+b", buffering=0) as writer:
            self.apply()
            writer.seek(0); writer.write(b"late handle content"); writer.truncate()
        record, = self.records()
        self.assertTrue(record["displaced_changed_since_receipt"])
        self.assertEqual(self.proposed, self.path.read_bytes())
        self.recover(record)
        self.assertEqual(b"late handle content", self.path.read_bytes())

    def test_long_nested_unicode_path_preserves_and_recovers(self):
        parts = ["nested-" + str(i) + "-" + "a" * 42 for i in range(6)]
        self.relative = "/".join(parts + ["场景🙂.erb"])
        self.path = self.root.joinpath(*parts, "场景🙂.erb")
        self.path.parent.mkdir(parents=True)
        self.path.write_bytes(self.raw)
        self.assertGreater(len(str(self.path)), 300)
        self.apply(); record, = self.records()
        self.recover(record)
        self.assertEqual(self.raw, self.path.read_bytes())

    def test_cli_listing_read_and_recover(self):
        self.apply(); record, = self.records(); selected = self.selected(record)
        def cli(request, write=False):
            args = [sys.executable, "-m", "tools.authoring", "--workspace", str(self.root)]
            if write: args.append("--allow-write")
            child = subprocess.run(args, input=json.dumps(request), text=True, encoding="utf-8", capture_output=True, timeout=15)
            return child.returncode, json.loads(child.stdout)
        code, listed = cli({"operation": "recoveries", "path": self.relative})
        self.assertEqual(0, code); self.assertEqual(1, len(listed["result"]["records"]))
        request = {"operation": "read_recovery", "path": self.relative, "recovery_id": record["recovery_id"],
                   "material": selected["name"], "material_revision": selected["revision"]}
        code, read = cli(request)
        self.assertEqual(0, code); self.assertEqual(self.raw, base64.b64decode(read["result"]["base64"]))
        request.update(operation="recover", expected_revision=digest(self.proposed))
        self.assertNotEqual(0, cli(request)[0])
        self.assertEqual(0, cli(request, True)[0]); self.assertEqual(self.raw, self.path.read_bytes())


if __name__ == "__main__": unittest.main()
