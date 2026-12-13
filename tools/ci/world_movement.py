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


def run(project, window=None):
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
        main.write_bytes(script.replace(old, b"TARGET = 0", 1))
        profile = root / "region.json"
        profile.write_text(json.dumps({
            "Adapter": "tw-a-4910", "Id": "original-neutral-W1",
            "Files": {"ERB/MAIN.ERB": hashlib.sha256((game / "ERB/MAIN.ERB").read_bytes()).hexdigest()},
        }), encoding="utf-8")
        display = ["--resolution", window] if window else ["--headless"]
        args = [os.environ["GODOT_BIN"], *display, "--path", str(project),
                "res://Next/NextWorkbench.tscn", "--", "--game-root=" + str(game),
                "--next-region=" + str(profile)]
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
    args = parser.parse_args()
    if args.window and re.fullmatch(r"[1-9][0-9]{2,3}x[1-9][0-9]{2,3}", args.window) is None:
        parser.error("--window expects WIDTHxHEIGHT, e.g. 1280x720")
    run(args.project, args.window)
