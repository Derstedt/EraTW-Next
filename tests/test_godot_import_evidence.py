import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class GodotImportEvidenceTests(unittest.TestCase):
    def run_probe(self, lines):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "job.log"
            log.write_text("\n".join(lines), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-m", "tools.ci.godot_import_evidence", str(log)],
                text=True, capture_output=True, check=True)
            output = json.loads(result.stdout)
            self.assertNotIn("private-example", result.stdout)
            return output

    def test_windows_wrapper_timeout_preserves_stage_but_not_paths(self):
        output = self.run_probe([
            r"2026-01-01T00:00:03.0000000Z subprocess.TimeoutExpired: Command '['C:\\private-example\\Godot_v4.7-stable_mono_win64_console.exe', '--headless', '--path', 'C:\\private-example', '--editor', '--import', '--quit']' timed out after 240.0 seconds",
            "2026-01-01T00:00:04.0000000Z RuntimeError: Godot exceeded the unchanged 240s limit:",
            "2026-01-01T00:00:05.0000000Z \x1b[92m[ DONE ]\x1b[39m reimport",
            "2026-01-01T00:00:06.0000000Z ERROR: EditorSettings not instantiated yet when getting setting \"export/android/shutdown_adb_on_exit\".",
        ])
        self.assertEqual(output, {"import_timeouts": [{"seconds": 240.0,
            "reimport_completed": True, "android_shutdown_warning": True}],
            "other_timeouts": 0})

    def test_warning_or_plain_text_does_not_identify_an_import_timeout(self):
        output = self.run_probe([
            "EditorSettings not instantiated: export/android/shutdown_adb_on_exit",
            "Running Godot --editor --import --quit",
            "subprocess.TimeoutExpired: Command '['Godot', '--headless', 'res://Play.tscn']' timed out after 45 seconds",
            "subprocess.TimeoutExpired: Command '['unrelated', '--editor', '--import', '--quit']' timed out after 240 seconds",
        ])
        self.assertEqual(output, {"import_timeouts": [], "other_timeouts": 2})

    def test_a_new_ci_step_cannot_attribute_a_later_warning_to_an_earlier_timeout(self):
        output = self.run_probe([
            "[ DONE ] reimport",
            "subprocess.TimeoutExpired: Command '['Godot', '--headless', '--editor', '--import', '--quit']' timed out after 240 seconds",
            "##[group]Run another check",
            'ERROR: EditorSettings not instantiated yet when getting setting "export/android/shutdown_adb_on_exit".',
        ])
        self.assertEqual(output, {"import_timeouts": [{"seconds": 240.0,
            "reimport_completed": True, "android_shutdown_warning": False}],
            "other_timeouts": 0})
