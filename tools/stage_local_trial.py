"""Stage a private Windows trial from an already-built Godot Mono host.

This does not compile, fetch content, export a release, or copy any saves. All
inputs must be trusted, local copies. Launch the resulting Play.cmd on Windows.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import stat


def no_reparse(path: Path) -> None:
    attributes = getattr(path.lstat(), "st_file_attributes", 0)
    if path.is_symlink() or attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0):
        raise ValueError(f"Linked inputs are not included: {path}")


def copy_regular(source: Path, dest: Path) -> None:
    no_reparse(source)
    if source.is_dir():
        dest.mkdir(parents=True, exist_ok=True)
        for entry in source.iterdir():
            copy_regular(entry, dest / entry.name)
    elif source.is_file():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, dest)
    else:
        raise ValueError(f"Not a file or directory: {source}")


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def stage(host: Path, game: Path, engine: Path, dest: Path, revision: str) -> None:
    if not re.fullmatch(r"[a-f0-9]{7,40}", revision):
        raise ValueError("Provide the local source revision used for the host build.")
    for path in (host, game, engine):
        no_reparse(path)
        if dest.is_relative_to(path) or path.is_relative_to(dest):
            raise ValueError("Output must not overlap a source.")
    binary = ".godot/mono/temp/bin/Debug/gemuera-c#.dll"
    exe = engine / "Godot_v4.7-stable_mono_win64.exe"
    if not (host / binary).is_file() or not (host / ".godot/imported").is_dir() or not exe.is_file():
        raise ValueError("A prebuilt and imported Godot 4.7 Mono Windows host is required.")
    if not any(p.name.casefold() == "gamebase.csv" for p in (game / "CSV").iterdir()):
        raise ValueError("The private game must contain its own GameBase CSV.")
    if not (game / "setting.json").is_file():
        raise ValueError("Copy the known effective settings from the isolated game, not a personal profile.")

    dest.mkdir(parents=True, exist_ok=False)
    inputs = ("project.godot", "main.tscn", "first_window.tscn", "main.jpg",
              "main.jpg.import", "config.toml", "config.toml.import",
              "Scripts", "assets", "src", "addons", "Next", ".next-overlay.json",
              ".godot/imported", ".godot/uid_cache.bin", ".godot/global_script_class_cache.cfg",
              ".godot/mono/temp/bin/Debug")
    for item in inputs:
        copy_regular(host / item, dest / "host" / item)

    copy_regular(exe, dest / "engine" / exe.name)
    copy_regular(engine / "GodotSharp", dest / "engine/GodotSharp")
    for item in ("CSV", "ERB", "resources", "lang", "emuera.config", "setting.json"):
        source = game / item
        if source.exists():
            copy_regular(source, dest / "game" / item)

    (dest / "Play.cmd").write_text(
        r'''@echo off
setlocal
cd /d "%~dp0"
set "APPDATA=%~dp0profile\Roaming"
set "LOCALAPPDATA=%~dp0profile\Local"
if not exist "%APPDATA%" mkdir "%APPDATA%"
if not exist "%LOCALAPPDATA%" mkdir "%LOCALAPPDATA%"
"%~dp0engine\Godot_v4.7-stable_mono_win64.exe" --path "%~dp0host" res://Next/NextWorkbench.tscn -- --game-root="%~dp0game" --next-content-checkpoints
if errorlevel 1 pause
''', encoding="ascii", newline="\r\n")
    (dest / "README.txt").write_text(
        "EraTW-Next 本地试开版。双击 Play.cmd。\n"
        "首次启动需全量加载游戏规则；不是在线下载。此目录的 game 和 profile 独立保存进度。\n"
        "可用原生视图游玩；现代界面的目标素材、口上合流与最终整包验收不在此候选。\n"
        "声音暂空。不要覆盖原游戏或将此含私有内容的目录公开分发。\n",
        encoding="utf-8-sig",
    )
    stamp = {"revision": revision, "host_sha256": digest(dest / "host" / binary),
             "engine_sha256": digest(dest / "engine" / exe.name), "private_prebuilt_trial": True}
    (dest / "candidate.json").write_text(json.dumps(stamp, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("host", "game", "engine", "dest"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    stage(args.host.absolute(), args.game.absolute(), args.engine.absolute(),
          args.dest.resolve(), args.revision)


if __name__ == "__main__":
    main()
