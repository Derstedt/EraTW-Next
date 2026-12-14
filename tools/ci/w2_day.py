#!/usr/bin/env python3
"""01-W2 original ERB experiment. Needs an already built, independent native checkout.

Exit 0: both W1 runs and the real W2 cold-save fork passed.
Exit 1: an assertion/runtime failure. Exit 2: missing or incompatible prerequisites.
No installation, source assembly, game-state injection, or remote service is performed.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.native_client import NativeClient

BASE = "7d5ed067f6b590c5b9757f23d3bfe88395bb96f6"
PIN = "ff3ce7e090f33c8f935878765e345e9cf1b8904c"
PROFILE = "original-neutral-01-W2"
FIXTURE = ROOT / "tests/fixtures/w2_day"
# Existing NativeWatch DTO only. These indices describe this original fixture,
# not a public TW economy/relationship schema.
WATCHES = [
    {"Key": key, "Variable": variable, "Indices": indices}
    for key, variable, indices in (
        ("day", "DAY", [0]), ("time", "TIME", [0]),
        ("master", "MASTER", [0]), ("target", "TARGET", [0]),
        ("area", "MAIN_MAP", [0]), ("room", "CFLAG", [0, 300]),
        ("balance", "MONEY", [0]), ("inventory", "ITEM", [0]),
        ("stock", "FLAG", [83]), ("energy", "BASE", [0, 0]),
        ("spirit", "BASE", [0, 1]), ("affection1", "CFLAG", [1, 2]),
        ("trust1", "CFLAG", [1, 4]), ("affection2", "CFLAG", [2, 2]),
        ("trust2", "CFLAG", [2, 4]), ("pendingSpirit", "FLAG", [80]),
        ("scheduleDay", "FLAG", [81]), ("giftRecipient", "FLAG", [82]),
    )
]
INITIAL = dict(day=1, time=420, master=0, target=0, area=0, room=53,
               balance=10, inventory=0, stock=3, energy=100, spirit=80,
               affection1=12, trust1=7, affection2=20, trust2=5,
               pendingSpirit=0, scheduleDay=0, giftRecipient=0)


class Blocked(Exception):
    """No native acceptance has run successfully."""


def check(condition, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(frame: dict) -> dict:
    """Decode actual VM values; unavailable is never silently filled with zero."""
    world = frame.get("World") or {}
    check(type(world.get("CharacterCount")) is int and world["CharacterCount"] == 3,
          "World.CharacterCount: expected the three original characters")
    values = world.get("Values")
    check(isinstance(values, list), "World.Values missing")
    indexed = {}
    for item in values:
        check(isinstance(item, dict) and isinstance(item.get("Key"), str),
              "Malformed watched value")
        key = item["Key"]
        check(key not in indexed, "Duplicate watched value: " + key)
        indexed[key] = item
    result = {}
    for watch in WATCHES:
        key = watch["Key"]
        item = indexed.get(key, {})
        check(item.get("Variable") == watch["Variable"] and
              item.get("Indices") == watch["Indices"],
              "Missing/mismatched native watch: " + key)
        check(item.get("Available") is True and not item.get("Error") and
              type(item.get("Value")) is int, "Unavailable native integer: " + key)
        result[key] = item["Value"]
    region = frame.get("Region") or {}
    check(region.get("Status") == "observed" and region.get("ProfileId") == PROFILE,
          "Original source-bound region observation unavailable")
    current = region.get("Current") or {}
    for raw, key in (("Day", "day"), ("Time", "time"), ("Area", "area"), ("Room", "room")):
        check(current.get(raw) == result[key], "Region/World disagree: " + key)
    return result


def expect(frame: dict, expected: dict) -> dict:
    actual = snapshot(frame)
    for key in INITIAL:
        check(actual[key] == expected[key],
              f"{key}: expected {expected[key]!r}, observed {actual[key]!r}")
    return actual


def settlement(frame: dict, command: str, *, final: bool) -> None:
    """After is a command return; only FollowingTrainWait is final settlement."""
    state = snapshot(frame)
    action = (frame.get("Region") or {}).get("Action") or {}
    check(action.get("Function") == command and
          action.get("Progress") == "function-returned" and action.get("After") is not None,
          command + ": missing real command-return observation")
    following = action.get("FollowingTrainWait")
    if not final:
        check(following is None and action.get("FollowingRequestId") is None,
              "Intermediate EVENTCOMEND wait was mislabeled settled")
        return
    check(isinstance(following, dict) and action.get("FollowingRequestId") == frame["RequestId"],
          "Missing current FollowingTrainWait; After is not a substitute")
    for raw, key in (("Energy", "energy"), ("Spirit", "spirit")):
        check(following.get(raw) == state[key], "FollowingTrainWait disagrees: " + key)
    for raw, key in (("Day", "day"), ("Time", "time"), ("Area", "area"), ("Room", "room")):
        check((following.get("Position") or {}).get(raw) == state[key],
              "FollowingTrainWait position disagrees: " + key)


def menu(frame: dict) -> bool:
    choices = frame.get("Choices") or []
    commands = {c.get("Value") for c in choices
                if (c.get("Source") or {}).get("Function") == "SHOW_USERCOM"}
    return (frame.get("InputType") == "IntValue" and
            {"500", "300", "402", "600", "610", "611"} <= commands)


def at(function: str):
    return lambda f: f.get("FunctionName") == function and f.get("RequestId", -1) >= 0


def public_frame(frame: dict) -> dict:
    """Keep existing DTO fields, not another persistence/wire format."""
    def redact(value, key=""):
        if isinstance(value, dict):
            return {k: redact(v, k) for k, v in value.items()}
        if isinstance(value, list):
            return [redact(v) for v in value]
        if key in ("SourceFile", "File") and isinstance(value, str):
            value = value.replace("\\", "/")
            if value.startswith("/") or re.match(r"^[A-Za-z]:/", value):
                return value.rsplit("/", 1)[-1]
        return value
    return redact({k: frame.get(k) for k in (
        "SessionId", "RequestId", "Revision", "DecisionId", "InputType",
        "EngineState", "SourceFile", "SourceLine", "FunctionName", "Lines",
        "Choices", "World", "Region", "Receipt")})


def note(report: dict, name: str, frame: dict, expected: dict | None = None) -> None:
    # Preserve the observed frame BEFORE assertions, including the first failure.
    report["observations"].append({"stage": name, "frame": public_frame(frame)})
    if expected is not None:
        expect(frame, expected)


def preflight(project: Path) -> dict:
    missing = []
    godot = os.environ.get("GODOT_BIN", "")
    executable = shutil.which(godot) if godot else None
    if not executable:
        missing.append("GODOT_BIN must name the installed Godot 4.7 Mono executable")
    if not shutil.which("dotnet"):
        missing.append(".NET 8 runtime / dotnet not found")
    if not shutil.which("git"):
        missing.append("git not found")
    if not project.is_dir():
        missing.append("assembled independent gEmuera directory not found")
    if missing:
        raise Blocked("; ".join(missing))
    version = subprocess.check_output([executable, "--version"], text=True, timeout=15).strip()
    if not version.startswith("4.7.stable.mono."):
        raise Blocked("Expected fixed Godot 4.7 stable Mono; observed " + version)
    runtimes = subprocess.check_output(["dotnet", "--list-runtimes"], text=True, timeout=15)
    if not re.search(r"(?m)^Microsoft\.NETCore\.App 8\.", runtimes):
        raise Blocked("The native net8.0 runtime is not installed")
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=project,
                                   text=True, timeout=15).strip()
    if head != PIN:
        raise Blocked("gEmuera HEAD does not match the fixed upstream")
    manifest = project / ".next-overlay.json"
    if not manifest.is_file():
        raise Blocked("Existing compose manifest missing; this driver does not assemble sources")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    files = data.get("files")
    if data.get("upstream") != PIN or not isinstance(files, dict) or not files:
        raise Blocked("Invalid or incompatible compose manifest")
    for name, expected in files.items():
        relative = PurePosixPath(name)
        if (relative.is_absolute() or "\\" in name or ":" in name or
                any(part in ("", ".", "..") for part in name.split("/"))):
            raise Blocked("Invalid managed source path")
        source = project / name
        if (not source.resolve().is_relative_to(project) or source.is_symlink() or
                not source.is_file() or digest(source) != expected):
            raise Blocked("Managed source changed or unavailable: " + name)
    # Do not accidentally test a later UI/backend tree from the moving branch.
    overlay = ROOT / "integrations/gemuera"
    for source in overlay.rglob("*"):
        if not source.is_file():
            continue
        relative = source.relative_to(overlay).as_posix()
        raw = source.read_bytes()
        if relative.startswith("fixture/"):
            raw = raw.decode("utf-8-sig").replace("\r\n", "\n").encode("utf-8-sig")
        if files.get("Next/" + relative) != hashlib.sha256(raw).hexdigest():
            raise Blocked("Assembled overlay does not match this source tree: " + relative)
    if not (project / "project.godot").is_file():
        raise Blocked("Godot project missing")
    return {"godotVersion": version, "upstreamHead": head,
            "managedSourceFiles": len(files), "builtAssembly": "not verified by preflight; required W1 execution follows"}


def prepare(folder: Path) -> tuple[Path, Path, Path, dict]:
    """Fresh original-only game; no imported game, saved state, font, or binary."""
    game = folder / "game"
    (game / "ERB").mkdir(parents=True)
    (game / "CSV").mkdir()
    copies = [
        (ROOT / "integrations/gemuera/fixture/CSV/GAMEBASE.CSV", "CSV/GAMEBASE.CSV"),
        (ROOT / "tests/fixtures/region_native/DIM.ERH", "ERB/DIM.ERH"),
        (ROOT / "tests/fixtures/region_native/Chara0.csv", "CSV/Chara0.csv"),
        (ROOT / "tests/fixtures/region_native/Chara1.csv", "CSV/Chara1.csv"),
        (FIXTURE / "Chara2.csv", "CSV/Chara2.csv"),
        (FIXTURE / "Train.csv", "CSV/Train.csv"),
        (FIXTURE / "MAIN.ERB", "ERB/MAIN.ERB"),
    ]
    for source, relative in copies:
        # Existing compose normalization, only in the NEW disposable copy.
        raw = source.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").encode("utf-8-sig")
        (game / relative).write_bytes(raw)
    original = {relative: digest(game / relative) for _, relative in copies}
    profile, watch = folder / "region.json", folder / "watch.json"
    profile.write_text(json.dumps({"Adapter": "tw-a-4910", "Id": PROFILE,
        "Files": {"ERB/MAIN.ERB": original["ERB/MAIN.ERB"]}}), encoding="utf-8")
    watch.write_text(json.dumps(WATCHES), encoding="utf-8")
    return game, profile, watch, original


class Session:
    def __init__(self, process, client, report):
        self.process, self.client, self.report = process, client, report

    def wait(self, predicate, previous=None) -> dict:
        start = time.monotonic()
        while time.monotonic() - start < 20:
            check(self.process.poll() is None, "Native process exited during the scenario")
            frame = self.client.observe().get("frame")
            if frame is not None:
                if frame.get("Error") or frame.get("Ended"):
                    note(self.report, "native-error-or-end", frame)
                    raise AssertionError("Native frame reports an error/end")
                if (previous is None or frame["RequestId"] != previous["RequestId"]) and predicate(frame):
                    return frame
            time.sleep(.01)
        raise TimeoutError("Expected native waiting position was not reached (20 seconds)")

    def send(self, frame: dict, value: str) -> None:
        check(frame["TimeoutMs"] <= 0, "This fixture has no timed choices; refusing to retry")
        if frame["InputType"] in ("EnterKey", "AnyKey"):
            check(value == "", "Only the original continue input is permitted at WAIT")
        else:
            check(frame["InputType"] == "IntValue" and
                  sum(c.get("Value") == value for c in frame["Choices"]) == 1,
                  "Expected one explicitly displayed native choice: " + value)
        reply = self.client.submit(frame, value)
        self.report["inputs"].append({"SessionId": frame["SessionId"], "RequestId": frame["RequestId"],
                                     "Revision": frame["Revision"], "DecisionId": frame["DecisionId"],
                                     "value": value, "queued": reply.get("queued")})
        check(reply.get("queued") is True, "Input not queued; unknown delivery is never retried")

    def rejected_old(self, old: dict, current: dict, value: str) -> None:
        before = snapshot(current)
        reply = self.client.submit(old, value)
        self.report["inputs"].append({"negative": "old-native-identity", "value": value,
                                     "SessionId": old["SessionId"], "RequestId": old["RequestId"],
                                     "Revision": old["Revision"], "DecisionId": old["DecisionId"],
                                     "queued": reply.get("queued")})
        check(reply.get("queued") is False, "Old or duplicate input was accepted")
        reread = self.client.observe()["frame"]
        expect(reread, before)
        check(reread["RequestId"] == current["RequestId"], "Rejected input advanced the waiting position")


@contextmanager
def native_session(project: Path, folder: Path, game: Path, profile: Path,
                   watch: Path, number: int, report: dict):
    endpoint, log = folder / f"endpoint-{number}.json", folder / f"host-{number}.log"
    environment = os.environ.copy()
    for key in ("APPDATA", "LOCALAPPDATA", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
        location = folder / "settings" / key
        location.mkdir(parents=True, exist_ok=True)
        environment[key] = str(location)
    args = [os.environ["GODOT_BIN"], "--headless", "--path", str(project),
            "res://Next/NextWorkbench.tscn", "--", "--game-root=" + str(game),
            "--next-control=" + str(endpoint), "--next-watch=" + str(watch),
            "--next-region=" + str(profile)]
    with log.open("w", encoding="utf-8") as output:
        host = subprocess.Popen(args, cwd=project, env=environment,
                                stdout=output, stderr=subprocess.STDOUT)
    client = None
    body_failed = False
    try:
        start = time.monotonic()
        while not endpoint.exists():
            check(host.poll() is None, "Host exited before publishing its local endpoint")
            if time.monotonic() - start > 30:
                raise TimeoutError("No native endpoint after 30 seconds")
            time.sleep(.02)
        client = NativeClient(endpoint)
        yield Session(host, client, report)
    except BaseException:
        body_failed = True
        raise
    finally:
        # A lost close reply is not retried. Success still requires actual exit
        # and all three shutdown markers; forced termination cannot pass.
        forced = False
        try:
            if host.poll() is None and client is not None:
                try:
                    client.request("close")
                except (OSError, ConnectionError):
                    pass
                host.wait(timeout=20)
        finally:
            if host.poll() is None:
                forced = True
                host.terminate()
                try:
                    host.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    host.kill()
                    host.wait(timeout=10)
            text = log.read_text(encoding="utf-8", errors="replace")
            try:
                markers = [json.loads(line.split(":PASS ", 1)[1]) for line in text.splitlines()
                           if line.startswith("ERATW_NATIVE_SHUTDOWN:PASS ")]
            except ValueError:
                markers = []
            errors = [line for line in text.splitlines() if line.lstrip().lower().startswith(
                ("error:", "script error:", "unhandled exception"))]
            report["processes"].append({"number": number, "pid": host.pid, "exitCode": host.returncode,
                                        "forced": forced, "shutdown": markers, "errorLines": len(errors)})
            closed = (not forced and host.returncode == 0 and not errors and len(markers) == 1 and
                      isinstance(markers[0], dict) and all(markers[0].get(k) is True for k in
                          ("nativeStopped", "processingStopped", "readerReleased")))
            report["processes"][-1]["verifiedClosed"] = closed
            if not body_failed:
                check(closed, "Native shutdown/exit/error verification failed")
            # An existing scenario exception remains the primary failure.
            # Cleanup evidence is retained separately and cannot make it pass.


def choose_person(session: Session, frame: dict, person: int, report: dict, label: str) -> dict:
    before = snapshot(frame)
    session.send(frame, "500")
    people = session.wait(at("TARGET_CHANGE"), frame)
    note(report, label + "-menu", people, before)
    session.send(people, str(person))
    selected = session.wait(menu, people)
    note(report, label, selected, {**before, "target": person})
    return selected


def finish(session: Session, previous: dict, command: str, intermediate: dict,
           final: dict, report: dict, label: str) -> dict:
    paused = session.wait(at("EVENTCOMEND"), previous)
    note(report, label + "-before-settlement", paused, intermediate)
    settlement(paused, command, final=False)
    session.send(paused, "")
    done = session.wait(menu, paused)
    note(report, label + "-settled", done, final)
    settlement(done, command, final=True)
    check(done["Region"]["Action"]["ReturnValue"] == 1, "Successful command returned non-success")
    return done


def fork_day(session: Session, frame: dict, report: dict, label: str) -> dict:
    before = snapshot(frame)
    target = before["target"]
    session.send(frame, "611")
    gifted = {**before, "inventory": 0, "time": before["time"] + 5,
              "giftRecipient": target, f"trust{target}": before[f"trust{target}"] + 3}
    frame = finish(session, frame, "COM611", gifted, gifted, report, label + "-gift")
    session.send(frame, "402")
    confirm = session.wait(at("COM402"), frame)
    note(report, label + "-sleep-confirm", confirm, gifted)
    session.send(confirm, "1")
    morning = {**gifted, "day": 2, "time": 420, "energy": 100, "spirit": 80}
    return finish(session, confirm, "COM402", morning, morning, report, label + "-morning")


def native_slots(session: Session, previous: dict, report: dict, label: str) -> dict:
    # NativeFrame.EngineState is a console state, NOT SaveGame_WaitInput.
    # The preceding SAVEGAME/LOADGAME and the actual native slot choices are
    # the evidence available without adding a shared hook.
    slots = session.wait(lambda f: f.get("InputType") == "IntValue" and
                         {"0", "1", "19", "100"} <= {c["Value"] for c in f["Choices"]}, previous)
    note(report, label, slots)
    session.send(slots, "1")  # Fresh original-only slot; unexpected overwrite never auto-confirms.
    return slots


def saves(game: Path) -> dict:
    files = list(game.rglob("save01.*"))
    check(files and all(p.is_file() and p.stat().st_size > 0 for p in files), "Native slot 1 missing/empty")
    return {p.relative_to(game).as_posix(): digest(p) for p in files}


def w1(project: Path, folder: Path, report: dict, phase: str) -> None:
    log = folder / (phase + ".log")
    with log.open("w", encoding="utf-8") as output:
        result = subprocess.run([sys.executable, str(ROOT / "tools/ci/world_movement.py"), str(project)],
                                cwd=ROOT, stdout=output, stderr=subprocess.STDOUT)
    text = log.read_text(encoding="utf-8", errors="replace")
    errors = [line for line in text.splitlines() if line.lstrip().lower().startswith(
        ("error:", "script error:", "unhandled exception"))]
    report["w1"][phase] = {"exitCode": result.returncode, "outputBytes": log.stat().st_size,
        "markers": [line for line in text.splitlines() if line.startswith("ERATW_")],
        "errorLines": len(errors)}
    check(not errors, phase + ": original world_movement reported native errors")
    check(result.returncode == 0, phase + ": original world_movement failed; rerun its unchanged command")
    check("ERATW_W1_COLD_RESTORE:PASS processes=2" in text, phase + ": real W1 success marker missing")


def run(project: Path, report: dict) -> None:
    try:
        report["environment"] = preflight(project)
    except (OSError, ValueError, TypeError, subprocess.SubprocessError) as error:
        raise Blocked("Native preflight could not verify the supplied environment: " +
                      type(error).__name__) from error
    with tempfile.TemporaryDirectory(prefix="pro01-w2-") as name:
        folder = Path(name)
        w1(project, folder, report, "before")
        game, profile, watch, original = prepare(folder)
        report["sourceHashes"] = original
        with native_session(project, folder, game, profile, watch, 1, report) as session:
            title = session.wait(at("SYSTEM_TITLE"))
            note(report, "new-title", title)
            session.send(title, "710")
            frame = session.wait(menu, title)
            note(report, "new-day", frame, INITIAL)
            report["actualVm"] = True
            for _ in range(2):
                expect(session.client.observe()["frame"], INITIAL)
            frame = choose_person(session, frame, 1, report, "choose-first")
            selected = {**INITIAL, "target": 1}
            session.send(frame, "300")
            returned = {**selected, "time": 430, "spirit": 79, "pendingSpirit": 2, "affection1": 14}
            talked = {**returned, "spirit": 77, "pendingSpirit": 0}
            frame = finish(session, frame, "COM300", returned, talked, report, "talk")
            check(frame["Region"]["Action"]["After"]["Spirit"] == 79,
                  "After lost the actual pre-settlement spirit")

            session.send(frame, "610")
            shop = session.wait(at("SHOW_SHOP"), frame)
            note(report, "purchase-confirm", shop, talked)
            session.send(shop, "1")
            purchased = {**talked, "balance": 3, "inventory": 1, "stock": 2, "time": 435}
            settled = {**purchased, "trust1": 8, "scheduleDay": 1}
            frame = finish(session, shop, "COM610", purchased, settled, report, "purchase")
            session.rejected_old(shop, frame, "1")

            session.send(frame, "610")
            shop = session.wait(at("SHOW_SHOP"), frame)
            note(report, "refusal-confirm", shop, settled)
            session.send(shop, "1")
            denied = session.wait(lambda f: f.get("FunctionName") == "COM610" and
                                  any("W2_BUY_DENIED" in line for line in f.get("Lines", [])), shop)
            note(report, "insufficient-funds-refusal", denied, settled)
            session.send(denied, "")
            frame = session.wait(menu, denied)
            note(report, "refusal-returned", frame, settled)
            settlement(frame, "COM610", final=True)
            check(frame["Region"]["Action"]["ReturnValue"] == 0, "Refused command claimed success")

            session.send(frame, "600")
            slots = native_slots(session, frame, report, "native-save-slots")
            saved = session.wait(menu, slots)
            note(report, "saved-yesterday", saved, settled)
            save_hashes = saves(game)
            report["nativeSaveHashes"] = save_hashes
            branch_a = fork_day(session, saved, report, "branch-a")
            state_a = snapshot(branch_a)
            check(saves(game) == save_hashes, "Future branch overwrote the yesterday slot")
        # Exiting the context verifies process 1 is fully dead BEFORE process 2 starts.
        with native_session(project, folder, game, profile, watch, 2, report) as session:
            title = session.wait(at("SYSTEM_TITLE"))
            note(report, "cold-title", title)
            check(title["SessionId"] != saved["SessionId"], "Cold restart reused a session")
            session.send(title, "711")
            slots = native_slots(session, title, report, "native-load-slots")
            restored = session.wait(menu, slots)
            note(report, "restored-yesterday", restored, settled)
            check(restored["DecisionId"] != saved["DecisionId"], "Load reused a prior decision")
            check(restored["Region"]["Action"] is None and restored["Region"]["Movement"] is None,
                  "Restored frame retained a future action/movement")
            session.rejected_old(branch_a, restored, "402")
            other = choose_person(session, restored, 2, report, "choose-second")
            branch_b = fork_day(session, other, report, "branch-b")
            state_b = snapshot(branch_b)
            check(state_a["trust1"] == 11 and state_b["trust1"] == 8 and
                  state_b["trust2"] == 8 and state_b["giftRecipient"] == 2,
                  "Alternate branch inherited the first branch's future")
            check(saves(game) == save_hashes, "Loading/alternate branch changed the yesterday slot")
        check(all(digest(game / relative) == expected for relative, expected in original.items()),
              "An original runtime source file changed")
        report["sourceUnchanged"] = True
        w1(project, folder, report, "after")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, help="Already built independent gEmuera directory; never a game package")
    args = parser.parse_args(argv)
    report = {"scope": "01-W2 original-only local experiment; not TW/Skia/UI acceptance",
              "sourceBaseline": BASE, "actualVm": False, "status": "not-run",
              "observations": [], "inputs": [], "processes": [], "w1": {}, "cloudRequests": 0}
    try:
        run(args.project.resolve(), report)
    except Blocked as error:
        report.update(status="blocked", failure=str(error))
        code = 2
    except (AssertionError, OSError, ValueError, KeyError, TypeError,
            TimeoutError, subprocess.SubprocessError) as error:
        # Do not print exception payloads containing local endpoints/paths.
        message = str(error) if isinstance(error, (AssertionError, TimeoutError)) else type(error).__name__
        report.update(status="failed", failure=message)
        code = 1
    else:
        report["status"] = "passed"
        code = 0
    print("ERATW_W2:" + ("PASS " if code == 0 else "BLOCKED " if code == 2 else "FAIL ") +
          json.dumps(report, ensure_ascii=False))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
