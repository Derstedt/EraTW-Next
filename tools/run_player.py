#!/usr/bin/env python3
"""Launch the pinned native Godot host, or the explicitly requested synthetic demo.

Pass a dedicated checkout of the pinned gEmuera source and a trusted game
directory. No private content is downloaded or uploaded by this command.
"""
from __future__ import annotations
import argparse
from contextlib import nullcontext
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))
from tools.n01 import launch


def build_host(project: Path, godot: str, dotnet: str, *, native_pack: bool) -> None:
    env = launch.clean_environment()
    subprocess.run([sys.executable, str(ROOT / "tools/compose_gemuera.py"), str(project)], env=env, check=True)
    if native_pack and not any((project / "Next").glob("N01*.cs")):
        raise ValueError("N01 native host overlay is unavailable")
    subprocess.run([dotnet, "build", "gemuera-c#.csproj", "-c", "Debug"], cwd=project, env=env, check=True)
    subprocess.run([godot, "--headless", "--path", str(project), "--editor", "--import", "--quit"],
                   cwd=project, env=env, check=True)


def host_command(project: Path, godot: str, game: Path, render: list[str], options: list[str]) -> list[str]:
    return [godot, *render, "--path", str(project), "res://Next/NextWorkbench.tscn",
            "--", "--game-root=" + str(game), *options]


def rendering_arguments(method: str | None, gpu_index: int | None) -> list[str]:
    """Godot options precede '--'; never present a requested device as an observed device."""
    if method is not None and method not in ("gl_compatibility", "mobile", "forward_plus"):
        raise ValueError("Unknown rendering method.")
    if gpu_index is not None:
        if type(gpu_index) is not int or gpu_index < 0:
            raise ValueError("--gpu-index must be a non-negative integer.")
        if method not in ("mobile", "forward_plus"):
            raise ValueError("--gpu-index requires --rendering-method mobile or forward_plus.")
    args = [] if method is None else ["--rendering-method", method]
    if gpu_index is not None:
        args.extend(["--gpu-index", str(gpu_index), "--verbose"])
    return args


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--upstream", type=Path, required=True)
    parser.add_argument("--n01-pack", type=Path, help="Opt in to a compiled native pack. Requires a CSV-only --game.")
    parser.add_argument("--n01-save-root", type=Path, help="Dedicated N01 store (default: .local/n01-saves).")
    parser.add_argument("--game", type=Path, help="Trusted game root; omitted uses the original integration fixture.")
    parser.add_argument("--fixture-checkpoints", action="store_true", help="Enable verified original fixture checkpoints only.")
    parser.add_argument("--content-checkpoints", action="store_true",
                        help="Enable wait checkpoints for an isolated, eagerly loaded --game copy.")
    parser.add_argument("--godot", default=os.environ.get("GODOT_BIN", "godot"))
    parser.add_argument("--control", type=Path, help="Create an authenticated localhost endpoint file; enables local control.")
    parser.add_argument("--background-map", type=Path, help="Opt-in local backdrop JSON; uses existing observation profile.")
    parser.add_argument("--watch", type=Path, help="Read-only native variable observation profile (JSON).")
    parser.add_argument("--npc-points", type=Path, help="Explicit native NPC input points bound to source revisions (JSON).")
    parser.add_argument("--region", type=Path, help="Opt-in, revision-bound TW region observation profile.")
    parser.add_argument("--history-performance-preview", action="store_true",
                        help="Show the optional H07 history view; requires a reviewed --region profile.")
    parser.add_argument("--live-performance-preview", action="store_true",
                        help="Format verified roles in currently displayed original text; requires --region.")
    parser.add_argument("--offline-review-database", type=Path, help="Opt-in local source catalog.")
    parser.add_argument("--offline-review-profile", type=Path, help="Opt-in local reviewed narration profile.")
    parser.add_argument("--offline-review-library", type=Path, help="Opt-in local approval library.")
    parser.add_argument("--rendering-method", choices=("gl_compatibility", "mobile", "forward_plus"),
                        help="Optional Godot renderer. Omitted preserves the project's compatible default; Mobile is a lighter Vulkan/Metal/D3D12 option for 2D.")
    parser.add_argument("--gpu-index", type=int,
                        help="Explicit GPU index for Mobile/Forward+. Check actual adapter in ERATW_RENDER_DEVICE, not this requested number.")
    args = parser.parse_args()
    try:
        render = rendering_arguments(args.rendering_method, args.gpu_index)
    except ValueError as error:
        parser.error(str(error))
    review = (args.offline_review_database, args.offline_review_profile, args.offline_review_library)
    if any(p is not None for p in review) and (not all(p is not None for p in review) or
            args.control is None or args.region is None):
        parser.error("Offline review requires all three review paths, --control and --region.")
    if args.live_performance_preview and args.region is None:
        parser.error("--live-performance-preview requires --region")
    if args.history_performance_preview and args.region is None:
        parser.error("--history-performance-preview requires --region")
    if args.n01_pack is None and args.n01_save_root is not None:
        parser.error("--n01-save-root requires --n01-pack")
    if args.n01_pack is not None:
        if args.game is None:
            parser.error("--n01-pack requires an explicit CSV-only --game")
        if args.region or args.npc_points or args.background_map:
            parser.error("N01 does not accept legacy game-bound profiles")
    godot = shutil.which(args.godot)
    if godot is None and Path(args.godot).is_file():
        godot = str(Path(args.godot).resolve())
    dotnet = shutil.which("dotnet")
    if godot is None or dotnet is None:
        parser.error("Install Godot 4.7 Mono and the .NET 8/9 toolchain; set --godot or GODOT_BIN.")
    if args.demo:
        project = ROOT / "apps" / "player"
        subprocess.run([dotnet, "build", "EraTW.Next.Player.csproj", "-c", "Debug"], cwd=project, check=True)
        subprocess.run([godot, "--headless", "--path", str(project), "--editor", "--import", "--quit"],
                       cwd=project, check=True)
        return subprocess.call([godot, "--path", str(project)], cwd=project)
    project = args.upstream.resolve(strict=True)
    if args.game is not None:
        game = args.game.resolve(strict=True)
        if not game.is_dir():
            parser.error("--game must be a directory.")
    else:
        game = project / "Next" / "fixture"
    selected = nullcontext(None)
    if args.n01_pack is not None:
        store = args.n01_save_root or ROOT / '.local/n01-saves'
        if store.resolve().is_relative_to(project) or project.is_relative_to(store.resolve()):
            parser.error("N01 saves must be separate from the host checkout")
        if args.control is not None and (args.control.exists() or args.control.is_symlink() or any(
                args.control.resolve().is_relative_to(p) for p in (game, store.resolve(), project))):
            parser.error("Use a fresh control endpoint outside the N01 inputs, host and save store")
        selected = launch.prepare(args.game, args.n01_pack, store)
    options = []
    if args.control is not None:
        options.append("--next-control=" + str(args.control.resolve()))
    if args.watch is not None:
        options.append("--next-watch=" + str(args.watch.resolve(strict=True)))
    if args.npc_points is not None:
        options.append("--next-npc-points=" + str(args.npc_points.resolve(strict=True)))
    if args.background_map is not None:
        options.append("--next-background-map=" + str(args.background_map.resolve(strict=True)))
    if args.region is not None:
        options.append("--next-region=" + str(args.region.resolve(strict=True)))
    if args.history_performance_preview:
        options.append("--next-h07-history-preview")
    if args.live_performance_preview:
        options.append("--next-h07-live-preview")
    if all(p is not None for p in review):
        paths = [p.resolve(strict=True) for p in review]
        if not paths[0].is_file() or not paths[1].is_file() or not paths[2].is_dir():
            parser.error("Expected catalog/profile files and a local approval library directory.")
        options.extend(["--next-review-python=" + sys.executable, "--next-review-root=" + str(ROOT),
            *["--next-review-" + key + "=" + str(path)
              for key, path in zip(("database", "profile", "library"), paths)]])
    with selected as session, launch.exclusive(project / '.next-player.lock'):
        build_host(project, godot, dotnet, native_pack=session is not None)
        if session is not None:
            session.verify()
        command = host_command(project, godot, session.game if session else game, render, options)
        code = subprocess.call(command, cwd=project, env=session.env if session else launch.clean_environment())
        if session is not None and code == 0:
            session.publish()
        return code


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Native player could not start: {error}", file=sys.stderr)
        raise SystemExit(1)
