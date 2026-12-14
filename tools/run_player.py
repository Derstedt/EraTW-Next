#!/usr/bin/env python3
"""Launch Godot: --demo for the standalone synthetic player (no ERB, game
package or API), --select-source for an interactive source menu, or --upstream
for the native host. Native mode requires a dedicated pinned gEmuera checkout;
--game selects a trusted working copy instead of the original native fixture.
"""
from __future__ import annotations
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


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


def _select_source(args: argparse.Namespace) -> bool:
    """Only mutate the launch selection after a valid, explicit choice."""
    while True:
        print("\n1 合成演示（河堤灯亭等，不运行 ERB，无需游戏包或 API）\n"
              "2 原生 ERB · 仓库原创夹具（非导入游戏）\n"
              "3 原生 ERB · 重选可信本地游戏副本")
        if args.game is not None:
            print(f"4 原生 ERB · 本次 --game 配置：{args.game}")
        choice = input("选择来源（0 退出）：").strip()
        if choice == "0":
            return False
        if choice == "1":
            args.demo = True
            return True
        if choice not in ("2", "3") and not (choice == "4" and args.game is not None):
            print("请选择列出的编号。")
            continue
        if args.upstream is None or not args.upstream.is_dir():
            print("原生模式需要有效的 --upstream 专用引擎目录。请退出并补充参数。")
            continue
        game = None
        if choice == "3":
            entered = input("可信游戏根目录（不含引号，留空返回）：").strip()
            if not entered:
                continue
            game = Path(entered)
        elif choice == "4":
            game = args.game
        if game is not None:
            try:
                game = game.resolve(strict=True)
                if not game.is_dir():
                    print("所选路径不是目录，请重选。")
                    continue
            except (OSError, RuntimeError, ValueError):
                print("游戏目录不存在或不可访问，请重选。")
                continue
        args.game = game
        return True


def _launch_demo(godot: str, dotnet: str, render: list[str]) -> int:
    project = ROOT / "apps" / "player"
    print("合成演示 · 非 ERB，不加载本地游戏或原生配置。", flush=True)
    subprocess.run([dotnet, "build", "EraTW.Next.Player.csproj", "-c", "Debug"], cwd=project, check=True)
    subprocess.run([godot, "--headless", "--path", str(project), "--editor", "--import", "--quit"],
                   cwd=project, check=True)
    return subprocess.call([godot, *render, "--path", str(project)], cwd=project)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--demo", action="store_true", help="Run only the synthetic player (no native options).")
    source.add_argument("--select-source", action="store_true", help="Choose or retry before launch (terminal only).")
    parser.add_argument("--upstream", type=Path, help="Dedicated pinned gEmuera checkout; required for native mode.")
    parser.add_argument("--game", type=Path, help="Trusted game root; omitted uses the original integration fixture.")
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
    if args.demo or args.select_source:
        # Keep legacy argparse abbreviations, but never infer a source from a prefix.
        if ("--demo" if args.demo else "--select-source") not in sys.argv[1:]:
            parser.error("Spell out --demo or --select-source in full.")
        # Only engine/display choices are portable. Never silently drop a bound profile.
        portable = {"demo", "select_source", "godot", "rendering_method", "gpu_index"}
        if args.select_source:
            portable.update(("upstream", "game"))
        if any(value is not None and value is not False for key, value in vars(args).items() if key not in portable):
            parser.error("Native launch options cannot be combined with --demo or source selection.")
        if args.select_source and not (sys.stdin and sys.stdout and sys.stdin.isatty() and sys.stdout.isatty()):
            parser.error("--select-source requires an interactive terminal.")
    elif args.upstream is None:
        parser.error("Native mode requires --upstream. Use --demo or --select-source for an explicit alternative.")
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
    godot = shutil.which(args.godot)
    if godot is None and Path(args.godot).is_file():
        godot = str(Path(args.godot).resolve())
    dotnet = shutil.which("dotnet")
    if godot is None or dotnet is None:
        parser.error("Install Godot 4.7 Mono and the .NET 8/9 toolchain; set --godot or GODOT_BIN.")
    if args.select_source:
        try:
            if not _select_source(args):
                return 0
        except (EOFError, KeyboardInterrupt):
            return 130
    if args.demo:
        try:
            return _launch_demo(str(Path(godot).absolute()), dotnet, render)
        except (OSError, subprocess.CalledProcessError) as error:
            print(f"Synthetic demo could not start: {error}", file=sys.stderr)
            return 1

    project = args.upstream.resolve(strict=True)
    if args.game is not None:
        try:
            game = args.game.resolve(strict=True)
        except OSError:
            if sys.stderr and sys.stderr.isatty():
                print("Check --game. Retry with --select-source without bound options, or use --demo alone.",
                      file=sys.stderr)
            raise
        if not game.is_dir():
            parser.error("--game must be a directory. Retry with --select-source without bound options.")
        origin = "local game copy supplied by user"
    else:
        game = project / "Next" / "fixture"
        origin = "original integration fixture (not an imported game)"
    if sys.stdout and sys.stdout.isatty():
        print(f"Native ERB source: {origin}. Content validation pending.", flush=True)
    subprocess.run([sys.executable, str(ROOT / "tools/compose_gemuera.py"), str(project)], check=True)
    subprocess.run([dotnet, "build", "gemuera-c#.csproj", "-c", "Debug"], cwd=project, check=True)
    subprocess.run([godot, "--headless", "--path", str(project), "--editor", "--import", "--quit"],
                   cwd=project, check=True)
    options = ["--game-root=" + str(game)]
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
    return subprocess.call([godot, *render, "--path", str(project), "res://Next/NextWorkbench.tscn",
                            "--", *options], cwd=project)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"Native player could not start: {error}", file=sys.stderr)
        raise SystemExit(1)
