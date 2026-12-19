"""03-K04 tests: real existing CLI, only new neutral temporary workspaces."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from integrations.kojo.pro03.__main__ import make_sample
from integrations.kojo.pro03.client import AuthorClient, PanelError, REPO, SourceView


class Pro03Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = make_sample(Path(self.temp.name) / "作者 副本")
        self.path = self.root / "ERB/LANTERN.ERB"
        self.original = self.path.read_bytes()
        self.client = AuthorClient(self.root)

    def tearDown(self):
        self.client.close()
        self.temp.cleanup()

    def read(self, path="ERB/LANTERN.ERB", encoding=None):
        return SourceView(self.client.request("read", path=path, encoding=encoding))

    def propose(self, view, line, replacement, path="ERB/LANTERN.ERB"):
        return self.client.request("propose", path=path, encoding=view.encoding,
                                   expected_revision=view.revision,
                                   edits=view.edit(line, replacement))

    def assert_unchanged(self):
        self.assertEqual(self.original, self.path.read_bytes())
        self.assertFalse((self.root / ".eratw-next").exists())

    def test_real_cli_unicode_proposal_is_complete_and_never_writes(self):
        index = self.client.request("index")
        self.assertEqual("lexical-only", index["validation"])
        view = self.read()
        line = next(i for i, row in enumerate(view.lines) if "夜色很好" in row.content)
        replacement = "PRINTL 星光正好，欢迎歇脚。🙂"
        result = self.propose(view, line, replacement)
        self.assertTrue(result["changed"])
        self.assertIn("-PRINTL 夜色很好，欢迎歇脚。\r\n", result["diff"])
        self.assertIn("+" + replacement + "\r\n", result["diff"])
        self.assertEqual("not-performed", result["syntax_validation"])
        edit, = view.edit(line, replacement)
        after = self.original[:edit["start"]] + edit["replacement"].encode("utf-8") + self.original[edit["end"]:]
        self.assertEqual(hashlib.sha256(after).hexdigest(), result["revision"])
        self.assertEqual(self.original[edit["start"]:edit["end"]].decode("utf-8"), edit["expected"])
        self.assertEqual(self.original.count(b"\r"), after.count(b"\r"))
        self.assertEqual(self.original.count(b"\n"), after.count(b"\n"))
        self.assertTrue(after.startswith(b"\xef\xbb\xbf"))
        self.assert_unchanged()

    def test_noop_preserves_revision_and_bytes(self):
        view = self.read()
        result = self.propose(view, 0, view.lines[0].content)
        self.assertFalse(result["changed"])
        self.assertEqual("", result["diff"])
        self.assertEqual(view.revision, result["revision"])
        self.assert_unchanged()

    def test_duplicate_functions_keep_occurrence_and_complete_fragment(self):
        view = self.read()
        self.assertEqual([("GREETING", 0), ("GREETING", 1), ("FAREWELL", 0)],
                         [(f["name"], f["occurrence"]) for f in view.functions])
        fragment = view.fragment(1)
        self.assertEqual("@GREETING\r\nPRINTL 第二处问候：请保留这句。\r\nRETURN 0\r\n", fragment)
        line = next(i for i in view.span(1) if view.lines[i].content.startswith("PRINTL"))
        edit, = view.edit(line, "PRINTL 第二处问候：只改这里🙂。")
        self.assertGreaterEqual(edit["start"], view.functions[1]["start"])
        self.assertLessEqual(edit["end"], view.functions[1]["end"])
        self.propose(view, line, "PRINTL 第二处问候：只改这里🙂。")
        self.assert_unchanged()

    def test_source_changed_after_proposal_rejects_stale_revision(self):
        view = self.read()
        line = next(i for i, row in enumerate(view.lines) if "夜色很好" in row.content)
        self.propose(view, line, "PRINTL 提议🙂")
        external = self.original.replace("夜色很好".encode(), "外部已改".encode())
        self.path.write_bytes(external)  # Test-only external editor, in a new copy.
        with self.assertRaises(PanelError) as caught:
            self.propose(view, line, "PRINTL 提议🙂")
        self.assertEqual(("conflict", 2), (caught.exception.code, caught.exception.returncode))
        self.assertEqual(external, self.path.read_bytes())
        self.assertFalse((self.root / ".eratw-next").exists())

    def test_all_mutating_operations_rejected_before_spawn(self):
        with patch("integrations.kojo.pro03.client.subprocess.Popen",
                   side_effect=AssertionError("writer must never start")):
            for operation in ("apply", "restore", "recover", "export"):
                with self.subTest(operation=operation), self.assertRaises(PanelError) as caught:
                    self.client.request(operation, path="ERB/LANTERN.ERB")
                self.assertEqual("read_only", caught.exception.code)
        self.assert_unchanged()

    def test_existing_service_rejects_path_escape(self):
        for path in ("../outside.erb", "/outside.erb", "a\\b.erb", ".eratw-next/private"):
            with self.subTest(path=path), self.assertRaises(PanelError) as caught:
                self.client.request("read", path=path)
            self.assertEqual(("path", 2), (caught.exception.code, caught.exception.returncode))
        self.assert_unchanged()

    def test_encoding_and_mixed_endings_use_byte_not_widget_offsets(self):
        for codec, bom in [("utf-8", b"\xef\xbb\xbf"), ("utf-16-le", b"\xff\xfe"),
                           ("utf-16-be", b"\xfe\xff"), ("cp932", b""),
                           ("shift_jis", b""), ("gbk", b"")]:
            with self.subTest(codec=codec):
                raw = bom + "@F\r\nPRINTL 朝\r; unchanged\nRETURN 0".encode(codec)
                path = self.root / "encoding.erb"
                path.write_bytes(raw)
                view = self.read("encoding.erb", codec)
                self.assertTrue(view.editable, view.reason)
                self.assertEqual(["CRLF", "CR", "LF", "EOF"], [line.ending_name for line in view.lines])
                edit, = view.edit(1, "PRINTL 夜")
                self.assertEqual("朝", edit["expected"])
                proposed = self.propose(view, 1, "PRINTL 夜", "encoding.erb")
                after = raw[:edit["start"]] + "夜".encode(codec) + raw[edit["end"]:]
                self.assertEqual(hashlib.sha256(after).hexdigest(), proposed["revision"])
                self.assertEqual(raw, path.read_bytes())

    def test_unencodable_unicode_is_rejected_without_replacing(self):
        raw = b"@F\r\nPRINTL hello\r\n"
        path = self.root / "legacy.erb"
        path.write_bytes(raw)
        view = self.read("legacy.erb", "cp932")
        with self.assertRaises(PanelError) as caught:
            self.propose(view, 1, "PRINTL 🙂", "legacy.erb")
        self.assertEqual(("encoding", 2), (caught.exception.code, caught.exception.returncode))
        self.assertEqual(raw, path.read_bytes())

    def test_noncanonical_cp932_remains_readonly_not_reencoded(self):
        raw = b"@F\r\nPRINTL \x87\x90\r\n"
        path = self.root / "legacy.erb"
        path.write_bytes(raw)
        view = self.read("legacy.erb", "cp932")
        self.assertFalse(view.editable)
        self.assertTrue(view.fragment(0).startswith("@F\r\n"))
        with self.assertRaises(PanelError) as caught:
            view.edit(1, "PRINTL x")
        self.assertEqual("byte_mapping", caught.exception.code)
        self.assertEqual(raw, path.read_bytes())

    def test_multiline_replacement_is_explicitly_out_of_scope(self):
        view = self.read()
        for replacement in ("a\nb", "a\rb", "a\r\nb"):
            with self.subTest(replacement=replacement), self.assertRaises(PanelError) as caught:
                view.edit(0, replacement)
            self.assertEqual("single_line", caught.exception.code)
        self.assert_unchanged()

    def test_sample_destination_is_never_overwritten(self):
        with self.assertRaises(FileExistsError):
            make_sample(self.root)
        self.assert_unchanged()

    def test_no_write_unlock_command_line_option(self):
        proc = subprocess.run(
            [sys.executable, "-S", "-m", "integrations.kojo.pro03",
             "--workspace", str(self.root), "--allow-write"],
            cwd=REPO, capture_output=True, text=True, encoding="utf-8", timeout=10)
        self.assertEqual(2, proc.returncode)
        self.assertIn("unrecognized arguments", proc.stderr)
        self.assert_unchanged()

    def test_no_function_and_unicode_separator_are_still_viewable(self):
        raw = "; no function\u2028not a newline\r\nPRINTL text".encode()
        (self.root / "plain.erb").write_bytes(raw)
        view = self.read("plain.erb")
        self.assertEqual([], view.functions)
        self.assertEqual(2, len(view.lines))
        self.assertEqual(raw.decode(), view.fragment(None))

    def test_large_single_line_diff_is_not_truncated(self):
        old = "x" * 6000 + "旧" + "y" * 6000
        raw = ("@F\nPRINTL " + old + "\nRETURN 0\n").encode()
        (self.root / "long.erb").write_bytes(raw)
        view = self.read("long.erb")
        replacement = "PRINTL " + old.replace("旧", "新🙂")
        result = self.propose(view, 1, replacement, "long.erb")
        self.assertIn("-PRINTL " + old + "\n", result["diff"])
        self.assertIn("+" + replacement + "\n", result["diff"])
        self.assertGreater(len(result["diff"]), 24000)
        self.assertEqual(raw, (self.root / "long.erb").read_bytes())


class Pro03PracticeTests(unittest.TestCase):
    def test_real_save_conflicts_restore_and_reopen_readonly(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "练习 副本"
            client = AuthorClient.new_practice(root)
            source = root / "ERB/LANTERN.ERB"
            original = source.read_bytes()
            try:
                view = SourceView(client.request("read", path="ERB/LANTERN.ERB"))
                line = next(i for i, row in enumerate(view.lines) if "夜色很好" in row.content)
                fields = dict(path="ERB/LANTERN.ERB", encoding=view.encoding,
                              expected_revision=view.revision,
                              edits=view.edit(line, "PRINTL 欢迎再次来访🙂"))
                proposal = client.request("propose", **fields)
                self.assertEqual(original, source.read_bytes())
                external = original.replace("夜色很好".encode(), "外部已改".encode())
                source.write_bytes(external)  # Test-only external writer in new copy.
                with self.assertRaises(PanelError) as caught:
                    client.request("apply", **fields)
                self.assertEqual(("conflict", 2), (caught.exception.code, caught.exception.returncode))
                self.assertEqual(external, source.read_bytes())
                source.write_bytes(original)  # Harness restores its own precondition.
                saved = client.request("apply", **fields)
                after = source.read_bytes()
                self.assertEqual(proposal["revision"], saved["revision"])
                self.assertEqual(saved["revision"], hashlib.sha256(after).hexdigest())
                self.assertEqual(original, (root / saved["backup"]).read_bytes())
                self.assertEqual(original.count(b"\r"), after.count(b"\r"))
                self.assertEqual(original.count(b"\n"), after.count(b"\n"))
                restore = dict(path=fields["path"], expected_revision=saved["revision"],
                               backup_revision=view.revision, encoding=view.encoding)
                source.write_bytes(external)
                with self.assertRaises(PanelError) as caught:
                    client.request("restore", **restore)
                self.assertEqual(("conflict", 2), (caught.exception.code, caught.exception.returncode))
                self.assertEqual(external, source.read_bytes())
                source.write_bytes(after)
                result = client.request("restore", **restore)
                self.assertEqual(view.revision, result["revision"])
                self.assertEqual(original, source.read_bytes())
                records = client.request("recoveries", path=fields["path"])
                self.assertEqual(2, len(records["records"]))
                self.assertEqual([], records["errors"])
                noop = client.request("apply", path=fields["path"],
                                      expected_revision=view.revision, edits=[])
                self.assertFalse(noop["changed"])
                self.assertIsNone(noop["backup"])
                for operation, path in [("apply", "another.erb"), ("export", "ERB/LANTERN.ERB"),
                                        ("recover", "ERB/LANTERN.ERB")]:
                    with self.subTest(operation=operation, path=path), self.assertRaises(PanelError):
                        client.request(operation, path=path)
                with self.assertRaises(FileExistsError):
                    AuthorClient.new_practice(root)
            finally:
                self.assertTrue(client.close())
            reopened = AuthorClient(root)
            try:
                self.assertFalse(reopened.writable)
                with self.assertRaises(PanelError) as caught:
                    reopened.request("apply", **fields)
                self.assertEqual("read_only", caught.exception.code)
                self.assertEqual(original, source.read_bytes())
            finally:
                reopened.close()

    def test_writer_error_details_timeout_and_close_policy(self):
        # Protocol/lifecycle fault injection only, not evidence of filesystem writes.
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as directory:
            client = AuthorClient.new_practice(Path(directory) / "practice")
            details = {"recovery_id": "a" * 32, "path": "ERB/LANTERN.ERB"}
            cases = [(json.dumps({"ok": False, "error": {"code": "conflict_after_publish",
                      "message": "Both versions retained", "details": details}}),
                      "conflict_after_publish"), ("not-json", "write_uncertain"),
                     (None, "write_uncertain")]
            for output, code in cases:
                process = Mock(returncode=2)
                process.poll.return_value = None
                def communicate(_request=None, timeout=None):
                    if timeout is not None:
                        self.assertFalse(client.close())
                        process.kill.assert_not_called()
                        if output is None:
                            raise subprocess.TimeoutExpired("synthetic author CLI", timeout)
                    return output or "", ""
                process.communicate.side_effect = communicate
                with self.subTest(code=code, output=output), patch(
                        "integrations.kojo.pro03.client.subprocess.Popen", return_value=process):
                    with self.assertRaises(PanelError) as caught:
                        client.request("apply", path="ERB/LANTERN.ERB", expected_revision="0" * 64, edits=[])
                    self.assertEqual(code, caught.exception.code)
                    self.assertIsNotNone(caught.exception.details)
                    if code == "conflict_after_publish":
                        self.assertEqual(details, caught.exception.details)
            self.assertTrue(client.close())


class Pro03LifecycleTests(unittest.TestCase):
    """State-machine fault injection; actual windows remain the ui_smoke evidence."""
    def test_panel_timer_ownership_close_and_nested_reply(self):
        import queue
        import tkinter as tk
        from types import SimpleNamespace
        from unittest.mock import Mock, call
        from integrations.kojo.pro03.panel import Panel

        def panel():
            value = Panel.__new__(Panel)
            value.window, value.status, value.client = Mock(), Mock(), Mock()
            value.client.close.return_value = True
            value._poll_after, value._layout_after = "poll", "layout"
            value.closed = value.busy = False
            value.pending_operation = "read"
            value._sync = Mock()
            value._discard_ok = Mock(return_value=True)
            value._replies = queue.Queue()
            return value

        for mode in ("close", "destroy", "child-destroy", "cancel", "writer", "nested-writer"):
            with self.subTest(mode=mode):
                value = panel()
                if mode == "destroy":
                    value._destroyed(SimpleNamespace(widget=value.window))
                elif mode == "child-destroy":
                    value._destroyed(SimpleNamespace(widget=object()))
                else:
                    if mode == "cancel":
                        value._discard_ok.return_value = False
                    if mode == "writer":
                        value.busy, value.pending_operation = True, "apply"
                    if mode == "nested-writer":
                        def start_write():
                            value.busy, value.pending_operation = True, "restore"
                            return True
                        value._discard_ok.side_effect = start_write
                    value.close(force=(mode == "writer"))
                if mode in {"close", "destroy"}:
                    self.assertTrue(value.closed)
                    self.assertEqual([call("layout"), call("poll")], value.window.after_cancel.call_args_list)
                    self.assertIsNone(value._poll_after)
                    self.assertIsNone(value._layout_after)
                    self.assertTrue(value.close(force=True))  # Idempotent, no new Tk calls.
                    self.assertEqual(2, value.window.after_cancel.call_count)
                    with patch("integrations.kojo.pro03.panel.threading.Thread") as thread:
                        value._submit("read", lambda _: None)
                        thread.assert_not_called()
                else:
                    self.assertFalse(value.closed)
                    value.window.after_cancel.assert_not_called()
                    value.window.destroy.assert_not_called()
                    value.client.close.assert_not_called()

        value = panel()
        value.busy = True
        value._replies.put((lambda result: value.close(force=True), {}, None))
        value._poll()  # Closing inside the reply must not schedule another poll.
        self.assertTrue(value.closed)
        value.window.after.assert_not_called()
        value._sync.assert_not_called()
        self.assertEqual([call("layout")], value.window.after_cancel.call_args_list)
        value._poll()
        value.window.after.assert_not_called()

        value = panel()
        def bad_callback(result):
            raise tk.TclError("original callback failure")
        value._replies.put((bad_callback, {}, None))
        with self.assertRaisesRegex(tk.TclError, "original callback failure"):
            value._poll()
        value.window.after.assert_not_called()  # Do not hide/retry a Tcl error.
        value.window.after_cancel.side_effect = tk.TclError("cancel failed")
        with self.assertRaisesRegex(tk.TclError, "cancel failed"):
            value.close(force=True)

        # A discard modal can destroy its owner before returning False.
        for action in ("navigate", "line"):
            with self.subTest(nested_close=action):
                value = panel()
                value.nav, value.source, value.view = Mock(), Mock(), Mock()
                value.nav.selection.return_value = ["new"]
                value.source.selection.return_value = ["line-2"]
                value.current_nav, value.line = "old", 1
                def destroy_in_modal():
                    value.closed = True
                    return False
                value._discard_ok.side_effect = destroy_in_modal
                (value._navigate if action == "navigate" else value._select_line)()
                value.nav.exists.assert_not_called()
                value.nav.selection_set.assert_not_called()
                value.source.selection_set.assert_not_called()

        value = panel()
        value.closed = True
        with patch("integrations.kojo.pro03.panel.AuthorClient") as client:
            value.open_practice(Path("never-created"))
            value.open_workspace(Path("never-opened"))
            client.assert_not_called()
            client.new_practice.assert_not_called()

    def test_confirmation_backend_cancellation_timeout_and_error(self):
        import contextlib
        import io
        import tkinter as tk
        from types import SimpleNamespace
        from unittest.mock import MagicMock, Mock, call
        from integrations.kojo.pro03.ui_smoke import _Confirmation, SmokeBlocked

        def make(backend="x11", *, owner=".", title="确认写入原创练习稿", manual=False):
            timers, record = {}, []
            window = MagicMock()
            window.__str__.return_value = "."
            def after(delay, callback):
                handle = f"timer-{len(timers)}"
                timers[handle] = callback
                return handle
            window.after.side_effect = after
            window.after_cancel.side_effect = lambda handle: timers.pop(handle)
            def tcl(*args):
                if args == ("tk", "windowingsystem"):
                    return backend
                if args[:2] == ("winfo", "exists"):
                    return 1
                if args[:2] == ("wm", "transient"):
                    return owner
                if args[:2] == ("wm", "title"):
                    return title
                if args == (".__tk__messagebox.yes", "invoke"):
                    return None
                raise AssertionError(args)
            window.tk.call.side_effect = tcl
            button = Mock()
            panel = SimpleNamespace(window=window, closed=False, save_button=button)
            def close(force=False):
                panel.closed = True
                return True
            panel.close = Mock(side_effect=close)
            def drive():
                for _ in range(3):
                    if not timers:
                        break
                    handle = next(iter(timers))
                    timers.pop(handle)()
            button.invoke.side_effect = drive
            driver = _Confirmation(panel, button, "yes", record, manual=manual)
            return driver, panel, timers, record

        for backend in ("win32", "aqua"):
            with self.subTest(backend=backend):
                driver, panel, timers, record = make(backend)
                with self.assertRaisesRegex(SmokeBlocked, "manual-confirmations"):
                    driver.run()
                panel.save_button.invoke.assert_not_called()
                panel.window.after.assert_not_called()
                self.assertFalse(timers)
                self.assertFalse(record)
                driver, panel, timers, record = make(backend, manual=True)
                with contextlib.redirect_stderr(io.StringIO()) as prompts:
                    driver.run()  # Boundary double, NOT evidence of a native-window click.
                self.assertIn("MANUAL", prompts.getvalue())
                self.assertEqual("manual", record[0]["mode"])
                self.assertNotIn("answer", record[0])
                panel.window.after.assert_not_called()

        driver, panel, timers, record = make()
        driver.run()
        self.assertEqual("x11-owned-dialog", record[0]["mode"])
        self.assertFalse(timers)
        self.assertIsNone(driver.handle)
        self.assertFalse(driver.active)
        self.assertIn(call(".__tk__messagebox.yes", "invoke"), panel.window.tk.call.call_args_list)

        for mode in ("early-return", "destroyed", "wrong-owner", "wrong-title", "tcl-error"):
            with self.subTest(mode=mode):
                driver, panel, timers, record = make(
                    owner=".other" if mode == "wrong-owner" else ".",
                    title="unrelated" if mode == "wrong-title" else "确认写入原创练习稿")
                if mode == "early-return":
                    panel.save_button.invoke.side_effect = lambda: None
                elif mode == "destroyed":
                    drive = panel.save_button.invoke.side_effect
                    def destroy_then_drive():
                        panel.closed = True
                        drive()
                    panel.save_button.invoke.side_effect = destroy_then_drive
                elif mode == "tcl-error":
                    original_call = panel.window.tk.call.side_effect
                    def broken_call(*args):
                        if args[:2] == ("winfo", "exists"):
                            raise tk.TclError("original dialog error")
                        return original_call(*args)
                    panel.window.tk.call.side_effect = broken_call
                error = tk.TclError if mode == "tcl-error" else AssertionError
                with patch("integrations.kojo.pro03.ui_smoke.time.monotonic", side_effect=[0, 0, 4]), \
                        self.assertRaises(error):
                    driver.run()
                self.assertFalse(timers)
                self.assertFalse(driver.active)
                self.assertIsNone(driver.handle)
                self.assertFalse(record)
                self.assertNotIn(call(".__tk__messagebox.yes", "invoke"), panel.window.tk.call.call_args_list)


        # A Tcl failure after startup must never be mislabeled as a missing display.
        from integrations.kojo.pro03 import ui_smoke
        for error, expected in ((tk.TclError("late Tcl failure"), 1),
                                (SmokeBlocked("no display"), 2)):
            with self.subTest(error=type(error).__name__), \
                    patch.object(ui_smoke, "exercise", side_effect=error), \
                    patch.object(sys, "argv", ["ui_smoke"]), \
                    contextlib.redirect_stderr(io.StringIO()) as output:
                self.assertEqual(expected, ui_smoke.main())
            self.assertIn("FAILED:" if expected == 1 else "BLOCKED:", output.getvalue())


if __name__ == "__main__":
    unittest.main()
