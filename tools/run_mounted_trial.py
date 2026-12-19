"""Run the already-built merged native trial with its private N01 handoff.

The exact merged checkout supplies the N01 loader, session validation, and slot
vault. This launcher does not build, use original ERB, or fall back to a reference
game if inputs are missing.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
from pathlib import Path
import re
import subprocess
import sys


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def local(path: Path) -> Path:
    result = Path(os.path.abspath(path))
    for entry in (result, *result.parents):
        attrs = getattr(entry.lstat(), "st_file_attributes", 0)
        if entry.is_symlink() or attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0):
            raise ValueError(f"Linked paths are not a private handoff: {entry}")
    return result


def checked(root: Path, path: Path) -> Path:
    result = local(path)
    if not result.is_relative_to(root):
        raise ValueError(f"Input is outside the private handoff: {path}")
    return result


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--bundle", type=Path, required=True,
                     help="Private trial root containing candidate.json, host/ and engine/.")
    cli.add_argument("--integration-root", type=Path, required=True,
                     help="Exact merged checkout used to build the staged host; must include the N01 loader.")
    cli.add_argument("--check", action="store_true", help="Validate inputs without launching Godot.")
    args = cli.parse_args()
    root = local(args.bundle)
    source = local(args.integration_root)
    if root.is_relative_to(source) or source.is_relative_to(root):
        raise ValueError("Keep staged playtest and source checkout separate.")

    if not (source / "tools/n01/launch.py").is_file() or not (source / "integrations/gemuera/N01Loader.cs").is_file():
        raise ValueError("This checkout has no N01 host loader; wait for the merged playtest candidate.")
    stamp_path = checked(root, root / "candidate.json")
    stamp = json.loads(stamp_path.read_text(encoding="utf-8"))
    revision = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
    if (stamp.get("revision") != revision or
            subprocess.check_output(["git", "-C", str(source), "status", "--porcelain", "--untracked-files=no"])):
        raise ValueError("The staged host needs the exact clean integration revision.")
    binary = checked(root, root / "host/.godot/mono/temp/bin/Debug/gemuera-c#.dll")
    exe = checked(root, root / "engine/Godot_v4.7-stable_mono_win64.exe")
    host = checked(root, root / "host")
    if sha256(binary) != stamp.get("host_sha256") or sha256(exe) != stamp.get("engine_sha256"):
        raise ValueError("Staged binaries do not match the candidate receipt.")

    pack = checked(root, root / "mount/n01/native.json")
    receipt = checked(root, root / "mount/n01/receipt.json")
    game = checked(root, root / "mount/tables")
    media = checked(root, root / "mount/media")
    watch = checked(root, media / "watch.json")
    for index in ("actors/index.json", "scenes/index.json", "scenes/bindings.json", "scroll/gensokyo_map.png"):
        if not checked(root, media / index).is_file():
            raise ValueError(f"Missing mounted playtest artwork index: {index}")
    handoff = json.loads(receipt.read_text(encoding="utf-8"))
    declared = handoff.get("pack_sha256")
    if not isinstance(declared, str) or not re.fullmatch(r"[a-f0-9]{64}", declared) or declared != stamp.get('pack_sha256') or sha256(pack) != declared:
        raise ValueError("The native pack does not match Astra's handoff receipt.")
    store = root / "n01-saves"
    if store.exists():
        checked(root, store)

    checkpoints = root / "n01-checkpoints"
    if checkpoints.exists():
        checked(root, checkpoints)

    # Only the verified joined source may decide the pack ABI, table dependency,
    # memory limit, isolated session and save publication (no secondary loader).
    sys.path.insert(0, str(source))
    from tools.n01 import launch
    with launch.prepare(game, pack, store) as session, launch.exclusive(host / ".next-player.lock"):
        session.verify()
        if args.check:
            print("Verified native pack and matching tables; Godot was not launched.")
            return 0
        result = subprocess.call([str(exe), "--path", str(host), "res://Next/NextWorkbench.tscn",
                                  "--", f"--game-root={session.game}", f"--next-media={media}",
                                  f"--next-watch={watch}", "--next-region=n01-tw-a-4910",
                                  "--next-h07-live-preview", "--next-scroll", f"--next-n01-checkpoint-root={checkpoints}"],
                                 cwd=host, env={**session.env, "ERATW_N01_LOCAL_LARGE_PACK": "384"})
        if result == 0:
            session.publish()
        return result


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Native trial not started: {error}", file=sys.stderr)
        raise SystemExit(1)
