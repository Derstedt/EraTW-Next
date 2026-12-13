"""Offline driver checks only; synthetic DTOs are NOT ERB/VM acceptance."""
from __future__ import annotations
import contextlib
import copy
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from tools.ci import w2_day as w2


def synthetic_frame():
    """Test decoder/validator failures without pretending to execute game rules."""
    position = dict(Day=1, Time=420, Area=0, Room=53)
    return {
        "SessionId": "synthetic-only", "RequestId": 5, "Revision": 9, "DecisionId": "synthetic-d",
        "InputType": "IntValue", "TimeoutMs": 0,
        "World": {"CharacterCount": 3, "Values": [
            {**watch, "Available": True, "Value": w2.INITIAL[watch["Key"]], "Error": None}
            for watch in w2.WATCHES]},
        "Choices": [{"Value": value, "Source": {"Function": "SHOW_USERCOM"}}
                    for value in ("500", "300", "402", "600", "610", "611")],
        "Region": {"Status": "observed", "ProfileId": w2.PROFILE, "Current": position,
                   "Action": {"Function": "COM300", "Progress": "function-returned",
                              "After": {"Spirit": 81}, "FollowingRequestId": 5,
                              "FollowingTrainWait": {"Spirit": 80, "Energy": 100,
                                                     "Position": position}}},
    }


class DriverChecks(unittest.TestCase):
    def test_native_watch_decoder_positive_and_missing_evidence(self):
        frame = synthetic_frame()
        self.assertEqual(w2.snapshot(frame), w2.INITIAL)
        changes = [
            lambda f: f["World"]["Values"].pop(),
            lambda f: f["World"]["Values"].append(copy.deepcopy(f["World"]["Values"][0])),
            lambda f: f["World"]["Values"][0].update(Available=False, Value=None),
            lambda f: f["World"]["Values"][0].update(Value=True),
            lambda f: f["World"]["Values"][0].update(Indices=[4]),
            lambda f: f["Region"]["Current"].update(Time=999),
            lambda f: f["Region"].update(Status="unavailable"),
        ]
        for change in changes:
            with self.subTest(change=changes.index(change)):
                altered = copy.deepcopy(frame)
                change(altered)
                with self.assertRaises(AssertionError):
                    w2.snapshot(altered)

    def test_command_return_cannot_substitute_for_following_train_wait(self):
        frame = synthetic_frame()
        w2.settlement(frame, "COM300", final=True)
        frame["Region"]["Action"]["FollowingTrainWait"] = None
        frame["Region"]["Action"]["FollowingRequestId"] = None
        # The genuine intermediate position is permitted only as intermediate.
        w2.settlement(frame, "COM300", final=False)
        with self.assertRaisesRegex(AssertionError, "After is not a substitute"):
            w2.settlement(frame, "COM300", final=True)
        frame = synthetic_frame()
        frame["Region"]["Action"]["FollowingRequestId"] = 4
        with self.assertRaises(AssertionError):
            w2.settlement(frame, "COM300", final=True)
        with self.assertRaises(AssertionError):
            w2.settlement(synthetic_frame(), "COM300", final=False)

    def test_first_failed_observation_is_preserved(self):
        frame = synthetic_frame()
        report = {"observations": []}
        with self.assertRaises(AssertionError):
            w2.note(report, "mutated-money", frame, {**w2.INITIAL, "balance": 9})
        self.assertEqual(report["observations"][0]["stage"], "mutated-money")
        self.assertEqual(report["observations"][0]["frame"]["World"], frame["World"])

    def test_input_is_displayed_once_no_retry_and_old_identity_refused(self):
        frame, process, client = synthetic_frame(), mock.Mock(), mock.Mock()
        report = {"inputs": []}
        session = w2.Session(process, client, report)
        client.submit.return_value = {"queued": True}
        session.send(frame, "300")
        client.submit.assert_called_once_with(frame, "300")
        with self.assertRaises(AssertionError):
            session.send(frame, "999")
        self.assertEqual(client.submit.call_count, 1)
        client.submit.side_effect = ConnectionError("unknown delivery")
        with self.assertRaises(ConnectionError):
            session.send(frame, "300")
        self.assertEqual(client.submit.call_count, 2)  # one call, never an automatic retry
        client.submit.side_effect = None
        client.submit.return_value = {"queued": False}
        client.observe.return_value = {"frame": frame}
        session.rejected_old({**frame, "RequestId": 1}, frame, "300")
        client.submit.return_value = {"queued": True}
        with self.assertRaisesRegex(AssertionError, "Old or duplicate"):
            session.rejected_old({**frame, "RequestId": 1}, frame, "300")

    def test_prepare_is_minimal_and_does_not_change_source_bytes(self):
        originals = [ROOT / "tests/fixtures/region_native" / name
                     for name in ("MAIN.ERB", "DIM.ERH", "Chara0.csv", "Chara1.csv")]
        originals += list(w2.FIXTURE.glob("*.ERB")) + list(w2.FIXTURE.glob("*.csv"))
        hashes = {p: w2.digest(p) for p in originals}
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            game, profile, watch, sources = w2.prepare(folder)
            self.assertEqual(len(sources), 7)
            self.assertEqual(len(list(game.rglob("*.*"))), 7)
            self.assertEqual(json.loads(watch.read_text()), w2.WATCHES)
            self.assertEqual(json.loads(profile.read_text())["Files"],
                             {"ERB/MAIN.ERB": w2.digest(game / "ERB/MAIN.ERB")})
            self.assertTrue(all(w2.digest(game / relative) == value for relative, value in sources.items()))
            with self.assertRaises(FileExistsError):
                w2.prepare(folder)
            self.assertFalse(list(game.rglob("*.sav")))
        self.assertEqual({p: w2.digest(p) for p in originals}, hashes)

    def test_blocked_and_failed_cli_never_emit_native_pass(self):
        output = io.StringIO()
        with mock.patch.dict(os.environ, {}, clear=True), \
             mock.patch.object(w2.shutil, "which", return_value=None), \
             mock.patch.object(w2.subprocess, "Popen") as launch, \
             contextlib.redirect_stdout(output):
            code = w2.main(["/nonexistent-original-only-test-project"])
        self.assertEqual(code, 2)
        launch.assert_not_called()
        text = output.getvalue()
        self.assertTrue(text.startswith("ERATW_W2:BLOCKED "))
        self.assertNotIn(":PASS", text)
        report = json.loads(text.split(" ", 1)[1])
        self.assertFalse(report["actualVm"])
        self.assertEqual(report["observations"], [])
        output = io.StringIO()
        with mock.patch.object(w2, "run", side_effect=AssertionError("synthetic mismatch")), \
             contextlib.redirect_stdout(output):
            self.assertEqual(w2.main(["."]), 1)
        self.assertTrue(output.getvalue().startswith("ERATW_W2:FAIL "))
        self.assertNotIn(":PASS", output.getvalue())

    def test_w1_requires_exit_and_real_cold_restore_marker(self):
        for code, text, accepted in (
                (0, "", False),
                (1, "ERATW_W1_COLD_RESTORE:PASS processes=2", False),
                (0, "ERROR: missing runtime asset\nERATW_W1_COLD_RESTORE:PASS processes=2", False),
                (0, "ERATW_W1_COLD_RESTORE:PASS processes=2", True)):
            with self.subTest(code=code, marker=bool(text)), tempfile.TemporaryDirectory() as name:
                def child(*args, stdout, **kwargs):
                    stdout.write(text)
                    return subprocess.CompletedProcess(args[0], code)
                report = {"w1": {}}
                with mock.patch.object(w2.subprocess, "run", side_effect=child):
                    if accepted:
                        w2.w1(Path(name), Path(name), report, "synthetic")
                    else:
                        with self.assertRaises(AssertionError):
                            w2.w1(Path(name), Path(name), report, "synthetic")
                self.assertEqual(report["w1"]["synthetic"]["exitCode"], code)


if __name__ == "__main__":
    unittest.main()
