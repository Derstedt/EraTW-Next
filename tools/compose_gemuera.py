#!/usr/bin/env python3
"""Compose an exact upstream checkout with the original, reviewable Next overlay.

Only managed build files are written. Re-running is idempotent; edited managed
files are not overwritten. This is not a game/mod importer.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

PIN = "ff3ce7e090f33c8f935878765e345e9cf1b8904c"
THREAD = "Scripts/EmueraThread.cs"
PRINT = "Scripts/Emuera/GameView/EmueraConsole.Print.cs"
HOST = "Scripts/EmueraMain.cs"
MANIFEST = ".next-overlay.json"


def replace_once(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        raise ValueError(f"Upstream hook must match exactly once: {old[:100]!r}")
    return text.replace(old, new, 1)


def replace_between(text: str, start: str, end: str, replacement: str) -> str:
    if text.count(start) != 1 or text.count(end) != 1:
        raise ValueError("Native method boundary is not unique.")
    a, b = text.index(start), text.index(end)
    if b <= a:
        raise ValueError("Native method boundaries are reversed.")
    return text[:a] + replacement + text[b:]


def patch_thread(text: str) -> str:
    text = replace_once(text, "public class EmueraThread", "public partial class EmueraThread")
    text = replace_once(text, "sealed class PendingInput", "sealed partial class PendingInput")
    text = replace_once(text, "void Work()\n\t{", """void Work()
\t{
        System.Exception nextError = null;
        try { EraTW.Next.GEmuera.NextBridge.Begin(); WorkCore(); }
        catch (System.Exception error) when (EraTW.Next.GEmuera.NextBridge.Enabled)
        { nextError = error; }
        finally { EraTW.Next.GEmuera.NextBridge.End(nextError); }
\t}

    void WorkCore()
\t{""")
    # Mailbox initialization MUST precede the first advertised input request.
    marker = "ClearPendingInput();\n\t\tvar console = MinorShift.Emuera.GlobalStatic.Console;"
    text = replace_once(text, marker, marker +
        "\n        EraTW.Next.GEmuera.NextBridge.Publish(console, true);")
    text = replace_once(text, "if(console.IsWaitingInput)",
        "if(console.IsWaitingInput && NextInputMatches(nextInput, console))")
    marker = '\t\t\t\t\tGodot.GD.PrintErr("[EmueraThread] Timer.Update failed: " + ex);\n\t\t\t\t}'
    text = replace_once(text, marker, marker + "\n                EraTW.Next.GEmuera.NextBridge.Publish(console);")
    marker = "\t\t\t\tpendingInput = null;\n\t\t}\n\t}\n\n\tvoid ClearPendingInput"
    text = replace_once(text, marker,
        "\t\t\t\tpendingInput = null;\n\t\t}\n"
        "        EraTW.Next.GEmuera.NextBridge.Publish(MinorShift.Emuera.GlobalStatic.Console, true);\n"
        "\t}\n\n\tvoid ClearPendingInput")
    # Never hold lifecycleGate while joining: a running timer/input publisher
    # may need SignalInputEvent(), which acquires that very gate.
    text = replace_between(text, "\tpublic void End()\n", "\n\t/// <summary>\n\t/// Lifecycle state",
        """\tpublic void End()
\t{
        Thread stoppingWorker;
        lock (lifecycleGate)
        {
            if (!running && thread == null) return;
            running = false;
            inputEvent?.Set();
            stoppingWorker = thread;
        }
        if (stoppingWorker != null)
            LegacyThreadQuiescence.WaitForStopOrThrow(stoppingWorker,
                TimeSpan.FromMilliseconds(StopJoinTimeoutMilliseconds), "ending the legacy session");
        lock (lifecycleGate)
        {
            // A new worker may start only after the old one exited. Do not
            // release its event if another owner started it in the meantime.
            if (ReferenceEquals(thread, stoppingWorker))
                ReleaseStoppedWorkerResourcesLocked();
        }
\t}
""")
    return text


def patch_print(text: str) -> str:
    text = replace_once(text, "displayLineList.Clear();", 'displayLineList.Clear();\n                NextRecord("clear");')
    text = replace_once(text, "displayLineList.Add(line);",
        "displayLineList.Add(line);\n                NextRecordLine(line);")
    text = replace_once(text, "int delNum = 0;", "int delNum = 0;\n            int nextRemovedRows = 0;")
    marker = "displayLineList.RemoveAt(displayLineList.Count - 1);"
    text = replace_once(text, marker, marker + "\n                    nextRemovedRows++;")
    marker = "\t\t\t\tlastDrawnLineNo = -1;\n\t\t\t}\n\t\t\tif (delNum > 0)"
    text = replace_once(text, marker,
        '\t\t\t\tlastDrawnLineNo = -1;\n'
        '                if (nextRemovedRows > 0) NextRecord("remove", count: nextRemovedRows);\n'
        '\t\t\t}\n\t\t\tif (delNum > 0)')
    text = replace_once(text,
        "\t\t\t\tif (displayLineList.Count > Config.MaxLog)\n\t\t\t\t\tdisplayLineList.RemoveAt(0);",
        """                if (displayLineList.Count > Config.MaxLog)
                {
                    displayLineList.RemoveAt(0);
                    NextRecord("trim", count: 1);
                }""")
    text = replace_once(text, "this.bgColor = color;", 'this.bgColor = color;\n            NextRecord("background", color.ToArgb().ToString("X8"));')
    return text


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compose(upstream: Path, own: Path) -> None:
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=upstream, text=True).strip()
    if actual != PIN:
        raise ValueError(f"Expected gEmuera {PIN}, got {actual}")
    originals = {
        path: subprocess.check_output(["git", "show", f"{PIN}:{path}"], cwd=upstream)
        for path in (THREAD, PRINT, HOST)
    }
    desired: dict[str, bytes] = {}
    for path, raw in originals.items():
        text = raw.decode("utf-8-sig").replace("\r\n", "\n")
        if path == THREAD:
            text = patch_thread(text)
        elif path == PRINT:
            text = patch_print(text)
        else:
            marker = "bool useSessionIsolation = GenericUtils.GetRuntimeDiagnosticsConfig()?.MigrationSessionIsolationEnabled == true;"
            text = replace_once(text, marker,
                "bool useSessionIsolation = EraTW.Next.GEmuera.NextBridge.Enabled || "
                "GenericUtils.GetRuntimeDiagnosticsConfig()?.MigrationSessionIsolationEnabled == true;")
        desired[path] = text.encode("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8")
    overlay = own / "integrations/gemuera"
    for file in sorted(overlay.rglob("*")):
        if not file.is_file():
            continue
        relative = file.relative_to(overlay).as_posix()
        data = file.read_bytes()
        if relative.startswith("fixture/"):
            data = data.decode("utf-8-sig").replace("\r\n", "\n").encode("utf-8-sig")
        desired["Next/" + relative] = data
    marker = upstream / MANIFEST
    previous = json.loads(marker.read_text(encoding="utf-8"))["files"] if marker.exists() else {}
    for name, expected in previous.items():
        if not (name in originals or (name.startswith("Next/") and ".." not in Path(name).parts)):
            raise ValueError("Invalid managed build path.")
        path = upstream / name
        if path.is_symlink() or not path.is_file() or digest(path.read_bytes()) != expected:
            raise ValueError(f"Managed source was edited; refusing to overwrite: {name}")
    for name in desired:
        path = upstream / name
        if name not in previous and path.exists():
            if name not in originals or path.read_bytes() != originals[name]:
                raise ValueError(f"Unmanaged source would be overwritten: {name}")
    # Every hook and every prior managed file is validated before the first write.
    for name, data in desired.items():
        path = upstream / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists() or path.read_bytes() != data:
            path.write_bytes(data)
    for name in previous.keys() - desired.keys():
        (upstream / name).unlink()
    marker.write_text(json.dumps({"upstream": PIN, "files": {
        name: digest(data) for name, data in desired.items()
    }}, sort_keys=True, indent=2), encoding="utf-8")
    print(json.dumps({"upstream": PIN, "overlay": "integrations/gemuera",
        "modifiedUpstreamFiles": list(originals), "idempotent": True,
        "note": "Parser, world state, timers, saves and canary lifecycle remain upstream-owned."}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream", type=Path)
    args = parser.parse_args()
    compose(args.upstream.resolve(), Path(__file__).resolve().parents[1])
