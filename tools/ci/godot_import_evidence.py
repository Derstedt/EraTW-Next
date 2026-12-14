"""Read one saved CI job log without contacting GitHub or changing any gate."""
from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path, PureWindowsPath
import re
from typing import Iterable

_ANSI = re.compile(r"\x1b\[[\d;]*[A-Za-z]")
_STAMP = re.compile(r"^\d{4}-\d\d-\d\dT[\d:.]+Z\s?")
_TIMEOUT = re.compile(
    r"^subprocess\.TimeoutExpired: Command '(\[.{0,4096}\])' timed out after ([0-9]+(?:\.[0-9]+)?) seconds$")
_EDITOR = re.compile(r"godot(?:_v[\w.\-]+)?(?:\.exe)?", re.IGNORECASE)
_CAPTURED_TAIL = re.compile(r"^RuntimeError: .* exceeded the unchanged \d+s limit:$")
_REIMPORT = re.compile(r"^\[\s*DONE\s*\]\s*reimport\s*$")
_SHUTDOWN_SETTING = 'ERROR: EditorSettings not instantiated yet when getting setting "export/android/shutdown_adb_on_exit".'


def _is_editor_import(command: str) -> bool:
    try:
        argv = ast.literal_eval(command)
    except (ValueError, SyntaxError, RecursionError):
        return False
    return (isinstance(argv, list) and bool(argv)
            and all(isinstance(value, str) for value in argv)
            and _EDITOR.fullmatch(PureWindowsPath(argv[0]).name) is not None
            and {"--headless", "--editor", "--import", "--quit"}.issubset(argv))


def summarize(log: Iterable[str]) -> dict:
    imports: list[dict] = []
    other_timeouts = 0
    last = None
    reimport = warning = captured = False
    for raw in log:
        line = _STAMP.sub("", _ANSI.sub("", raw)).strip()
        match = _TIMEOUT.fullmatch(line)
        if match:
            if _is_editor_import(match[1]):
                last = {"seconds": float(match[2]), "reimport_completed": reimport,
                        "android_shutdown_warning": warning}
                imports.append(last)
            else:
                last = None
                other_timeouts += 1
            reimport = warning = captured = False
        elif _CAPTURED_TAIL.fullmatch(line) and last is not None:
            # verify_native prints its captured child output after re-raising
            # the original Python timeout. Only consider consecutive child
            # diagnostics before a new test/step boundary.
            captured = True
        elif line.startswith(("##[", "======", "------", "Ran ", "FAILED", "OK", "test_", "ERROR: test_")):
            last = None
            reimport = warning = captured = False
        elif _REIMPORT.fullmatch(line):
            reimport = True
            if captured and last is not None:
                last["reimport_completed"] = True
        elif line == _SHUTDOWN_SETTING:
            warning = True
            if captured and last is not None:
                last["android_shutdown_warning"] = True
    return {"import_timeouts": imports, "other_timeouts": other_timeouts}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path, help="Text log from one CI job (not a ZIP archive).")
    args = parser.parse_args()
    with args.log.open(encoding="utf-8-sig", errors="replace") as log:
        print(json.dumps(summarize(log), ensure_ascii=False))


if __name__ == "__main__":
    main()
