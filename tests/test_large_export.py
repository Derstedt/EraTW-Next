"""Opt-in actual >4 GiB round trip, separate from threshold/fault-injection tests."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
import zipfile

from tools.authoring.workspace import Workspace


@unittest.skipUnless(os.environ.get("ERATW_LARGE_EXPORT") == "1",
                     "Run explicitly with ERATW_LARGE_EXPORT=1; requires >4 GiB logical input.")
class LargeExportTests(unittest.TestCase):
    def test_member_larger_than_4gib_round_trips(self):
        size = (1 << 32) + 65536
        started = time.perf_counter()
        with tempfile.TemporaryDirectory(prefix="eratw-large-export-") as folder:
            root = Path(folder)
            source = root / "original.bin"
            # Synthetic zero-filled file only. Sparse when the filesystem permits.
            with source.open("wb") as stream:
                stream.truncate(size)
            with source.open("rb") as stream:
                expected = hashlib.file_digest(stream, "sha256").hexdigest()
            target = root / "large.zip"
            Workspace(root).export({"original.bin": expected}, target,
                                   author="synthetic", license_id="MIT", baseline="large-test")
            digest = hashlib.sha256()
            count = 0
            with zipfile.ZipFile(target) as archive:
                info = archive.getinfo("original.bin")
                self.assertEqual(size, info.file_size)
                self.assertGreaterEqual(info.extract_version, 45)
                with archive.open(info) as stream:
                    while block := stream.read(1024 * 1024):
                        count += len(block)
                        digest.update(block)
                self.assertEqual(expected, json.loads(archive.read("manifest.json"))["files"]["original.bin"])
            self.assertEqual(size, count)
            self.assertEqual(expected, digest.hexdigest())
            print("ERATW_LARGE_EXPORT:PASS " + json.dumps({
                "logicalBytes": size, "readBackBytes": count, "sha256": expected,
                "archiveBytes": target.stat().st_size,
                "elapsedSeconds": time.perf_counter() - started,
                "scope": "actual streamed ZIP64 round trip; synthetic compressible data, not game performance"
            }))


if __name__ == "__main__":
    unittest.main()
