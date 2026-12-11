#!/usr/bin/env python3
"""Compose our original adapter with an exact, clean upstream checkout.

This does not copy upstream code into the EraTW-Next repository, alter its
license, download a private game, or execute a user-supplied executable.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import shutil
import subprocess

PIN = "ff3ce7e090f33c8f935878765e345e9cf1b8904c"


def replace_once(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        raise ValueError(f"Upstream hook must match exactly once: {old[:100]!r}")
    return text.replace(old, new, 1)


def compose(upstream: Path, own: Path) -> None:
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=upstream, text=True).strip()
    if actual != PIN:
        raise ValueError(f"Expected gEmuera {PIN}, got {actual}")
    subprocess.run(["git", "diff", "--exit-code"], cwd=upstream, check=True)
    destination = upstream / "Next"
    if destination.exists():
        raise FileExistsError("Next overlay already exists; use a clean separate checkout.")
    thread = upstream / "Scripts/EmueraThread.cs"
    raw = thread.read_bytes()
    text = raw.decode("utf-8-sig").replace("\r\n", "\n")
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
    marker = "MinorShift.Emuera.Program.Main(new string[0] { });"
    text = replace_once(text, marker, marker +
        "\n        EraTW.Next.GEmuera.NextBridge.Publish(MinorShift.Emuera.GlobalStatic.Console, true);")
    text = replace_once(text, "if(console.IsWaitingInput)",
        "if(console.IsWaitingInput && NextInputMatches(nextInput, console))")
    marker = '\t\t\t\t\tGodot.GD.PrintErr("[EmueraThread] Timer.Update failed: " + ex);\n\t\t\t\t}'
    text = replace_once(text, marker, marker + "\n                EraTW.Next.GEmuera.NextBridge.Publish(console);")
    marker = "\t\t\t\tpendingInput = null;\n\t\t}\n\t}\n\n\tvoid ClearPendingInput"
    text = replace_once(text, marker,
        "\t\t\t\tpendingInput = null;\n\t\t}\n"
        "        EraTW.Next.GEmuera.NextBridge.Publish(MinorShift.Emuera.GlobalStatic.Console, true);\n"
        "\t}\n\n\tvoid ClearPendingInput")
    # Validate every hook before touching the disposable checkout.
    shutil.copytree(own / "integrations/gemuera", destination)
    encoding = "utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8"
    thread.write_text(text, encoding=encoding, newline="\n")
    for fixture in (destination / "fixture").rglob("*"):
        if fixture.is_file():
            fixture.write_text(fixture.read_text(encoding="utf-8-sig"), encoding="utf-8-sig", newline="\n")
    print(json.dumps({
        "upstream": PIN, "overlay": "integrations/gemuera",
        "modifiedUpstreamFiles": ["Scripts/EmueraThread.cs"],
        "note": "Native parser, graphics, save format and native timers remain upstream-owned."
    }))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream", type=Path)
    args = parser.parse_args()
    compose(args.upstream.resolve(), Path(__file__).resolve().parents[1])
