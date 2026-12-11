"""Synthetic, stdlib-only tests; no copyrighted game data is required."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import check_repo as check
import inspect_archive as archives


class RepositoryChecks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_existing_relative_link(self):
        self.write("target.md", "# Target")
        p = self.write("docs/index.md", "[OK](../target.md#unchecked-anchor)")
        self.assertEqual(check.local_link_errors(p, p.read_text(), self.root), [])

    def test_missing_relative_link(self):
        p = self.write("index.md", "[bad](missing.md)")
        self.assertTrue(check.local_link_errors(p, p.read_text(), self.root))

    def test_external_and_fenced_links(self):
        p = self.write("index.md", "[web](https://example.org)\n```\n[x](missing.md)\n```\n")
        self.assertEqual(check.local_link_errors(p, p.read_text(), self.root), [])

    def test_escape_link(self):
        p = self.write("index.md", "[bad](../outside.md)")
        self.assertIn("escapes", check.local_link_errors(p, p.read_text(), self.root)[0])

    def test_valid_skill(self):
        p = self.write(".agents/skills/example/SKILL.md",
                       "---\nname: example\ndescription: Test workflow.\n---\nBody")
        self.assertEqual(check.skill_errors(p, p.read_text()), [])

    def test_invalid_skill_name(self):
        p = self.write("example/SKILL.md", "---\nname: wrong--name\ndescription: x\n---")
        self.assertTrue(check.skill_errors(p, p.read_text()))

    def test_missing_skill_description(self):
        p = self.write("example/SKILL.md", "---\nname: example\n---")
        self.assertTrue(check.skill_errors(p, p.read_text()))

    def test_missing_frontmatter(self):
        p = self.write("example/SKILL.md", "# No metadata")
        self.assertTrue(check.skill_errors(p, p.read_text()))

    def test_broken_json(self):
        self.write("bad.json", "{")
        self.assertTrue(check.check(self.root)[0])

    def test_binary_block(self):
        self.write("game.exe", "Not actually executable")
        self.assertTrue(check.check(self.root)[0])

    def test_environment_file_block(self):
        self.write(".env", "DUMMY_ONLY=1")
        self.assertTrue(check.check(self.root)[0])

    def test_good_repository(self):
        self.write("README.md", "# Synthetic")
        self.write("example.json", '{"ok": true}')
        errors, count = check.check(self.root)
        self.assertEqual(errors, [])
        self.assertEqual(count, 2)


class ArchiveChecks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def make_zip(self, names):
        path = self.root / "example.zip"
        with zipfile.ZipFile(path, "w") as archive:
            for name in names:
                archive.writestr(name, "synthetic")
        return path

    def make_7z(self, offset=0, length=0, payload=b""):
        tail = struct.pack("<QQI", offset, length, 0)
        header = archives.SIGNATURE_7Z + b"\x00\x04" + struct.pack("<I", zlib.crc32(tail)) + tail
        path = self.root / "example.7z"
        path.write_bytes(header + payload)
        return path

    def test_inventory_separates_active_from_historic(self):
        path = self.make_zip(["game/ERB/a.ERB", "game/ERB/b.ERH", "game/history/old.ERB"])
        result = archives.inspect(path, crc=True)
        self.assertEqual(result["extensions"][".erb"], 2)
        self.assertEqual(result["active_ERB_tree"], {".erb": 1, ".erh": 1})
        self.assertEqual(result["zip_crc"], "passed")
        self.assertEqual(result["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())

    def test_no_extra_root(self):
        result = archives.inspect(self.make_zip(["ERB/a.ERB", "CSV/config.csv"]))
        self.assertEqual(result["root_prefix"], "")
        self.assertEqual(result["active_ERB_tree"][".erb"], 1)

    def test_only_erb_folder(self):
        result = archives.inspect(self.make_zip(["ERB/a.ERB"]))
        self.assertEqual(result["active_ERB_tree"][".erb"], 1)

    def test_unsafe_zip_path(self):
        result = archives.inspect(self.make_zip(["../escape.txt"]))
        self.assertEqual(result["status"], "unsafe_member_paths")
        self.assertFalse((self.root.parent / "escape.txt").exists())

    def test_windows_paths(self):
        for name in ["C:/game.exe", r"..\escape", "/root/file", r"\\host\share"]:
            self.assertTrue(archives.unsafe_member(name), name)

    def test_crc_budget(self):
        path = self.make_zip(["data.txt"])
        with patch.object(archives, "CRC_BUDGET", 1):
            with self.assertRaisesRegex(ValueError, "budget"):
                archives.inspect(path, crc=True)

    def test_truncated_7z(self):
        result = archives.inspect(self.make_7z(offset=100, length=20))
        self.assertEqual(result["required_bytes_for_next_header"], 152)
        self.assertEqual(result["status"], "truncated_or_incomplete_volume")

    def test_header_only_is_not_payload_validation(self):
        result = archives.inspect(self.make_7z())
        self.assertEqual(result["status"], "header_only")
        self.assertIn("No decompression", result["limitation"])

    def test_invalid_7z_crc(self):
        path = self.make_7z()
        content = bytearray(path.read_bytes())
        content[8] ^= 1
        path.write_bytes(content)
        with self.assertRaisesRegex(ValueError, "CRC"):
            archives.inspect(path)

    def test_short_7z_header(self):
        path = self.root / "short.7z"
        path.write_bytes(archives.SIGNATURE_7Z)
        with self.assertRaises(ValueError):
            archives.inspect(path)

    def test_unknown_format(self):
        path = self.root / "unknown"
        path.write_text("not an archive")
        with self.assertRaises(ValueError):
            archives.inspect(path)

    def test_missing_file(self):
        with self.assertRaises(ValueError):
            archives.inspect(self.root / "missing.zip")

    def test_cli_rejects_truncated_file(self):
        path = self.make_7z(offset=100)
        result = subprocess.run([sys.executable, str(ROOT / "tools/inspect_archive.py"), str(path)],
                                capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)["status"], "truncated_or_incomplete_volume")


if __name__ == "__main__":
    unittest.main()
