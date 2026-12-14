"""The smoke harness must reject errors even after the success marker."""
import json
import subprocess
import unittest

from tools.ci.native import validate_run


class NativeResultTests(unittest.TestCase):
    def result(self, *, stdout=None, stderr="", code=0):
        records = {
            "JOURNAL": {"burst": 1024},
            "SMOKE": {"expectedWelcome": "NEXT_READY"},
            "SHUTDOWN": {
                "nativeStopped": True, "processingStopped": True, "readerReleased": True
            },
        }
        if stdout is None:
            stdout = "\n".join(f"ERATW_NATIVE_{stage}:PASS {json.dumps(data)}"
                               for stage, data in records.items())
        return subprocess.CompletedProcess(["godot"], code, stdout, stderr)

    def test_clean_run(self):
        self.assertEqual(validate_run(self.result()), {"expectedWelcome": "NEXT_READY"})

    def test_late_error_after_pass_is_failure(self):
        # Reduced from the actual green CI log's shutdown regression.
        error = "ERROR: System.ObjectDisposedException: Cannot access a disposed object."
        for stream in ("stdout", "stderr"):
            result = self.result()
            setattr(result, stream, getattr(result, stream) + "\n" + error)
            with self.subTest(stream=stream), self.assertRaises(RuntimeError):
                validate_run(result)

    def test_script_error_and_failure_marker(self):
        for error in ("  SCRIPT ERROR: invalid call", "Unhandled exception. System.Exception",
                      "ERATW_NATIVE_SMOKE:FAIL cleanup failed"):
            with self.subTest(error=error), self.assertRaises(RuntimeError):
                validate_run(self.result(stderr=error))

    def test_each_stage_required_and_unique(self):
        lines = self.result().stdout.splitlines()
        for index in range(len(lines)):
            for output in ("\n".join(lines[:index] + lines[index + 1:]),
                           "\n".join(lines + [lines[index]])):
                with self.subTest(index=index, output=output), self.assertRaises(RuntimeError):
                    validate_run(self.result(stdout=output))

    def test_malformed_payload(self):
        for payload in ("not-json", "[]", "null"):
            output = self.result().stdout.replace('{"burst": 1024}', payload)
            with self.subTest(payload=payload), self.assertRaises((RuntimeError, ValueError)):
                validate_run(self.result(stdout=output))

    def test_shutdown_claims_must_be_true(self):
        for key in ("nativeStopped", "processingStopped", "readerReleased"):
            output = self.result().stdout.replace(f'"{key}": true', f'"{key}": false')
            with self.subTest(key=key), self.assertRaises(RuntimeError):
                validate_run(self.result(stdout=output))

    def test_nonzero_exit_cannot_be_overridden_by_pass(self):
        with self.assertRaises(subprocess.CalledProcessError):
            validate_run(self.result(code=1))

    def test_warnings_are_retained_but_not_classified_as_errors(self):
        result = self.result(stderr="WARNING: Nodes with non-equal opposite anchors.")
        validate_run(result)
        self.assertIn("WARNING:", result.stderr)


if __name__ == "__main__":
    unittest.main()
