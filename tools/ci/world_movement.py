"""Run the #53 scene-tree movement check through the original H04 ERB."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import struct
import tempfile
import zlib

ROOT = Path(__file__).resolve().parents[2]


def equipment_fixture(script):
    """Let the copied original native status menu supply a real SHOW_EQUIP_2 observation."""
    newline = b"\r\n" if b"\r\n" in script else b"\n"
    hook = b"    CALL LOOK_AT" + newline
    if script.count(hook) != 1 or b"@SHOW_EQUIP_2" in script:
        raise RuntimeError("Original W1 status flow changed; review equipment observation fixture.")
    status = script.replace(hook, hook + b"    CALL SHOW_EQUIP_2" + newline, 1)
    equipment = (b"", b"@SHOW_EQUIP_2", b"IF TARGET == 1", b"    PRINTL Equipment: plain coat.",
                 b"    PRINTL Equipment: watering can.", b"ENDIF", b"RETURN", b"")
    return status + newline.join(equipment)


def buffered_person_fixture(script):
    """Original repro: append under Visitor, restore Gardener, then flush."""
    newline = b"\r\n" if b"\r\n" in script else b"\n"
    replacements = (
        (b"PRINTL The gardener wears a plain coat and carries a watering can.",
         b"Original visitor appearance evidence."),
        (b"    PRINTL Equipment: plain coat.", b"Original visitor equipment evidence."),
    )
    for original, text in replacements:
        if script.count(original) != 1:
            raise RuntimeError("Original fixture person output changed.")
        replacement = newline.join((b"IF TARGET == 1", b"    TARGET = 0",
            b"    PRINTFORM " + text, b"    TARGET = 1", b"    PRINTL",
            b"ELSE", original, b"ENDIF"))
        script = script.replace(original, replacement, 1)
    return script


def history_fixture(script, live_wait=False, speaker_portrait=False):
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
    if speaker_portrait:
        authored.extend([
            (b"PRINTL The visitor listens across the water.", "character", 2, "original"),
            (b"WAIT", None, None, None),
            (b"PRINTL I will keep the lantern lit by the river.", "character", 1, "original"),
        ])
    lines = script.splitlines()
    if lines.count(talk) != 1:
        raise RuntimeError("Original W1 talk fixture changed; review the annotations.")
    first = lines.index(talk) + 1
    newline = b"\r\n" if b"\r\n" in script else b"\n"
    lines_to_print = [line for line, *_ in authored]
    if live_wait:
        lines_to_print.append(b"WAIT")
    if speaker_portrait:
        lines_to_print.append(b"WAIT")  # Same COM300, no new authored line for this wait.
    source = script.replace(talk, newline.join(lines_to_print), 1)
    annotations = [{"File": "ERB/MAIN.ERB", "Function": "COM300", "Line": first + i,
                    "Voice": voice, "CharacterNumber": actor, "Disposition": disposition}
                   for i, (_, voice, actor, disposition) in enumerate(authored) if voice is not None]
    return source, {"Annotations": annotations}


def textured_original_rows(room, width, height, upper, lower):
    """Stable original RGB artwork surrogate, not a private or production asset."""
    rows = bytearray()
    for y in range(height):
        r, g, b = (a + (c - a) * y // (height - 1) for a, c in zip(upper, lower))
        # SHAKE provides a stable per-row grain on every supported Python/OS.
        # Coarse structure and the scene's palette remain visible under it.
        grain = hashlib.shake_256(struct.pack(">II", room, y)).digest(width)
        rows.append(0)  # PNG filter: none
        for x, sample in enumerate(grain):
            structure = (((x // 13 + room) ^ (y // 11)) & 7) - 3
            delta = (sample & 31) - 16 + structure
            rows.extend((r + delta, g + delta, b + delta))
    return rows


def original_backdrop_profile(root, *, full_size=False):
    """Create neutral test swatches; only manual baselines opt into full-size textures."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    scenes = {}
    fixture_assets = []
    for room, width, upper, lower in (
        (53, 192, (34, 32, 47), (143, 101, 64)),
        (22, 256, (37, 70, 87), (55, 101, 98)),
        (122, 320, (61, 45, 81), (129, 78, 98)),
    ):
        if full_size:
            width = 1920
        height = width * 9 // 16
        if full_size:
            scanlines = textured_original_rows(room, width, height, upper, lower)
        else:
            scanlines = bytearray()
            for y in range(height):
                color = bytes(a + (b - a) * y // (height - 1) for a, b in zip(upper, lower))
                scanlines += b"\0" + color * width
        filename = f"original-room-{room}.png"
        png = (b"\x89PNG\r\n\x1a\n" +
               chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) +
               chunk(b"IDAT", zlib.compress(scanlines)) + chunk(b"IEND", b""))
        (root / filename).write_bytes(png)
        scenes[str(room)] = filename
        if full_size:
            fixture_assets.append({"room": room, "width": width, "height": height, "format": "RGB8",
                                   "pngBytes": len(png), "decodedRgbBytes": width * height * 3,
                                   "sha256": hashlib.sha256(png).hexdigest()})
    if full_size:
        print("ERATW_W1_BACKDROP_FIXTURE: " + json.dumps({"mode": "original-full-size",
              "zlibRuntime": zlib.ZLIB_RUNTIME_VERSION, "assets": fixture_assets}), flush=True)
    watch = root / "original-watch.json"
    watch.write_text(json.dumps([{"Key": "w1_room", "Variable": "FLAG", "Indices": [89]}]),
                     encoding="utf-8")
    backdrops = root / "original-backdrops.json"
    backdrops.write_text(json.dumps({"observation": "w1_room", "scenes": scenes}), encoding="utf-8")
    return watch, backdrops


def verify_captures(directory, include_history, include_live, include_reading=False, include_portrait=False,
                    include_shop=False):
    scenes = ["atlas", "atlas-immersive", "encounter", "people", "options"]
    if include_shop:
        scenes.append("shop")
    if include_reading:
        scenes.append("reading")
    if include_portrait:
        scenes.append("portrait")
    if include_history:
        scenes.append("history")
    if include_live:
        scenes.append("live-passage")
    expected = {f"{scene}-{width}x{height}.png": (width, height)
                for scene in scenes
                for width, height in ((1280, 720), (720, 600))}
    if {p.name for p in directory.iterdir()} != set(expected):
        raise RuntimeError("W1 window capture did not produce exactly the expected original views.")
    for name, size in expected.items():
        with (directory / name).open("rb") as image:
            header = image.read(24)
        if (len(header) != 24 or header[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" or
                struct.unpack(">II", header[16:24]) != size):
            raise RuntimeError("W1 capture is not a PNG at its expected raw size: " + name)
    print(f"ERATW_W1_CAPTURE_SET:PASS original=true graphical=true verified_sizes={len(expected)}")


def run(project, window=None, kojo_history_preview=False, capture_dir=None, kojo_live_preview=False,
        observed_backdrops=False, original_portrait=False, buffered_person_output=False, speaker_portrait=False,
        dense_atlas=False, author_title=False, gpu_baseline=False, full_size_backdrops=False):
    if full_size_backdrops and (not window or not gpu_baseline or not observed_backdrops or capture_dir is not None):
        raise ValueError("--full-size-backdrops requires --window, --gpu-baseline and --observed-backdrops; no PNG capture.")
    if gpu_baseline and (not window or capture_dir is not None):
        raise ValueError("GPU baseline is a separate manual-window pass without PNG capture.")
    project = project.resolve()
    if capture_dir is not None:
        if window:
            raise ValueError("Manual playback and automated window capture are separate.")
        capture_dir = capture_dir.resolve()
        capture_dir.mkdir()  # Exclusive destination: never overwrite an existing evidence directory.
    with tempfile.TemporaryDirectory(prefix="next-world-movement-") as folder:
        root = Path(folder)
        game = root / "game"
        shutil.copytree(project / "Next/fixture", game)
        for source in (ROOT / "tests/fixtures/region_native").iterdir():
            shutil.copyfile(source, game / ("CSV" if source.suffix.lower() == ".csv" else "ERB") / source.name)
        main = game / "ERB/MAIN.ERB"
        script = main.read_bytes()
        # Original namesake case changes the visible author label, never
        # the underlying native actor ID or the current target.
        time_case = b"    CASE 604"
        if script.count(time_case) != 1:
            raise RuntimeError("Review the original namesake fixture.")
        script = script.replace(time_case,
            b"    CASE 608\n        CALLNAME:0 = Gardener\n"
            b"    CASE 609\n        CALLNAME:0 = Visitor\n"
            b"    CASE 610\n        CFLAG:1:300 = 99\n"
            b"    CASE 611\n        CFLAG:1:300 = CFLAG:MASTER:300\n" + time_case, 1)
        # Variant of our original fixture, so selecting the gardener requires
        # a real target change, rather than re-selecting the initial target.
        old = b"TARGET = 1"
        if script.count(old) != 1:
            raise RuntimeError("Original target setup changed; review this fixture.")
        script = equipment_fixture(script.replace(old, b"TARGET = 0", 1))
        if buffered_person_output:
            script = buffered_person_fixture(script)
        if dense_atlas:
            original = b"COLUMN = 9\nCALL GETMAP(99)"
            normalized = script.replace(b"\r\n", b"\n")
            if normalized.count(original) != 1:
                raise RuntimeError("Review the original atlas crowding fixture.")
            script = normalized.replace(original, b"COLUMN = 6\nCALL GETMAP(23)\nCOLUMN = 21\nCALL GETMAP(99)", 1)
            script = script.replace(b"53--22--99", b"53--22-23---------------99", 1)
            script = script.replace(b"STR:8099 = Locked store", b"STR:8099 = Locked store\nSTR:8023 = Reed gate")
            old_label = b"PRINTBUTTON STR:(8000 + P_ID), ARG"
            if script.count(old_label) != 1:
                raise RuntimeError("Review the original route label source.")
            script = script.replace(old_label,
                "IF ARG == 22\n    PRINTBUTTON \"沿河绕行，经过芦苇浅滩\", ARG\nELSE\n    ".encode("utf-8")
                + old_label + b"\nENDIF", 1)
            # A separate original test path lets the native clock advance on
            # one timed map redraw without moving or changing advertised exits.
            script = script.replace(b"        BEGIN TRAIN\n", b"        BEGIN TRAIN\n"
                b"    CASE 605\n        FLAG:88 = 1\n        CALL COM400\n        FLAG:88 = 0\n", 1)
            script = script.replace(b'    TINPUT 80, 999, 0, ""', b'    IF FLAG:88 != 0\n'
                b'        TINPUT 900, 999, 0, ""\n'
                b'        IF RESULT == 999 && FLAG:88 == 1\n'
                b'            TIME += 1\n            FLAG:88 = 2\n        ENDIF\n'
                b'    ELSE\n        TINPUT 80, 999, 0, ""\n    ENDIF', 1)
            # Original read-only stall sample. No prices, inventory or buy
            # rules: the only native outcomes are inspecting and leaving.
            script = script.replace(b"        FLAG:88 = 0\n", b"        FLAG:88 = 0\n"
                b"    CASE 606\n        CALL SHOW_SHOP\n"
                b"    CASE 607\n        FLAG:88 = 3\n        CALL COM400\n        FLAG:88 = 0\n", 1)
            # The separate 607 route withdraws one advertised option on its
            # first native timeout; the 605 clock-only fixture stays unchanged.
            s_clock = b"        IF RESULT == 999 && FLAG:88 == 1\n            TIME += 1\n            FLAG:88 = 2"
            s_exit = b"CALL GETMAP(22)"
            if script.count(s_clock) != 1 or script.count(s_exit) != 1:
                raise RuntimeError("Review the original atlas withdrawal fixture.")
            script = script.replace(s_clock,
                b"        IF RESULT == 999 && (FLAG:88 == 1 || FLAG:88 == 3)\n"
                b"            TIME += 1\n            FLAG:88 += 1", 1)
            script = script.replace(s_exit, b"SIF FLAG:88 != 4\n    CALL GETMAP(22)", 1)
            script += """
@SHOW_SHOP
DO
    CLEARLINE LINECOUNT
    PRINTL 原创摊位 · 河灯陈列
    SIF FLAG:87
        PRINTL 河灯隔着纸罩透出暖光。
    PRINTBUTTON "查看陈列", 706
    PRINTBUTTON "离开摊位", 0
    PRINTL
    INPUT
    SIF RESULT == 0
        RETURN
    IF RESULT == 706
        CLEARLINE LINECOUNT
        PRINTL 河灯隔着纸罩透出暖光。
        WAIT
        FLAG:87 = 1
    ENDIF
LOOP 1
RETURN
""".encode("utf-8")
        if author_title:
            marker = b"@SYSTEM_TITLE\nADDCHARA 0"
            normalized = script.replace(b"\r\n", b"\n")
            if normalized.count(marker) != 1:
                raise RuntimeError("Review the original author-title fixture.")
            opening = """@SYSTEM_TITLE
DO
    CLEARLINE LINECOUNT
    PRINTL 原创标题 · 河边初见
    PRINTBUTTON "开始旅程", 710
    PRINTBUTTON "留在标题", 711
    PRINTL
    INPUT
    IF RESULT == 710
        BREAK
    ENDIF
LOOP 1
ADDCHARA 0"""
            script = normalized.replace(marker, opening.encode("utf-8"), 1)
        if observed_backdrops:
            # Original author-owned key: two areas may use the same room number.
            normalized = script.replace(b"\r\n", b"\n")
            marker = b"@INFO_GPS\n"
            if normalized.count(marker) != 1:
                raise RuntimeError("Review original backdrop key source.")
            script = normalized.replace(marker, marker +
                b"FLAG:89 = MAIN_MAP * 100 + CFLAG:MASTER:300\n", 1)
        declaration = None
        if kojo_history_preview:
            script, declaration = history_fixture(script, live_wait=kojo_live_preview, speaker_portrait=speaker_portrait)
        main.write_bytes(script)
        profile = root / "region.json"
        binding = {"Adapter": "tw-a-4910", "Id": "original-neutral-W1",
                   "Files": {"ERB/MAIN.ERB": hashlib.sha256(script).hexdigest()}}
        if declaration is not None:
            binding["Kojo"] = declaration
        profile.write_text(json.dumps(binding), encoding="utf-8")
        display = ["--resolution", window] if window else (["--headless"] if capture_dir is None else [])
        run_env = None
        if window is None or gpu_baseline:
            run_env = os.environ.copy()
            for key in ("APPDATA", "LOCALAPPDATA", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
                location = root / "app-profile" / key
                location.mkdir(parents=True)
                run_env[key] = str(location)
        args = [os.environ["GODOT_BIN"], *display, "--path", str(project),
                "res://Next/NextWorkbench.tscn", "--", "--game-root=" + str(game),
                "--next-region=" + str(profile)]
        if kojo_history_preview:
            args.append("--next-h07-history-preview")
        if kojo_live_preview:
            args.append("--next-h07-live-preview")
        if observed_backdrops:
            watch, backdrops = original_backdrop_profile(root, full_size=full_size_backdrops)
            args.extend(["--next-w1-observed-backdrops", "--next-watch=" + str(watch),
                         "--next-background-map=" + str(backdrops)])
        if original_portrait:
            args.append("--next-w1-original-portrait")
        if speaker_portrait:
            args.append("--next-w1-speaker-portrait-test")
        if dense_atlas:
            args.append("--next-w1-dense-atlas")
        if author_title:
            args.append("--next-w1-author-title")
        if buffered_person_output:
            args.append("--next-w1-buffered-person-output")
        if window:
            # Keep the original temp game alive until Godot exits. The
            # optional provenance pass isolates app settings and never
            # activates self-input, readback, PNG writes or a headless driver.
            if gpu_baseline:
                args.append("--next-w1-gpu-baseline")
            subprocess.run([*args, "--next-window-size=" + window], cwd=project, env=run_env, check=True)
            return
        def phase(flag, marker):
            size = "1280x720" if flag.startswith("--next-w1-reload-test=") else "720x600"
            captures = ["--next-w1-capture-dir=" + str(capture_dir)] if (
                capture_dir is not None and flag == "--next-w1-movement-test") else []
            control = ["--next-control=" + str(root / "control.json")] if flag == "--next-w1-movement-test" else []
            completed = subprocess.run([*args, "--next-window-size=" + size, flag, *captures, *control],
                                       cwd=project, env=run_env, capture_output=True,
                                       text=True, encoding="utf-8", errors="replace", timeout=60)
            print(completed.stdout)
            print(completed.stderr)
            completed.check_returncode()
            records = [line[len(marker):] for line in completed.stdout.splitlines() if line.startswith(marker)]
            if len(records) != 1 or "ERATW_W1_MOVEMENT:FAIL" in completed.stderr or "ERATW_W1_RESTORE:FAIL" in completed.stderr:
                raise RuntimeError("Did not obtain a real workbench state from " + flag)
            person_output = "ERATW_W1_PERSON_OUTPUT_RESTORE:PASS" if flag.startswith("--next-w1-reload-test=") \
                else "ERATW_W1_PERSON_OUTPUT:PASS"
            if not any(line.startswith(person_output + " ") for line in completed.stdout.splitlines()):
                raise RuntimeError("Missing original person text evidence from " + flag)
            if control and not any(line.startswith("ERATW_W1_MENU_WIRE:PASS ")
                                   for line in completed.stdout.splitlines()):
                raise RuntimeError("Missing private journal/local history boundary evidence.")
            if flag == "--next-w1-movement-test" and not any(
                line.startswith("ERATW_W1_WARM_RESTORE:PASS ") for line in completed.stdout.splitlines()
            ):
                raise RuntimeError("Missing same-process native warm restore evidence.")
            if not flag.startswith("--next-w1-reload-test=") and not any(
                line.startswith("ERATW_W1_NATIVE_OPTIONS:PASS ") for line in completed.stdout.splitlines()
            ):
                raise RuntimeError("Missing original menu navigation evidence.")
            if kojo_live_preview and flag == "--next-w1-movement-test" and not any(
                line.startswith("ERATW_W1_LIVE_SCENE:PASS ") for line in completed.stdout.splitlines()
            ):
                raise RuntimeError("Missing inline scene continuity evidence.")
            if speaker_portrait and flag == "--next-w1-movement-test" and not all(
                any(line.startswith(marker + " ") for line in completed.stdout.splitlines())
                for marker in ("ERATW_W1_SPEAKER_STAGE:PASS", "ERATW_W1_SPEAKER_NO_REPLAY:PASS")
            ):
                raise RuntimeError("Missing positive and negative original speaking-stage evidence.")
            if observed_backdrops:
                scene = "ERATW_W1_BACKDROP_RESTORE:PASS" if flag.startswith("--next-w1-reload-test=") \
                    else "ERATW_W1_BACKDROP:PASS"
                if not any(line.startswith(scene + " ") for line in completed.stdout.splitlines()):
                    raise RuntimeError("Missing native backdrop acceptance evidence from " + flag)
            if original_portrait and flag == "--next-w1-movement-test" and not any(
                line.startswith("ERATW_W1_REDUCED_MOTION:PASS ") for line in completed.stdout.splitlines()
            ):
                raise RuntimeError("Missing original reduced-motion acceptance evidence.")
            if original_portrait:
                portrait = "ERATW_W1_PORTRAIT_RESTORE:PASS" if flag.startswith("--next-w1-reload-test=") \
                    else "ERATW_W1_PORTRAIT:PASS"
                if not any(line.startswith(portrait + " ") for line in completed.stdout.splitlines()):
                    raise RuntimeError("Missing original portrait acceptance evidence from " + flag)
            return json.loads(records[0])

        if dense_atlas and capture_dir is None:
            fallback_args = [arg for arg in args if not arg.startswith("--next-region=")]
            fallback = subprocess.run([*fallback_args, "--next-window-size=720x600", "--next-w1-world-fallback-test"],
                                      cwd=project, env=run_env, capture_output=True, text=True,
                                      encoding="utf-8", errors="replace", timeout=40)
            print(fallback.stdout)
            print(fallback.stderr)
            fallback.check_returncode()
            if "ERATW_W1_WORLD_FALLBACK:PASS " not in fallback.stdout:
                raise RuntimeError("Missing the real projection-free original fallback.")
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
        if capture_dir is not None:
            verify_captures(capture_dir, kojo_history_preview, kojo_live_preview, observed_backdrops,
                            original_portrait, include_shop=dense_atlas)
        print("ERATW_W1_COLD_RESTORE:PASS processes=2 newSession=true oldDecisionRefused=true sameObservation=true sameSaveBytes=true")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    window_mode = parser.add_mutually_exclusive_group()
    window_mode.add_argument("--window", metavar="WIDTHxHEIGHT", help="Open the original fixture for manual play.")
    window_mode.add_argument("--capture-dir", type=Path, metavar="NEW_DIR",
                             help="Automate the original fixture in a real window and save raw PNGs to a new directory.")
    parser.add_argument("--gpu-baseline", action="store_true",
                        help="In a manual --window run, isolate settings and report runtime graphics identity; no PNG.")
    parser.add_argument("--kojo-history-preview", action="store_true",
                        help="Use the annotated original fixture and enable its optional history preview.")
    parser.add_argument("--kojo-live-preview", action="store_true",
                        help="Also exercise the optional live reading preview at an original WAIT.")
    parser.add_argument("--observed-backdrops", action="store_true",
                        help="Use original backdrop samples keyed to native locations.")
    parser.add_argument("--full-size-backdrops", action="store_true",
                        help="Opt into textured original 1920x1080 PNGs on a manual graphics baseline.")
    parser.add_argument("--original-portrait", action="store_true",
                        help="Display the labeled original portrait on the observed fixture Gardener.")
    parser.add_argument("--buffered-person-output", action="store_true",
                        help="Test raw person output through an original temporary TARGET change.")
    parser.add_argument("--author-title", action="store_true",
                        help="Use the original title script's own choices before initializing the world.")
    parser.add_argument("--dense-atlas", action="store_true",
                        help="Use an original atlas with neighboring native exit cells.")
    parser.add_argument("--speaker-portrait", action="store_true",
                        help="Use two verified original speakers to reproduce the optional dialogue portrait.")
    args = parser.parse_args()
    if args.full_size_backdrops and not (args.window and args.gpu_baseline and args.observed_backdrops):
        parser.error("--full-size-backdrops requires --window, --gpu-baseline and --observed-backdrops")
    if args.gpu_baseline and not args.window:
        parser.error("--gpu-baseline requires --window (no automated PNG capture)")
    if args.speaker_portrait and not (args.kojo_live_preview and args.original_portrait and args.observed_backdrops):
        parser.error("--speaker-portrait requires --kojo-live-preview, --original-portrait and --observed-backdrops")
    if args.kojo_live_preview and not args.kojo_history_preview:
        parser.error("--kojo-live-preview requires --kojo-history-preview")
    if args.window and re.fullmatch(r"[1-9][0-9]{2,3}x[1-9][0-9]{2,3}", args.window) is None:
        parser.error("--window expects WIDTHxHEIGHT, e.g. 1280x720")
    run(args.project, args.window, args.kojo_history_preview, args.capture_dir,
        args.kojo_live_preview, args.observed_backdrops, args.original_portrait, args.buffered_person_output, args.speaker_portrait, args.dense_atlas,
        args.author_title, gpu_baseline=args.gpu_baseline, full_size_backdrops=args.full_size_backdrops)
