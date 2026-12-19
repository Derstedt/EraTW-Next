#!/usr/bin/env python3
"""Launch the pinned native Godot host, or the explicitly requested synthetic demo.

Pass a dedicated checkout of the pinned gEmuera source and a trusted game
directory. No private content is downloaded or uploaded by this command.
"""
from __future__ import annotations
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--upstream", type=Path, help="Dedicated pinned gEmuera checkout.")
    source.add_argument("--demo", action="store_true", help="Use the original synthetic player, not ERB.")
    parser.add_argument("--game", type=Path, help="Trusted game root; omitted uses the original integration fixture.")
    parser.add_argument("--fixture-checkpoints", action="store_true", help="Enable verified original fixture checkpoints only.")
    parser.add_argument("--content-checkpoints", action="store_true",
                        help="Enable wait checkpoints for an isolated, eagerly loaded --game copy.")
    parser.add_argument("--godot", default=os.environ.get("GODOT_BIN", "godot"))
    parser.add_argument("--control", type=Path, help="Create an authenticated localhost endpoint file; enables local control.")
    parser.add_argument("--watch", type=Path, help="Read-only native variable observation profile (JSON).")
    parser.add_argument("--npc-points", type=Path, help="Explicit source-bound NPC input points (JSON); requires --control and --watch.")
    parser.add_argument("--stage-score", type=Path, help="Reviewed local stage score with optional Ogg audio.")
    parser.add_argument("--region", type=Path, help="Source-bound original native-region observation profile.")
    parser.add_argument("--route-map", type=Path, help="Optional local route metadata; requires --watch.")
    parser.add_argument("--background-map", type=Path, help="Optional local background-map.json exported by tools.content.backdrops.")
    parser.add_argument("--portrait", type=Path, help="Optional local sprites.json exported by tools.content.sprites.")
    parser.add_argument("--portrait-target", type=int, help="Exact nonnegative observed target for the exported portrait.")
    parser.add_argument("--portrait-layers", help="Explicit ordered sprite aliases separated by commas.")
    parser.add_argument("--reduced-motion", action="store_true", help="Show the first PNG of each bound portrait layer.")
    parser.add_argument("--trace-function", action="append", default=[], help="Exact native function label to record locally; repeat as needed.")
    args = parser.parse_args()
    if args.demo and any((args.game, args.control, args.watch, args.npc_points, args.background_map, args.portrait,
                               args.portrait_target is not None, args.portrait_layers, args.reduced_motion, args.trace_function, args.route_map, args.stage_score, args.region)):
        parser.error("--demo does not accept native game, observation or control options.")
    if args.fixture_checkpoints and (args.demo or args.game is not None):
        parser.error("--fixture-checkpoints requires the default original fixture.")
    if args.npc_points is not None and (args.control is None or args.watch is None):
        parser.error("--npc-points requires --control and --watch.")
    if args.content_checkpoints and (args.demo or args.game is None or args.fixture_checkpoints):
        parser.error("--content-checkpoints requires a trusted isolated --game copy, not --demo or --fixture-checkpoints.")
    if args.route_map is not None and args.watch is None:
        parser.error("--route-map requires --watch.")
    points = args.npc_points.resolve(strict=True) if args.npc_points is not None else None
    stage = args.stage_score.resolve(strict=True) if args.stage_score is not None else None
    routes = args.route_map.resolve(strict=True) if args.route_map is not None else None
    background = args.background_map.resolve(strict=True) if args.background_map is not None else None
    portrait = (args.portrait is not None, args.portrait_target is not None, args.portrait_layers is not None)
    if any(portrait) and (not all(portrait) or args.portrait_target < 0):
        parser.error("Provide --portrait, --portrait-target (nonnegative) and --portrait-layers together.")
    if all(portrait):
        layers = args.portrait_layers.split(",")
        if not 1 <= len(layers) <= 8 or any(not layer or layer.strip() != layer for layer in layers):
            parser.error("--portrait-layers needs one to eight explicit layer aliases.")
        portrait_path = args.portrait.resolve(strict=True)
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
    subprocess.run([sys.executable, str(ROOT / "tools/compose_gemuera.py"), str(project)], check=True)
    subprocess.run([dotnet, "build", "gemuera-c#.csproj", "-c", "Debug"], cwd=project, check=True)
    subprocess.run([godot, "--headless", "--path", str(project), "--editor", "--import", "--quit"],
                   cwd=project, check=True)
    options = ["--game-root=" + str(game)]
    if args.fixture_checkpoints:
        options.append("--next-fixture-checkpoints")
    if args.content_checkpoints:
        options.append("--next-content-checkpoints")
    if args.control is not None:
        options.append("--next-control=" + str(args.control.resolve()))
    if args.watch is not None:
        options.append("--next-watch=" + str(args.watch.resolve(strict=True)))
    if stage is not None:
        options.append("--next-stage-score=" + str(stage))
    if args.region is not None:
        options.append("--next-region=" + str(args.region.resolve(strict=True)))
    if routes is not None:
        options.append("--next-route-map=" + str(routes))
    if background is not None:
        options.append("--next-background-map=" + str(background))
    if all(portrait):
        options += ["--next-portrait=" + str(portrait_path), "--next-portrait-target=" + str(args.portrait_target),
                    "--next-portrait-layers=" + args.portrait_layers]
        if args.reduced_motion:
            options.append("--next-reduced-motion")
    options.extend("--next-trace-function=" + label for label in args.trace_function)
    if points is not None:
        options.append("--next-npc-points=" + str(points))
    return subprocess.call([godot, "--path", str(project), "res://Next/NextWorkbench.tscn",
                            "--", *options], cwd=project)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"Native player could not start: {error}", file=sys.stderr)
        raise SystemExit(1)
