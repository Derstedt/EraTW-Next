from __future__ import annotations
import hashlib
import json
from pathlib import Path
import random
import tempfile
import unittest
import zipfile

from tools.authoring.corpus_check import inspect_archive
from tools.authoring.document import Edit, SourceDocument
from tools.authoring.__main__ import dispatch
from tools.authoring.workspace import Workspace


class CorpusTests(unittest.TestCase):
    def test_only_active_erb_subtree_is_counted(self):
        with tempfile.TemporaryDirectory() as name:
            path = Path(name)/"fixture.zip"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("fixture/ERB/a.ERB", b"@HELLO\r\nPRINT hello\r\n")
                archive.writestr("fixture/ERB/types.ERH", b"#DIM example\r\n")
                archive.writestr("fixture/patch/ERB/old.ERB", b"not counted")
                archive.writestr("fixture/readme.txt", b"not counted")
            result = inspect_archive(path)
            self.assertTrue(result["passed"])
            self.assertEqual(2, result["selected_files"])
            self.assertEqual(4, result["totals"]["no_op_roundtrips"])
            self.assertNotIn("HELLO", json.dumps(result))

    def test_undecodable_file_is_failure_not_skip(self):
        with tempfile.TemporaryDirectory() as name:
            path = Path(name)/"fixture.zip"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("fixture/ERB/bad.ERB", b"\x81")
            result = inspect_archive(path)
            self.assertFalse(result["passed"])
            self.assertEqual(1, len(result["errors"]))

    def test_wrong_tree_is_not_empty_pass(self):
        with tempfile.TemporaryDirectory() as name:
            path = Path(name)/"fixture.zip"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("fixture/README", b"no scripts")
            with self.assertRaises(ValueError):
                inspect_archive(path)

    def test_300_random_unicode_range_edits_match_independent_bytes(self):
        rng = random.Random(12011)
        for index in range(300):
            codec, bom = (("utf-8", b"\xef\xbb\xbf") if index % 2
                          else ("utf-16-le", b"\xff\xfe"))
            text = "".join(rng.choice("abc中🙂\r\n") for _ in range(300))
            a, b = sorted(rng.sample(range(len(text)+1), 2))
            replacement = "".join(rng.choice("替换XYZ🙂\n") for _ in range(8))
            before = bom + text.encode(codec)
            expected = bom + (text[:a]+replacement+text[b:]).encode(codec)
            document = SourceDocument.load(before)
            proposal = document.propose(document.revision, [
                Edit(len(bom)+len(text[:a].encode(codec)),
                     len(bom)+len(text[:b].encode(codec)), text[a:b], replacement)])
            self.assertEqual(expected, proposal.data)
            self.assertEqual(hashlib.sha256(expected).hexdigest(), proposal.after_revision)

    def test_cli_does_not_accept_boolean_byte_offsets(self):
        with tempfile.TemporaryDirectory() as name:
            path = Path(name)
            (path/"a.erb").write_bytes(b"@A\n")
            workspace = Workspace(path)
            request = {"operation":"propose", "path":"a.erb",
                       "expected_revision":workspace.read("a.erb").revision,
                       "edits":[{"start":True,"end":2,"expected":"A","replacement":"B"}]}
            from tools.authoring.document import AuthoringError
            with self.assertRaises(AuthoringError):
                dispatch(workspace, request)


if __name__ == "__main__":
    unittest.main()
