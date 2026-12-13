"""Run the #53 scene-tree movement check through the original H04 ERB."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def history_fixture(script):
    """Extend only the original W1 fixture; bind every annotation to its exact ERB line."""
    talk = b"PRINTL The gardener says the river is calm today."
    authored = [
        (talk, "character", 2, "original"),
        (b"PRINTL Evening mist hangs over the water.", "narrator", None, "unknown"),
        (b"PRINTL An unlabelled ripple goes by.", None, None, None),
        ("PRINT [枝声🌿]".encode("utf-8"), "character", 2, "original"),
        ("PRINTL [薄雾]".encode("utf-8"), "narrator", None, "unknown"),
        (b"PRINT [known fragment]", "character", 2, "original"),
        (b"PRINTL [unknown fragment]", None, None, None),
    ]
    lines = script.splitlines()
    if lines.count(talk) != 1:
        raise RuntimeError("Original W1 talk fixture changed; review the annotations.")
    first = lines.index(talk) + 1
    newline = b"\r\n" if b"\r\n" in script else b"\n"
    source = script.replace(talk, newline.join(line for line, *_ in authored), 1)
    annotations = [{"File": "ERB/MAIN.ERB", "Function": "COM300", "Line": first + i,
                    "Voice": voice, "CharacterNumber": actor, "Disposition": disposition}
                   for i, (_, voice, actor, disposition) in enumerate(authored) if voice is not None]
    return source, {"Annotations": annotations}


def run(project, window=None, kojo_history_preview=False):
    project = project.resolve()
    with tempfile.TemporaryDirectory(prefix="next-world-movement-") as folder:
        root = Path(folder)
        game = root / "game"
        shutil.copytree(project / "Next/fixture", game)
        for source in (ROOT / "tests/fixtures/region_native").iterdir():
            shutil.copyfile(source, game / ("CSV" if source.suffix.lower() == ".csv" else "ERB") / source.name)
        main = game / "ERB/MAIN.ERB"
        script = main.read_bytes()
        # Variant of our original fixture, so selecting the gardener requires
        # a real target change, rather than re-selecting the initial target.
        old = b"TARGET = 1"
        if script.count(old) != 1:
            raise RuntimeError("Original target setup changed; review this fixture.")
        script = script.replace(old, b"TARGET = 0", 1)
        declaration = None
        if kojo_history_preview:
            script, declaration = history_fixture(script)
        main.write_bytes(script)
        profile = root / "region.json"
        binding = {"Adapter": "tw-a-4910", "Id": "original-neutral-W1",
                   "Files": {"ERB/MAIN.ERB": hashlib.sha256(script).hexdigest()}}
        if declaration is not None:
            binding["Kojo"] = declaration
        profile.write_text(json.dumps(binding), encoding="utf-8")
        display = ["--resolution", window] if window else ["--headless"]
        args = [os.environ["GODOT_BIN"], *display, "--path", str(project),
                "res://Next/NextWorkbench.tscn", "--", "--game-root=" + str(game),
                "--next-region=" + str(profile)]
        if kojo_history_preview:
            args.append("--next-h07-history-preview")
        if window:
            # Manual window run uses the same isolated, hashed original data.
            # Keep the temp root alive until Godot exits; don't run self-input.
            subprocess.run([*args, "--next-window-size=" + window], cwd=project, check=True)
            return
        def phase(flag, marker):
            size = "1280x720" if flag.startswith("--next-w1-reload-test=") else "720x600"
            completed = subprocess.run([*args, "--next-window-size=" + size, flag], cwd=project, capture_output=True,
                                       text=True, encoding="utf-8", errors="replace", timeout=60)
            print(completed.stdout)
            print(completed.stderr)
            completed.check_returncode()
            records = [line[len(marker):] for line in completed.stdout.splitlines() if line.startswith(marker)]
            if len(records) != 1 or "ERATW_W1_MOVEMENT:FAIL" in completed.stderr or "ERATW_W1_RESTORE:FAIL" in completed.stderr:
                raise RuntimeError("Did not obtain a real workbench state from " + flag)
            return json.loads(records[0])

        saved = phase("--next-w1-movement-test", "ERATW_W1_SAVED:")
        save_files = sorted(game.rglob("save01.*"))
        if not save_files or not any(p.stat().st_size for p in save_files):
            raise RuntimeError("The first original host did not produce a native save.")
        originals = {p.relative_to(game): hashlib.sha256(p.read_bytes()).digest() for p in save_files}
        # subprocess.run has reaped the first Godot process before the next starts.
        restored = phase("--next-w1-reload-test=" + saved["decision"], "ERATW_W1_RESTORED:")
        if restored["session"] == saved["session"] or restored["decision"] == saved["decision"]:
            raise RuntimeError("The second process reused the first session or decision.")
        if restored["position"] != saved["position"] or restored["people"] != saved["people"]:
            raise RuntimeError("Observed location, time, target or visible character state did not restore.")
        if {p.relative_to(game): hashlib.sha256(p.read_bytes()).digest() for p in game.rglob("save01.*")} != originals:
            raise RuntimeError("Native load changed the save files.")
        print("ERATW_W1_COLD_RESTORE:PASS processes=2 newSession=true oldDecisionRefused=true sameObservation=true sameSaveBytes=true")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--window", metavar="WIDTHxHEIGHT", help="Open the original fixture for manual play.")
    parser.add_argument("--kojo-history-preview", action="store_true",
                        help="Use the annotated original fixture and enable its optional history preview.")
    args = parser.parse_args()
    if args.window and re.fullmatch(r"[1-9][0-9]{2,3}x[1-9][0-9]{2,3}", args.window) is None:
        parser.error("--window expects WIDTHxHEIGHT, e.g. 1280x720")
    run(args.project, args.window, args.kojo_history_preview)
