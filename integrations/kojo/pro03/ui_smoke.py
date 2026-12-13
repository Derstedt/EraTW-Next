"""Actual Tk widget exercise against real CLI subprocesses and a neutral copy.

Run with a real display or existing xvfb-run. No mock service, browser, or VM.
The native OS folder dialog and human IME behavior are not exercised here.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import time
import tkinter as tk

from .__main__ import make_sample
from .panel import Panel


def exercise(capture=None) -> dict:
    record = {"scope": "03-K04 R1; actual Tk + existing CLI; original temporary sample",
              "not_tested": ["native OS folder dialog", "Windows/macOS", "human IME",
                             "kojo plugin", "VM"],
              "steps": []}
    with tempfile.TemporaryDirectory(prefix="pro03-ui-") as directory:
        workspace = make_sample(Path(directory) / "作者 副本")
        source = workspace / "ERB/LANTERN.ERB"
        original = source.read_bytes()
        digest = hashlib.sha256(original).hexdigest()
        window = tk.Tk()
        panel = Panel(window)

        def wait():
            deadline = time.monotonic() + 10
            while True:
                window.update()
                if not panel.busy:
                    window.update()
                    return
                if time.monotonic() >= deadline:
                    raise AssertionError("Real UI operation did not complete within 10 seconds.")
                time.sleep(0.01)

        def select(tree, key, event):
            tree.selection_set(key)
            tree.focus(key)
            tree.event_generate(event)
            wait()

        def snapshot(stage):
            window.update()
            if capture is not None:
                capture(stage, panel)

        try:
            panel.open_workspace(workspace)  # Same explicit selection as --workspace.
            wait()
            assert panel.last_error is None, str(panel.last_error)
            assert window.winfo_viewable() == 1
            assert len(panel.files) == 1
            record["steps"].append({"action": "explicit workspace -> real index",
                                    "files": len(panel.files), "service_exit": panel.client.last_returncode})

            panel.search.insert(0, "GREETING")
            window.update()
            candidates = [k for k in panel.nav_items if "-function-" in k]
            assert len(candidates) == 2, candidates
            select(panel.nav, candidates[0], "<<TreeviewSelect>>")
            assert panel.view is not None and panel.function == 0
            fragment_before = panel.view.fragment(0)
            assert fragment_before.startswith("@GREETING\r\n")
            assert fragment_before.endswith("RETURN 0\n")
            line = next(i for i in panel.view.span(0) if "夜色很好" in panel.view.lines[i].content)
            select(panel.source, f"line-{line}", "<<TreeviewSelect>>")
            assert panel.line == line
            snapshot("before")
            record["steps"].append({"action": "filter -> select complete first occurrence -> select line",
                                    "matching_occurrences": 2, "line": panel.view.lines[line].number,
                                    "complete_fragment_before": fragment_before})

            replacement = "PRINTL 星光正好，欢迎歇脚。🙂"
            panel.editor.delete(0, "end")
            panel.editor.insert(0, replacement)
            window.update()
            assert panel.dirty()
            panel.propose_button.invoke()
            wait()
            assert panel.last_error is None, str(panel.last_error)
            proposal = panel.last_proposal
            assert proposal is not None and proposal["changed"]
            displayed = panel.diff_text.get("1.0", "end-1c")
            assert displayed == proposal["diff"].replace("\r", "␍")
            assert replacement in displayed and "夜色很好" in displayed
            assert source.read_bytes() == original
            assert not (workspace / ".eratw-next").exists()
            panel.tabs.select(1)
            snapshot("after")
            panel.tabs.select(panel.diff_tab)
            snapshot("diff")
            record["steps"].append({"action": "real Entry Unicode edit -> invoke propose -> full diff",
                                    "service_exit": panel.client.last_returncode,
                                    "expected_revision": digest, "proposed_revision": proposal["revision"],
                                    "full_diff": proposal["diff"], "display_complete": True,
                                    "source_bytes_unchanged": True})

            assert panel.save_button.instate(["disabled"])
            assert panel.restore_button.instate(["disabled"])
            panel.save_button.invoke()
            panel.restore_button.invoke()
            assert source.read_bytes() == original
            record["steps"].append({"action": "invoke disabled save/restore controls",
                                    "save_enabled": False, "restore_enabled": False,
                                    "source_bytes_unchanged": True})

            external = original.replace("夜色很好".encode(), "外部已改".encode())
            source.write_bytes(external)  # Harness only: independent external edit.
            panel.propose_button.invoke()
            wait()
            assert panel.last_error is not None
            assert panel.last_error.code == "conflict"
            assert panel.last_error.returncode == 2
            assert panel.last_proposal is None
            assert panel.replacement.get() == replacement
            assert source.read_bytes() == external
            snapshot("conflict")
            record["steps"].append({"action": "external edit after proposal -> retry same UI proposal",
                                    "service_exit": 2, "error": "conflict",
                                    "old_proposal_invalidated": True, "buffer_retained": True,
                                    "external_bytes_preserved": True})

            panel.reset_button.invoke()
            window.update()
            assert not panel.dirty()
            assert source.read_bytes() == external  # Reset is not disk restore.
            record["steps"].append({"action": "reset unsaved buffer, not disk",
                                    "external_bytes_preserved": True})
            source.write_bytes(original)  # Harness reset; NEVER a claimed GUI restore.
            panel.propose_button.invoke()
            wait()
            assert panel.last_error is None and panel.last_proposal["changed"] is False
            assert panel.last_proposal["revision"] == digest
            record["steps"].append({"action": "harness resets fixture -> real UI no-op proposal",
                                    "service_exit": 0, "revision": digest,
                                    "not_a_gui_restore": True})

            select(panel.nav, candidates[1], "<<TreeviewSelect>>")
            assert panel.function == 1
            assert "第二处问候" in panel.view.fragment(1)
            assert "夜色很好" not in panel.view.fragment(1)
            record["steps"].append({"action": "select second same-named occurrence",
                                    "occurrence": 1, "correct_fragment": True})

            window.geometry("980x700")
            window.update()
            panel.panes.sashpos(0, 270)
            window.update()
            controls = (panel.propose_button, panel.reset_button, panel.save_button,
                        panel.restore_button, panel.editor, panel.tabs,
                        panel.boundary_label, panel.status_label)
            bounds = []
            for control in controls:
                x = control.winfo_rootx() - window.winfo_rootx()
                y = control.winfo_rooty() - window.winfo_rooty()
                w, h = control.winfo_width(), control.winfo_height()
                assert control.winfo_viewable() and w > 0 and h > 0
                assert 0 <= x and 0 <= y and x + w <= 980 and y + h <= 700
                bounds.append([x, y, w, h])
            snapshot("narrow")
            record["steps"].append({"action": "980x700 real window layout",
                                    "visible_controls": len(controls), "bounds": bounds})
            window.geometry("1320x860")
            window.update()
            panel.panes.sashpos(0, 300)
            window.update()

            panel.refresh_button.invoke()
            wait()
            source.write_bytes(external)
            select(panel.nav, "file-0-function-0", "<<TreeviewSelect>>")
            assert panel.last_error is not None and panel.last_error.code == "stale_index"
            assert panel.view is None  # Never silently remap old navigation offsets.
            assert source.read_bytes() == external
            record["steps"].append({"action": "external edit after index -> old candidate",
                                    "service_read_exit": 0, "ui_error": "stale_index",
                                    "old_position_not_rebound": True})
            source.write_bytes(original)  # Harness-only cleanup of original sample.
            assert source.read_bytes() == original
            assert not (workspace / ".eratw-next").exists()
            record.update(status="passed", original_sha256=digest, final_sha256=digest,
                          original_bytes=len(original),
                          original_crlf=original.count(b"\r\n"),
                          original_lone_cr=original.count(b"\r") - original.count(b"\r\n"),
                          original_lone_lf=original.count(b"\n") - original.count(b"\r\n"),
                          ui_visible=True, metadata_created=False)
        finally:
            panel.close(force=True)
    return record



def exercise_practice(capture=None) -> dict:
    """Drive real widgets and real Linux Tk confirmation dialogs; no service mocks."""
    record = {"scope": "03-K04 new neutral practice; real Tk + real CLI save/restore",
              "steps": [], "confirmation_dialogs": []}
    with tempfile.TemporaryDirectory(prefix="pro03-write-ui-") as directory:
        root = Path(directory) / "原创 练习"
        window = tk.Tk()
        panel = Panel(window)

        def wait():
            deadline = time.monotonic() + 10
            while True:
                window.update()
                if not panel.busy:
                    window.update()
                    return
                if time.monotonic() >= deadline:
                    raise AssertionError("Real practice operation exceeded 10 seconds.")
                time.sleep(0.01)

        def select(tree, key):
            tree.selection_set(key)
            tree.focus(key)
            tree.event_generate("<<TreeviewSelect>>")
            wait()

        def edit_and_propose():
            candidate = next(k for k in panel.nav_items if k.endswith("function-0"))
            select(panel.nav, candidate)
            line = next(i for i in panel.view.span(0) if "夜色很好" in panel.view.lines[i].content)
            select(panel.source, f"line-{line}")
            panel.editor.delete(0, "end")
            panel.editor.insert(0, "PRINTL 星光正好，欢迎歇脚。🙂")
            panel.propose_button.invoke()
            wait()
            assert panel.last_error is None, str(panel.last_error)
            assert panel.last_proposal and panel.last_proposal["changed"]

        def confirm(button, answer):
            # Tcl-backed messagebox is a real modal window on Linux, not a patched askyesno.
            selected = []
            deadline = time.monotonic() + 3
            def click():
                name = ".__tk__messagebox." + answer
                if window.tk.call("winfo", "exists", name):
                    record["confirmation_dialogs"].append({"widget": name, "answer": answer})
                    selected.append(answer)
                    window.tk.call(name, "invoke")
                elif time.monotonic() < deadline:
                    window.after(10, click)
                else:
                    # Release a broken dialog and fail rather than hang the test.
                    window.setvar("tk::Priv(button)", "no")
            window.after(10, click)
            button.invoke()
            assert selected == [answer], "Actual Tk modal confirmation was not reached"
            wait()

        def snapshot(name):
            window.update()
            if capture:
                capture(name, panel)

        try:
            panel.open_practice(root)
            wait()
            assert panel.client and panel.client.writable
            source = root / "ERB/LANTERN.ERB"
            original = source.read_bytes()
            original_sha = hashlib.sha256(original).hexdigest()
            edit_and_propose()
            proposed = panel.last_proposal["revision"]
            full_diff = panel.last_proposal["diff"]
            assert source.read_bytes() == original
            assert panel.save_button.instate(["!disabled"])
            record["steps"].append({"action": "new practice -> navigate -> Unicode -> complete diff",
                                    "before": original_sha, "proposed": proposed,
                                    "source_unchanged": True, "diff": full_diff})
            confirm(panel.save_button, "no")
            assert source.read_bytes() == original and not (root / ".eratw-next").exists()
            record["steps"].append({"action": "cancel actual save dialog", "source_unchanged": True})
            # An edit after review invalidates the save command immediately.
            reviewed = panel.replacement.get()
            panel.editor.insert("end", "!")
            assert panel.last_proposal is None and panel.save_button.instate(["disabled"])
            panel.editor.delete(0, "end")
            panel.editor.insert(0, reviewed)
            panel.propose_button.invoke()
            wait()
            external = original.replace("夜色很好".encode(), "外部已改".encode())
            source.write_bytes(external)  # Independent test writer only.
            confirm(panel.save_button, "yes")
            assert panel.last_error and panel.last_error.code == "conflict"
            assert panel.last_error.returncode == 2
            assert source.read_bytes() == external and panel.replacement.get() == reviewed
            assert panel.last_proposal is None
            snapshot("save-conflict")
            record["steps"].append({"action": "external change after diff -> actual save confirmation",
                                    "exit": 2, "code": "conflict", "external_preserved": True,
                                    "author_buffer_preserved": True})
            source.write_bytes(original)  # Harness resets its own external writer.
            panel.propose_button.invoke()
            wait()
            # Attempt close as soon as save has been dispatched, before receipt polling.
            original_submit = panel._submit
            close_results = []
            def submit(operation, callback, **fields):
                original_submit(operation, callback, **fields)
                if operation == "apply":
                    close_results.append(panel.close(force=True))
            panel._submit = submit
            confirm(panel.save_button, "yes")
            panel._submit = original_submit
            assert close_results == [False] and not panel.closed
            assert panel.last_error is None, str(panel.last_error)
            saved = source.read_bytes()
            assert hashlib.sha256(saved).hexdigest() == proposed
            assert panel.last_receipt["result"]["revision"] == proposed
            backup = root / panel.last_receipt["result"]["backup"]
            assert backup.read_bytes() == original
            assert original.count(b"\r") == saved.count(b"\r")
            assert original.count(b"\n") == saved.count(b"\n")
            assert panel.restore_button.instate(["!disabled"])
            snapshot("saved")
            record["steps"].append({"action": "confirm save -> real publication + backup",
                                    "exit": 0, "revision": proposed, "backup_revision": original_sha,
                                    "backup_exact": True, "close_during_write_refused": True})
            confirm(panel.restore_button, "no")
            assert source.read_bytes() == saved
            source.write_bytes(external)
            confirm(panel.restore_button, "yes")
            assert panel.last_error and panel.last_error.code == "conflict"
            assert source.read_bytes() == external
            record["steps"].append({"action": "cancel restore then external change -> restore refused",
                                    "exit": 2, "code": "conflict", "external_preserved": True})
            source.write_bytes(saved)
            confirm(panel.restore_button, "yes")
            assert panel.last_error is None, str(panel.last_error)
            assert source.read_bytes() == original
            assert panel.last_receipt["result"]["revision"] == original_sha
            assert panel.restore_fields is None
            snapshot("restored")
            record["steps"].append({"action": "confirm restore through existing CLI",
                                    "exit": 0, "revision": original_sha, "byte_exact": True})
            panel.recovery_button.invoke()
            wait()
            text = panel.receipt_text.get("1.0", "end-1c")
            records = json.loads(text)["recovery_records"]
            assert len(records["records"]) == 2 and not records["errors"]
            panel.open_workspace(root)
            wait()
            assert not panel.client.writable
            assert panel.save_button.instate(["disabled"])
            assert panel.restore_button.instate(["disabled"])
            assert source.read_bytes() == original
            record["steps"].append({"action": "inspect retained recovery records -> reopen read-only",
                                    "records": 2, "writable": False, "byte_exact": True})
            window.geometry("980x700")
            window.update()
            names = ["practice_button", "save_button", "restore_button", "recovery_button"]
            for name in names:
                widget = getattr(panel, name)
                assert widget.winfo_viewable()
                assert 0 <= widget.winfo_rootx() - window.winfo_rootx()
                assert widget.winfo_rootx() - window.winfo_rootx() + widget.winfo_width() <= window.winfo_width()
                assert widget.winfo_rooty() - window.winfo_rooty() + widget.winfo_height() <= window.winfo_height()
            record["steps"].append({"action": "980x700 practice controls visible", "controls": names})
        finally:
            panel.close(force=True)
    return record

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path, help="New JSON evidence file; never overwrite.")
    args = parser.parse_args()
    try:
        record = {"readonly": exercise(), "practice": exercise_practice()}
        text = json.dumps(record, ensure_ascii=False, indent=2)
        if args.record:
            with args.record.open("x", encoding="utf-8") as stream:
                stream.write(text + "\n")
        print(text)
        return 0
    except tk.TclError as error:
        print(f"BLOCKED: no usable Tk display: {error}", file=sys.stderr)
        return 2
    except (AssertionError, OSError) as error:
        print(f"FAILED: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
