"""Tests use only original neutral fixtures, never copied game text."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from unittest.mock import patch

from tools.authoring.document import AuthoringError, Edit, SourceDocument
from tools.authoring.workspace import Workspace


def digest(data):
    return hashlib.sha256(data).hexdigest()


class DocumentTests(unittest.TestCase):
    def test_noop_preserves_all_encodings_and_bom(self):
        for encoding, bom, text in [
            ("utf-8", b"", "@HELLO\nPRINTL 早上好🙂\n"),
            ("utf-8", b"\xef\xbb\xbf", "@HELLO\r\nPRINTL 早上好\r\n"),
            ("cp932", b"", "@HELLO\r\nPRINTL おはよう\r\n"),
            ("gbk", b"", "@HELLO\r\nPRINTL 早上好\r\n"),
            ("utf-16-le", b"\xff\xfe", "@HELLO\r\nPRINTL 早上好🙂\n"),
            ("utf-16-be", b"\xfe\xff", "@HELLO\rPRINTL 早上好\n"),
        ]:
            with self.subTest(encoding=encoding, bom=bom):
                data = bom + text.encode(encoding)
                document = SourceDocument.load(data, encoding)
                self.assertEqual(data, document.propose(document.revision, []).data)
                self.assertEqual(data, document.propose(document.revision, [
                    Edit(len(bom), len(data), text, text)]).data)

    def test_noncanonical_cp932_noop_is_byte_identical(self):
        data = b"@F\r\nPRINTL \x87\x90\r\n"
        document = SourceDocument.load(data, "cp932")
        self.assertEqual(data, document.propose(document.revision, [
            Edit(0, len(data), document.text, document.text)]).data)

    def test_complex_erb_is_not_rewritten(self):
        data = (b"\xef\xbb\xbf" + "; preserved\n@HELLO(ARG)\n#DIM LOCALCOUNT\nFOR LOCALCOUNT,0,3\n    CALLFORM %ARG%_{LOCALCOUNT}\nNEXT\nIF FLAG:0 > 0\n    PRINTFORML message {LOCALCOUNT}\nENDIF\n".replace("\n", "\r\n").encode())
        document = SourceDocument.load(data)
        target = b"CALLFORM %ARG%_{LOCALCOUNT}"
        start = data.index(target)
        proposal = document.propose(document.revision, [
            Edit(start, start + len(target), target.decode(), "CALLFORM %ARG%_{LOCALCOUNT + 1}")])
        self.assertEqual(data[:start], proposal.data[:start])
        self.assertTrue(proposal.data.endswith(data[start + len(target):]))
        self.assertIn("CALLFORM", proposal.diff)

    def test_multi_edit_is_atomic_and_order_independent(self):
        data = b"@F\nPRINTL one\nPRINTL two\n"
        document = SourceDocument.load(data)
        a, b = data.index(b"one"), data.index(b"two")
        edits = [Edit(b, b + 3, "two", "second"), Edit(a, a + 3, "one", "first")]
        self.assertEqual(b"@F\nPRINTL first\nPRINTL second\n",
                         document.propose(document.revision, edits).data)

    def test_bom_edit_rejected(self):
        d = SourceDocument.load(b"\xef\xbb\xbf@F\n")
        with self.assertRaises(AuthoringError):
            d.propose(d.revision, [Edit(0, 3, "\ufeff", "")])

    def test_split_utf8_and_utf16_rejected(self):
        for raw, codec, offset in [("中".encode(), "utf-8", 1),
                                   (b"\xff\xfe" + "🙂".encode("utf-16-le"), "utf-16-le", 4)]:
            d = SourceDocument.load(raw, codec)
            with self.assertRaises(AuthoringError):
                d.propose(d.revision, [Edit(offset, offset, "", "x")])

    def test_unencodable_patch_does_not_replace(self):
        d = SourceDocument.load(b"@F\nPRINTL hello\n", "cp932")
        with self.assertRaises(AuthoringError):
            d.propose(d.revision, [Edit(10, 15, "hello", "🙂")])

    def test_revision_and_expected_text_required(self):
        d = SourceDocument.load(b"abc")
        with self.assertRaises(AuthoringError):
            d.propose("0" * 64, [])
        with self.assertRaises(AuthoringError):
            d.propose(d.revision, [Edit(0, 1, "z", "x")])

    def test_overlapping_and_duplicate_insertions_rejected(self):
        d = SourceDocument.load(b"abcd")
        for edits in [[Edit(0, 3, "abc", "x"), Edit(2, 4, "cd", "y")],
                      [Edit(1, 1, "", "x"), Edit(1, 1, "", "y")]]:
            with self.assertRaises(AuthoringError):
                d.propose(d.revision, edits)

    def test_legacy_encoding_is_not_silently_guessed(self):
        with self.assertRaises(AuthoringError):
            SourceDocument.load("日本語".encode("cp932"))
        with self.assertRaises(AuthoringError):
            SourceDocument.load(b"\xef\xbb\xbfhello", "gbk")

    def test_unknown_codec_is_error(self):
        with self.assertRaises(AuthoringError):
            SourceDocument.load(b"", "imaginary-codec")

    def test_line_spans_preserve_mixed_newlines(self):
        for codec, bom in [("utf-8", b""), ("cp932", b""),
                           ("utf-16-le", b"\xff\xfe"), ("utf-16-be", b"\xfe\xff")]:
            with self.subTest(codec=codec):
                raw = bom + "@A\r\nPRINTL x\r@B\n;tail".encode(codec)
                d = SourceDocument.load(raw, codec)
                spans = list(d.lines())
                self.assertEqual(raw[len(bom):], b"".join(raw[a:b] for a, b, _ in spans))
                self.assertEqual(["@A\r\n", "PRINTL x\r", "@B\n", ";tail"],
                                 [line for _, _, line in spans])

    def test_function_index_preserves_duplicates_and_unicode_offsets(self):
        raw = "\ufeff; @not_function\n@挨拶(ARG)\nPRINTL 🙂\n@挨拶, ARG\n".encode()
        d = SourceDocument.load(raw)
        functions = d.functions()
        self.assertEqual([("挨拶", 0), ("挨拶", 1)],
                         [(f["name"], f["occurrence"]) for f in functions])
        for f in functions:
            self.assertTrue(raw[f["start"]:f["end"]].decode().startswith("@挨拶"))
            self.assertEqual("lexical", f["confidence"])

    def test_arbitrary_multiline_replacement_not_dsl_subset(self):
        d = SourceDocument.load(b"@F\nIF FLAG:0\nCALLFORM %NAME%\nENDIF\n")
        replacement = "@F\nSELECTCASE FLAG:0\nCASE 1\nCALLFORM %NAME%\nENDSELECT\n"
        p = d.propose(d.revision, [Edit(0, len(d.data), d.text, replacement)])
        self.assertEqual(replacement.encode(), p.data)


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        # Canonicalize Windows short/long temp path spellings just as Workspace does.
        self.root = Path(self.tmp.name).resolve()
        self.path = self.root / "dialogue.erb"
        self.original = b"\xef\xbb\xbf@HELLO\r\nPRINTL hello\r\n"
        self.path.write_bytes(self.original)
        self.workspace = Workspace(self.root, writable=True)
        start = self.original.index(b"hello")
        self.edit = Edit(start, start + 5, "hello", "good morning")

    def tearDown(self):
        self.tmp.cleanup()

    def test_readonly_default(self):
        read_only = Workspace(self.root)
        self.assertEqual(self.original, read_only.read("dialogue.erb").data)
        with self.assertRaises(AuthoringError):
            read_only.apply("dialogue.erb", digest(self.original), [self.edit])

    def test_apply_backup_restore(self):
        result = self.workspace.apply("dialogue.erb", digest(self.original), [self.edit])
        self.assertTrue(result["changed"])
        self.assertEqual(self.original, (self.root / result["backup"]).read_bytes())
        self.workspace.restore("dialogue.erb", result["revision"], digest(self.original))
        self.assertEqual(self.original, self.path.read_bytes())

    def test_noop_does_not_touch_document(self):
        before = self.path.stat().st_mtime_ns
        result = self.workspace.apply("dialogue.erb", digest(self.original), [])
        self.assertFalse(result["changed"])
        self.assertEqual(before, self.path.stat().st_mtime_ns)
        self.assertFalse((self.root / ".eratw-next" / "backups").exists())

    def test_conflict_preserves_external_change(self):
        self.path.write_bytes(b"external")
        with self.assertRaises(AuthoringError):
            self.workspace.apply("dialogue.erb", digest(self.original), [self.edit])
        self.assertEqual(b"external", self.path.read_bytes())

    def test_second_hash_check_detects_external_write(self):
        original_write = self.workspace._write_temporary
        injected = []
        def concurrent_write(parent, data):
            path = original_write(parent, data)
            if parent.resolve() == self.root:
                self.path.write_bytes(b"external")
                injected.append(True)
            return path
        with patch.object(self.workspace, "_write_temporary", side_effect=concurrent_write):
            with self.assertRaises(AuthoringError):
                self.workspace.apply("dialogue.erb", digest(self.original), [self.edit])
        self.assertEqual([True], injected, "Concurrent-write injection never executed.")
        self.assertEqual(b"external", self.path.read_bytes())

    def test_replace_failure_leaves_original_and_cleans_temporary(self):
        # Inject at the actual publication boundary, not the removed os.replace.
        with patch("tools.authoring.recovery.replace_preserving", side_effect=PermissionError("simulated")):
            with self.assertRaises(AuthoringError) as caught:
                self.workspace.apply("dialogue.erb", digest(self.original), [self.edit])
        self.assertEqual("write_uncertain", caught.exception.code)
        self.assertEqual(1, len(self.workspace.recoveries("dialogue.erb")["records"]))
        self.assertEqual(self.original, self.path.read_bytes())
        self.assertFalse(list(self.root.glob(".eratw-next-*.tmp")))
        locks = list((self.root / ".eratw-next").glob("*.lock"))
        self.assertEqual(1, len(locks)); self.assertTrue(locks[0].is_file())
        with self.workspace._lock("dialogue.erb"):
            pass  # The failed operation released its OS lock, not its filename.

    def test_concurrent_writers_cannot_both_apply_same_revision(self):
        barrier = threading.Barrier(2)
        results = []
        def apply(replacement):
            barrier.wait()
            try:
                edit = Edit(self.edit.start, self.edit.end, self.edit.expected, replacement)
                self.workspace.apply("dialogue.erb", digest(self.original), [edit])
                results.append("ok")
            except AuthoringError as error:
                results.append(error.code)
        a = threading.Thread(target=apply, args=("first",))
        b = threading.Thread(target=apply, args=("second",))
        a.start(); b.start(); a.join(5); b.join(5)
        self.assertFalse(a.is_alive() or b.is_alive())
        self.assertEqual(1, results.count("ok"))
        self.assertEqual(2, len(results))
        self.assertTrue(any(e in results for e in ("busy", "conflict")))

    def test_path_escape_rejected(self):
        for relative in ("../x.erb", "/x.erb", "C:/x.erb", "a/../x.erb",
                         "a\\x.erb", "./dialogue.erb", ".eratw-next/x", ".ERATW-NEXT/x", "a//b.erb"):
            with self.subTest(relative=relative), self.assertRaises(AuthoringError):
                self.workspace.read(relative)

    @unittest.skipUnless(hasattr(os, "symlink"), "symlink unavailable")
    def test_symlink_rejected(self):
        try:
            (self.root / "link.erb").symlink_to(self.path)
        except OSError as error:
            self.skipTest(str(error))
        with self.assertRaises(AuthoringError):
            self.workspace.read("link.erb")

    def test_hardlink_mutation_rejected(self):
        try:
            os.link(self.path, self.root / "alias.erb")
        except OSError as error:
            self.skipTest(str(error))
        with self.assertRaises(AuthoringError):
            self.workspace.apply("dialogue.erb", digest(self.original), [self.edit])

    def test_active_lock_cannot_be_stolen(self):
        with self.workspace._lock("dialogue.erb"):
            with self.assertRaises(AuthoringError):
                self.workspace.apply("dialogue.erb", digest(self.original), [])
        self.assertEqual(self.original, self.path.read_bytes())

    def test_index_is_lexical_not_compatibility(self):
        result = self.workspace.index()
        self.assertEqual("lexical-only", result["validation"])
        self.assertEqual(1, len(result["files"]))
        self.assertEqual("HELLO", result["files"][0]["functions"][0]["name"])

    def test_export_is_deterministic_and_nonoverwriting(self):
        files = {"dialogue.erb": digest(self.original)}
        a = self.workspace.export(files, self.root / "a.zip", author="test", license_id="MIT",
                                  baseline="synthetic")
        b = self.workspace.export(files, self.root / "b.zip", author="test", license_id="MIT",
                                  baseline="synthetic")
        self.assertEqual(a["sha256"], b["sha256"])
        with self.assertRaises(AuthoringError):
            self.workspace.export(files, self.root / "a.zip", author="test", license_id="MIT",
                                  baseline="synthetic")

    def test_export_checks_reviewed_revisions(self):
        with self.assertRaises(AuthoringError):
            self.workspace.export({"dialogue.erb": "0" * 64}, self.root / "a.zip",
                                  author="test", license_id="MIT", baseline="synthetic")
        self.assertFalse((self.root / "a.zip").exists())
        self.assertFalse(list(self.root.glob(".eratw-export-*.tmp")))

    def test_export_streams_reviewed_file_without_read_bytes(self):
        data = b"@F\n" + b"PRINTL original neutral text\n" * 100000
        self.path.write_bytes(data)
        with patch.object(Path, "read_bytes", side_effect=AssertionError("Whole-file read during export")):
            self.workspace.export({"dialogue.erb": digest(data)}, self.root / "stream.zip",
                                  author="test", license_id="MIT", baseline="synthetic")
        with zipfile.ZipFile(self.root / "stream.zip") as archive:
            self.assertEqual(data, archive.read("dialogue.erb"))

    def test_cli_is_structured_and_readonly(self):
        request = {"operation": "read", "path": "dialogue.erb"}
        result = subprocess.run([sys.executable, "-S", "-m", "tools.authoring", "--workspace", str(self.root)],
                                input=json.dumps(request), capture_output=True, text=True, encoding="utf-8", timeout=10)
        self.assertEqual(0, result.returncode, result.stderr)
        response = json.loads(result.stdout)
        self.assertEqual(digest(self.original), response["result"]["revision"])
        self.assertEqual("not-performed", response["result"]["syntax_validation"])

    def test_cli_malformed_json_is_nonzero(self):
        result = subprocess.run([sys.executable, "-S", "-m", "tools.authoring", "--workspace", str(self.root)],
                                input="{", capture_output=True, text=True, encoding="utf-8", timeout=10)
        self.assertEqual(2, result.returncode)
        self.assertFalse(json.loads(result.stdout)["ok"])
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
