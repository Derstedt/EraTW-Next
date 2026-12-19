"""Original-data regressions for complete, no-clobber author publication."""
from concurrent.futures import ThreadPoolExecutor
import errno
import hashlib
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile

from tools.authoring.document import AuthoringError, Edit, SourceDocument
from tools.authoring.publication import publish_new
from tools.authoring.workspace import Workspace


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.source = self.root / "scene.erb"
        self.raw = b"\xef\xbb\xbf@F\r\nPRINTL hello\r\n"
        self.source.write_bytes(self.raw)
        self.workspace = Workspace(self.root, writable=True)
        self.revision = hashlib.sha256(self.raw).hexdigest()
        start = self.raw.index(b"hello")
        self.edit = Edit(start, start + 5, "hello", "早安🙂")
        self.destination = self.root / "result.zip"

    def export(self):
        return self.workspace.export({"scene.erb": self.revision}, self.destination,
                                     author="synthetic", license_id="MIT", baseline="test")

    def assert_no_staging(self):
        self.assertFalse(list(self.root.rglob(".eratw-next-*.tmp")))
        self.assertFalse(list(self.root.glob(".eratw-export-*.tmp")))
        for lock in self.root.rglob("*.lock"):
            self.assertTrue(lock.is_file())
            self.assertEqual(0, lock.stat().st_size)

    def test_publish_moves_complete_file(self):
        target = self.root / "published.erb"
        publish_new(self.source, target)
        self.assertEqual(self.raw, target.read_bytes())
        self.assertFalse(self.source.exists())

    def test_existing_file_is_never_overwritten(self):
        target = self.root / "published.erb"
        target.write_bytes(b"other writer")
        with self.assertRaises(FileExistsError):
            publish_new(self.source, target)
        self.assertEqual(b"other writer", target.read_bytes())
        self.assertEqual(self.raw, self.source.read_bytes())

    def test_existing_directory_is_never_overwritten(self):
        target = self.root / "published.erb"
        target.mkdir()
        with self.assertRaises(OSError):
            publish_new(self.source, target)
        self.assertTrue(target.is_dir())
        self.assertEqual(self.raw, self.source.read_bytes())

    def test_concurrent_publishers_have_exactly_one_winner(self):
        barrier = threading.Barrier(2)
        target = self.root / "winner"
        candidates = [self.root / "a.tmp", self.root / "b.tmp"]
        for i, path in enumerate(candidates):
            path.write_bytes(bytes([i]) * 4096)

        def publish(index):
            barrier.wait(timeout=5)
            try:
                publish_new(candidates[index], target)
                return index
            except FileExistsError:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(publish, i) for i in range(2)]
            winners = [i for f in futures if (i := f.result(timeout=10)) is not None]
        self.assertEqual(1, len(winners))
        winner = winners[0]
        self.assertEqual(bytes([winner]) * 4096, target.read_bytes())
        self.assertFalse(candidates[winner].exists())
        self.assertTrue(candidates[1 - winner].exists())

    def test_apply_restore_export_do_not_require_hard_links(self):
        with patch("os.link", side_effect=OSError(errno.EOPNOTSUPP, "No hard links")) as link:
            applied = self.workspace.apply("scene.erb", self.revision, [self.edit])
            self.assertEqual(self.raw, (self.root / applied["backup"]).read_bytes())
            self.workspace.restore("scene.erb", applied["revision"], self.revision)
            self.assertEqual(self.raw, self.source.read_bytes())
            self.export()
            link.assert_not_called()
        with zipfile.ZipFile(self.destination) as archive:
            self.assertEqual(self.raw, archive.read("scene.erb"))
        self.assert_no_staging()

    def test_backup_publication_failure_keeps_original(self):
        with patch("tools.authoring.workspace.publish_new", side_effect=OSError(errno.ENOSPC, "full")):
            with self.assertRaises(OSError):
                self.workspace.apply("scene.erb", self.revision, [self.edit])
        self.assertEqual(self.raw, self.source.read_bytes())
        self.assert_no_staging()

    def test_export_receipt_does_not_sign_a_later_replacement(self):
        published = []
        later = self.root / "another-writer.tmp"
        later.write_bytes(b"another writer's output")

        def publish_then_replace(source, destination):
            published.append(hashlib.sha256(source.read_bytes()).hexdigest())
            publish_new(source, destination)
            os.replace(later, destination)

        with patch("tools.authoring.workspace.publish_new", side_effect=publish_then_replace):
            result = self.export()
        self.assertEqual(published, [result["sha256"]])
        self.assertEqual(b"another writer's output", self.destination.read_bytes())
        self.assert_no_staging()

    def test_export_publication_failure_has_no_partial_target(self):
        with patch("tools.authoring.workspace.publish_new", side_effect=PermissionError("denied")):
            with self.assertRaises(PermissionError):
                self.export()
        self.assertFalse(self.destination.exists())
        self.assert_no_staging()

    def test_destination_created_after_precheck_survives(self):
        def competing_publish(source, destination):
            # Publication is attempted only after the ZIP is complete.
            with zipfile.ZipFile(source) as archive:
                self.assertEqual(self.raw, archive.read("scene.erb"))
            self.assertFalse(destination.exists())
            destination.write_bytes(b"external archive")
            publish_new(source, destination)

        with patch("tools.authoring.workspace.publish_new", side_effect=competing_publish):
            with self.assertRaises(AuthoringError) as caught:
                self.export()
        self.assertEqual("exists", caught.exception.code)
        self.assertEqual(b"external archive", self.destination.read_bytes())
        self.assert_no_staging()

    def test_zip_write_failure_has_no_partial_target(self):
        with patch("zipfile._ZipWriteFile.write", side_effect=OSError(errno.ENOSPC, "full")):
            with self.assertRaises(OSError):
                self.export()
        self.assertFalse(self.destination.exists())
        self.assert_no_staging()

    def test_streamed_member_uses_real_zip64_header(self):
        raw = b"original neutral data\n" * 4096
        self.source.write_bytes(raw)
        self.revision = hashlib.sha256(raw).hexdigest()
        # Execute the actual ZIP implementation's boundary with a smaller limit.
        with patch("zipfile.ZIP64_LIMIT", 1024):
            self.export()
        with zipfile.ZipFile(self.destination) as archive:
            self.assertEqual(raw, archive.read("scene.erb"))
            self.assertGreaterEqual(archive.getinfo("scene.erb").extract_version, 45)

    def test_apply_does_not_build_discarded_diff(self):
        proposal = self.workspace.propose("scene.erb", self.revision, [self.edit])
        self.assertIn("早安🙂", proposal.diff)
        with patch("tools.authoring.document.unified_preview",
                   side_effect=AssertionError("apply must not rebuild the preview")):
            applied = self.workspace.apply("scene.erb", self.revision, [self.edit])
        self.assertEqual(proposal.data, self.source.read_bytes())
        self.assertEqual(proposal.after_revision, applied["revision"])

    def test_direct_edits_and_previews_agree_across_codecs(self):
        for codec, bom, replacement in [
            ("utf-8", b"\xef\xbb\xbf", "早安🙂"),
            ("utf-16-le", b"\xff\xfe", "早安🙂"),
            ("utf-16-be", b"\xfe\xff", "早安🙂"),
            ("cp932", b"", "朝"),
            ("gbk", b"", "早安"),
        ]:
            raw = bom + "@F\r\nPRINTL hello\r\n".encode(codec)
            document = SourceDocument.load(raw, codec)
            start = raw.index("hello".encode(codec))
            edits = [Edit(start, start + len("hello".encode(codec)), "hello", replacement)]
            with self.subTest(codec=codec):
                self.assertEqual(document.propose(document.revision, edits).data,
                                 document.edit(document.revision, edits))

    def test_apply_rejects_split_character_without_publishing(self):
        raw = b"\xef\xbb\xbf" + "中🙂".encode()
        self.source.write_bytes(raw)
        with self.assertRaises(AuthoringError):
            self.workspace.apply("scene.erb", hashlib.sha256(raw).hexdigest(),
                                 [Edit(4, 4, "", "x")])
        self.assertEqual(raw, self.source.read_bytes())
        self.assert_no_staging()

    def test_apply_still_checks_external_changes_before_replace(self):
        original_write = self.workspace._write_temporary
        injected = []

        def change_after_prepare(parent, data):
            path = original_write(parent, data)
            if parent.resolve() == self.root:
                self.source.write_bytes(b"external edit")
                injected.append(True)
            return path

        with patch.object(self.workspace, "_write_temporary", side_effect=change_after_prepare):
            with self.assertRaises(AuthoringError) as caught:
                self.workspace.apply("scene.erb", self.revision, [self.edit])
        self.assertEqual([True], injected)
        self.assertEqual("conflict", caught.exception.code)
        self.assertEqual(b"external edit", self.source.read_bytes())
        self.assert_no_staging()


if __name__ == "__main__":
    unittest.main()
