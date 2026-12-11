"""Installer unit tests use original in-memory ZIPs; no real executable is run."""
from contextlib import redirect_stdout
import hashlib
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from tools.ci import godot


class GodotInstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def run_install(self, *, corrupt=False, traversal=False):
        windows = os.name == 'nt'
        suffix = 'win64' if windows else 'linux_x86_64'
        system = 'Windows' if windows else 'Linux'
        filename = ('engine_console.exe' if windows else
                    f'Godot_v{godot.VERSION}_mono_linux.x86_64')
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as archive:
            archive.writestr('engine/' + filename, b'original test bytes; never execute')
            if traversal:
                archive.writestr('../escape.txt', b'unsafe')
        payload = buffer.getvalue()
        expected = '0' * 64 if corrupt else hashlib.sha256(payload).hexdigest()
        folder = self.root / 'install'
        folder.mkdir()
        environment = self.root / 'environment.txt'
        def fetch(url, **kwargs):
            self.assertEqual(f'https://github.com/godotengine/godot-builds/releases/download/'
                             f'{godot.VERSION}/Godot_v{godot.VERSION}_mono_{suffix}.zip', url)
            return io.BytesIO(payload)
        with patch.object(godot.platform, 'system', return_value=system), \
             patch.dict(godot.DIGESTS, {suffix: expected}), \
             patch.object(godot.tempfile, 'mkdtemp', return_value=str(folder)), \
             patch.object(godot.urllib.request, 'urlopen', side_effect=fetch) as download, \
             patch.object(godot.subprocess, 'run') as execute, \
             patch.dict(os.environ, {'GITHUB_ENV': str(environment)}), redirect_stdout(io.StringIO()):
            if corrupt or traversal:
                with self.assertRaises(RuntimeError):
                    godot.install()
                execute.assert_not_called()
                self.assertFalse(environment.exists())
            else:
                executable = godot.install()
                self.assertEqual(b'original test bytes; never execute', executable.read_bytes())
                execute.assert_called_once_with([str(executable), '--version'], check=True, timeout=30)
                self.assertIn(str(executable), environment.read_text(encoding='utf-8'))
            download.assert_called_once()
        return folder

    def test_pinned_direct_download_never_calls_metadata_api(self):
        self.run_install()

    def test_bad_checksum_never_extracts_or_executes(self):
        folder = self.run_install(corrupt=True)
        self.assertFalse((folder / 'engine').exists())

    def test_archive_escape_rejected_before_any_extraction(self):
        folder = self.run_install(traversal=True)
        self.assertFalse((self.root / 'escape.txt').exists())
        self.assertFalse((folder / 'engine').exists())

    def test_smoke_rejects_late_errors_even_after_success(self):
        marker = "ERATW_PLAYER_SMOKE:PASS (synthetic)\n"
        for diagnostic in ("ERROR: disposed", "SCRIPT ERROR: bug", "Unhandled exception: bug", "ERATW_PLAYER_SMOKE:FAIL late"):
            with self.subTest(diagnostic=diagnostic), self.assertRaises(RuntimeError):
                godot.validate_smoke(subprocess.CompletedProcess([], 0, marker, diagnostic))

    def test_smoke_requires_one_marker_and_zero_exit(self):
        marker = "ERATW_PLAYER_SMOKE:PASS (synthetic)\n"
        for output in ("", marker * 2):
            with self.assertRaises(RuntimeError):
                godot.validate_smoke(subprocess.CompletedProcess([], 0, output, ""))
        with self.assertRaises(subprocess.CalledProcessError):
            godot.validate_smoke(subprocess.CompletedProcess([], 1, marker, ""))

    def test_smoke_keeps_ordinary_warnings_visible_not_false_failures(self):
        godot.validate_smoke(subprocess.CompletedProcess([], 0,
            "ERATW_PLAYER_SMOKE:PASS (synthetic)\n", "WARNING: upstream diagnostic\n"))


if __name__ == '__main__': unittest.main()
