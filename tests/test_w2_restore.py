import unittest

from tools.compat.w2_restore import compare_restore


def frame(session, revision, day, *, epoch=0, slot=None):
    return {"SessionId": session, "Revision": revision, "RequestId": revision,
            "DecisionId": f"{session}-{revision}", "LoadEpoch": epoch, "LastLoadedSlot": slot,
            "SourceFile": "SCENE.ERB", "SourceLine": 5, "FunctionName": "ROOM", "InputType": "IntValue",
            "Choices": [{"Label": "Stay", "Value": "1"}], "World": {"Values": [
                {"Key": "day", "Available": True, "Variable": "DAY", "Indices": [0], "Value": day}]}}


class W2RestoreTests(unittest.TestCase):
    def setUp(self):
        self.saved, self.later = frame("a", 2, 7), frame("a", 3, 8)

    def run_case(self, restored):
        return compare_restore(self.saved, self.later, restored, slot=2, keys=["day"])

    def test_cold_restore_observes_yesterday_and_the_same_wait(self):
        report = self.run_case(frame("b", 1, 7, epoch=1, slot=2))
        self.assertTrue(report["passed"])
        self.assertTrue(report["cold"])
        self.assertEqual(["day"], report["changed_in_future"])

    def test_future_value_does_not_count_as_restore(self):
        report = self.run_case(frame("a", 5, 8, epoch=1, slot=2))
        self.assertFalse(report["passed"])
        self.assertEqual(["day"], report["mismatched_after_load"])

    def test_same_visible_wait_from_another_native_caller_is_inconclusive(self):
        site = {"File": "SCENE.ERB", "Line": 5, "Function": "ROOM"}
        origin = {"File": "TOP.ERB", "Line": 14, "Function": "ROUTE"}
        self.saved["WaitCallPath"] = [{"Callee": site, "ReturnSite": origin}]
        restored = frame("b", 1, 7, epoch=1, slot=2)
        restored["WaitCallPath"] = [{"Callee": site, "ReturnSite": {**origin, "Line": 21}}]
        with self.assertRaisesRegex(ValueError, "call paths do not match"):
            self.run_case(restored)
        restored["WaitCallPath"] = self.saved["WaitCallPath"]
        self.assertTrue(self.run_case(restored)["call_path_compared"])

    def test_correct_values_at_another_wait_are_inconclusive(self):
        with self.assertRaisesRegex(ValueError, "waits do not match"):
            self.run_case({**frame("b", 1, 7, epoch=1, slot=2), "SourceLine": 11})
