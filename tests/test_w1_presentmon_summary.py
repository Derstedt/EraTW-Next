"""Synthetic capture rows only: these do not establish real hardware performance."""
import io
import unittest

from tools.ci.w1_presentmon_summary import summarize


def capture(data):
    return io.StringIO(data.strip() + "\n")


class PresentMonSummaryTests(unittest.TestCase):
    def test_modern_distinguishes_present_from_display_and_missing(self):
        source = capture("""
Application,ProcessID,SwapChainAddress,CPUStartQPCTime,MsBetweenPresents,DisplayedTime
hidden.exe,88,0xab,0,999,999
godot.exe,17,0xbb,0,16,16
godot.exe,17,0xbb,16,16,NA
godot.exe,17,0xbb,32,40,24
godot.exe,17,0xbb,72,0,NaN
""")
        report = summarize(source, pid=17, frame_budget_ms=20)
        self.assertEqual(report["rows"], 4)
        self.assertEqual(report["present_interval_ms"]["source_column"], "MsBetweenPresents")
        self.assertEqual(report["present_interval_ms"]["p95"], 40)
        self.assertEqual(report["present_interval_ms"]["samples"], 3)
        self.assertEqual(report["present_interval_ms"]["over_budget"], 1)
        self.assertEqual(report["display_duration_ms"]["source_column"], "DisplayedTime")
        self.assertEqual(report["display_duration_ms"]["samples"], 2)
        self.assertEqual(report["display_duration_ms"]["max"], 24)
        self.assertEqual(report["not_displayed_rows"], 1)

    def test_v1_missing_is_unavailable_not_zero(self):
        source = capture("""
ProcessID,SwapChainAddress,MsBetweenPresents,MsBetweenDisplayChange,Dropped
17,0xbb,11,NA,1
17,0xbb,12,,0
""")
        report = summarize(source, pid=17)
        self.assertEqual(report["display_duration_ms"]["source_column"], "MsBetweenDisplayChange")
        self.assertIsNone(report["display_duration_ms"]["p95"])
        self.assertEqual(report["display_duration_ms"]["samples"], 0)
        self.assertEqual(report["not_displayed_rows"], 1)
        self.assertEqual(report["not_displayed_known_rows"], 2)

    def test_explicit_chain_and_qpc_window_do_not_mix_unrelated_frames(self):
        csv = """
ProcessID,SwapChainAddress,CPUStartQPCTime,MsBetweenPresents,DisplayedTime
17,0x01,100,8,NA
17,0x02,140,300,30
17,0x01,150,16,NA
17,0x01,200,40,NA
"""
        with self.assertRaisesRegex(ValueError, "swap chain"):
            summarize(capture(csv), pid=17)
        report = summarize(capture(csv), pid=17, swap_chain="0x01", start_ms=125, end_ms=200)
        self.assertEqual(report["rows"], 1)
        self.assertEqual(report["present_interval_ms"]["max"], 16)
        self.assertIsNone(report["not_displayed_rows"])
        with self.assertRaisesRegex(ValueError, "start.*end"):
            summarize(capture(csv), pid=17, swap_chain="0x01", start_ms=200, end_ms=125)
        with self.assertRaisesRegex(ValueError, "CPUStartQPCTime"):
            summarize(capture("ProcessID,SwapChainAddress,MsBetweenPresents\n17,x,16"),
                      pid=17, start_ms=0, end_ms=100)
