#!/usr/bin/env python3
"""H04: original neutral ERB through the real VM; no private game or cloud model."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.native_client import NativeClient


def check(value, message):
    if not value:
        raise AssertionError(message)


def field(frame, person, variable, element):
    found = next(p for p in frame["Region"]["People"] if p["Index"] == person)
    return next(f["Value"] for f in found["Fields"]
                if f["Variable"] == variable and f["Indices"] == [person, element])


def run(project: Path):
    project = project.resolve()
    with tempfile.TemporaryDirectory(prefix="next-region-") as name:
        folder = Path(name)
        game, endpoint, log = folder/"game", folder/"endpoint.json", folder/"host.log"
        shutil.copytree(project/"Next/fixture", game)
        for source in (ROOT/"tests/fixtures/region_native").iterdir():
            (game/("CSV" if source.suffix.lower() == ".csv" else "ERB")/source.name).write_bytes(source.read_bytes())
        original = {p.relative_to(game).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                    for base in ("ERB", "CSV") for p in (game/base).iterdir() if p.is_file()}
        profile_path = folder/"region.json"
        profile = {"Adapter": "tw-a-4910", "Id": "original-neutral-W1",
                   "Files": {"ERB/MAIN.ERB": original["ERB/MAIN.ERB"]}}
        profile_path.write_text(json.dumps(profile), encoding="utf-8")
        watch = folder/"watch.json"
        watch.write_text(json.dumps([{"Key": k, "Variable": "FLAG", "Indices": [i]}
                                    for k, i in (("gateCalls", 90), ("ableCalls", 91))]), encoding="utf-8")
        report = {"actualVm": True, "scope": "original neutral comparison, not full TW/Skia/UI",
                  "scenarios": [], "cloudRequests": 0}
        with log.open("w", encoding="utf-8") as output:
            host = subprocess.Popen([os.environ["GODOT_BIN"], "--headless", "--path", str(project),
                "res://Next/NextWorkbench.tscn", "--", "--game-root="+str(game),
                "--next-control="+str(endpoint), "--next-watch="+str(watch),
                "--next-region="+str(profile_path)], cwd=project, stdout=output, stderr=subprocess.STDOUT)
        client = None
        try:
            start = time.monotonic()
            while not endpoint.exists():
                check(host.poll() is None, "Host exited before publishing endpoint.")
                if time.monotonic()-start > 30:
                    raise TimeoutError("Host did not publish its endpoint.")
                time.sleep(.02)
            client = NativeClient(endpoint)

            def wait(predicate):
                start = time.monotonic()
                while time.monotonic()-start < 20:
                    check(host.poll() is None, "Host exited during workflow.")
                    frame = client.observe()["frame"]
                    if frame:
                        check(not frame.get("Error"), str(frame.get("Error")))
                        if not frame["Ended"] and predicate(frame):
                            return frame
                    time.sleep(.01)
                raise TimeoutError("Expected native frame not reached: "+json.dumps(frame, ensure_ascii=False))

            def at(function):
                return wait(lambda f: f["FunctionName"] == function and f["RequestId"] >= 0)

            def choose(frame, value):
                if frame["TimeoutMs"] > 0:
                    # Schedule one submission just after an authoritative redraw,
                    # not near its deadline. Do not pause the clock or retry a
                    # queued input. The old DecisionId must still match.
                    wait(lambda f: f["RequestId"] != frame["RequestId"] and
                         f["DecisionId"] == frame["DecisionId"])
                check(client.request("choose", context=frame["DecisionId"], value=str(value))["queued"],
                      "Native choice rejected: "+str(value))

            def menu_after(frame):
                return wait(lambda f: f["FunctionName"] == "MENU" and f["RequestId"] != frame["RequestId"])

            first = at("MENU")
            check(first["Region"]["Current"]["Room"] == 53, "Wrong initial room.")
            check([p["Index"] for p in first["Region"]["People"]] == [0, 1], "Hidden person leaked.")
            check(field(first, 1, "CFLAG", 2) == 12, "Displayed relationship missing.")
            check(any(p["Kind"] == "LOOK_AT" for p in first["Region"]["Presentation"]),
                  "Actual appearance output missing.")
            watch_before = first["World"]
            for _ in range(10):
                check(client.observe()["frame"]["World"] == watch_before, "Observation re-executed a rule.")
            report["scenarios"].append("visible-people-status-appearance-and-no-read-side-effects")

            choose(first, 400)
            mapped = at("COM400")
            check(len(mapped["Region"]["Tiles"]) == 4, "Map cells lost.")
            check(mapped["Region"]["Layout"][0] == "53--22--99", "Real drawing buffer missing.")
            duplicate = [c for c in mapped["Region"]["Candidates"] if c["Value"] == "99"]
            check(len(duplicate) == 2 and len({c["Id"] for c in duplicate}) == 2 and
                  all(not c["Unambiguous"] for c in duplicate), "Same destination collapsed into one input.")
            check(all(c["Availability"] == "not-evaluated" for c in mapped["Region"]["Candidates"]),
                  "Drawing a map invented route permission.")
            time.sleep(.35)
            refreshed = wait(lambda f: f["FunctionName"] == "COM400" and f["RequestId"] != mapped["RequestId"])
            check(mapped["DecisionId"] == refreshed["DecisionId"], "Pure redraw changed semantic identity.")
            check(not client.submit(mapped, "22")["queued"], "Expired raw input accepted.")
            # Direct original-menu selection exercises denial; modern adapters
            # must not use ambiguous destination IDs as independent credentials.
            choose(refreshed, 99)
            denied = wait(lambda f: any("H04_DENIED" in s for s in f["Lines"]))
            check(denied["Region"]["Current"]["Room"] == 53, "Denied exit moved the player.")
            check(any(g["Kind"] == "MAP_CAN_MOVE" and g["Result"] == 0
                      for g in denied["Region"]["Gates"]), "Natural denied gate missing.")
            choose(denied, 0)
            mapped = at("COM400")
            choose(mapped, 22)
            encounter = at("SKIP_MOVE")
            check(encounter["Region"]["Movement"]["Progress"] == "in-progress" and
                  encounter["Region"]["Current"]["Room"] == 53, "Receipt pretended the journey had arrived.")
            check(not client.request("choose", context=mapped["DecisionId"], value="22")["queued"],
                  "Repeated movement was accepted.")
            choose(encounter, 2)
            stopped = at("MENU")
            check(stopped["Region"]["Current"]["Room"] == 53 and
                  stopped["Region"]["Movement"]["Progress"] == "interrupted-or-diverted",
                  "Interrupted movement reported arrival.")
            report["scenarios"].append("map-redraw-duplicate-candidate-denial-and-interrupted-journey")

            choose(stopped, 400)
            mapped = at("COM400")
            choose(mapped, 22)
            encounter = at("SKIP_MOVE")
            choose(encounter, 1)
            arrived = at("MENU")
            move = arrived["Region"]["Movement"]
            check(move["Progress"] == "arrived" and move["After"]["Position"]["Room"] == 22 and
                  move["After"]["Position"]["Time"]-move["Before"]["Position"]["Time"] == 3 and
                  move["After"]["Energy"]-move["Before"]["Energy"] == -2, "Wrong observed travel effects.")
            choose(arrived, 500)
            people = at("TARGET_CHANGE")
            check([c["Character"] for c in people["Region"]["Candidates"] if c["Kind"] == "target"] == [1],
                  "Target menu was guessed or contains hidden people.")
            choose(people, 1)
            ready = at("MENU")
            before = ready["Region"]["Current"]["Time"]
            choose(ready, 300)
            talked = menu_after(ready)
            check(talked["Region"]["Current"]["Time"] == before+10 and
                  field(talked, 1, "CFLAG", 2) == 14 and field(talked, 0, "BASE", 1) == 79,
                  "Native talk did not match projected state.")
            check(talked["Region"]["Action"]["Progress"] == "function-returned",
                  "A command return was mislabeled complete global settlement.")
            report["scenarios"].append("arrival-target-talk-and-actual-costs")

            choose(talked, 600)
            saved = menu_after(talked)
            saved_state = saved["Region"]["Current"]
            saved_fields = [p["Fields"] for p in saved["Region"]["People"]]
            check(any(game.rglob("save01.*")), "Native save not created.")
            choose(saved, 400)
            choose(at("COM400"), 53)
            choose(at("SKIP_MOVE"), 1)
            away = at("MENU")
            check(away["Region"]["Current"]["Room"] == 53, "Second movement did not execute.")
            choose(away, 601)
            loaded = menu_after(away)
            check(loaded["Region"]["Current"] == saved_state and
                  [p["Fields"] for p in loaded["Region"]["People"]] == saved_fields,
                  "Native load and projected fields disagree.")
            check(loaded["Region"]["Movement"] is None and loaded["Region"]["Action"] is None,
                  "Loaded save retained a future action.")
            report["scenarios"].append("native-save-load-and-future-observation-invalidation")

            choose(loaded, 602)
            other = menu_after(loaded)
            choose(other, 400)
            othermap = at("COM400")
            check(any(t["Area"] == 1 and t["Room"] == 122 and t["Value"] == "22"
                      for t in othermap["Region"]["Tiles"]), "Same number in another area was conflated.")
            choose(othermap, 100)
            normal = at("MENU")
            samples = []
            for _ in range(30):
                start = time.perf_counter()
                observed = client.observe()["frame"]
                samples.append((time.perf_counter()-start)*1000)
            report["observeMs"] = samples
            report["observeMedianMs"] = statistics.median(samples)
            report["frameJsonBytes"] = len(json.dumps(observed, ensure_ascii=False).encode("utf-8"))

            choose(normal, 604)
            trained = wait(lambda f: f["FunctionName"] == "" and f["InputType"] == "IntValue")
            spirit = field(trained, 0, "BASE", 1)
            choose(trained, 300)
            intermediate = at("EVENTCOMEND")
            check(intermediate["Region"]["Action"]["FollowingTrainWait"] is None,
                  "Intermediate wait pretended post-command settlement.")
            if intermediate["InputType"] in ("EnterKey", "AnyKey"):
                check(client.submit(intermediate, "")["queued"], "Native settlement wait rejected.")
            finished = wait(lambda f: f["Region"]["Action"]["FollowingTrainWait"] is not None)
            effect = finished["Region"]["Action"]
            check(effect["After"]["Spirit"] == spirit-1 and
                  effect["FollowingTrainWait"]["Spirit"] == spirit-3 and
                  field(finished, 0, "BASE", 1) == spirit-3 and
                  effect["FollowingRequestId"] == finished["RequestId"],
                  "COM return was mistaken for final native cost.")
            report["scenarios"].append("real-train-source-check-eventcomend-settlement-boundary")

            check(client.request("stop")["completed"], "Stop failed.")
            bad = {**profile, "Files": {"ERB/MAIN.ERB": "0"*64}}
            profile_path.write_text(json.dumps(bad), encoding="utf-8")
            check(client.request("restart")["completed"], "Restart failed.")
            unavailable = at("MENU")
            check(unavailable["Region"]["Status"] == "unavailable", "Changed source was silently accepted.")
            choose(unavailable, 300)
            still_playable = menu_after(unavailable)
            check(any("430:" in s for s in still_playable["Lines"]), "Optional projection disabled the original game.")
            check(not client.request("choose", context=normal["DecisionId"], value="300")["queued"],
                  "Previous-session candidate survived.")
            report["scenarios"].append("area-namespace-stale-source-fallback-and-old-session-rejection")

            for path, digest in original.items():
                check(hashlib.sha256((game/path).read_bytes()).hexdigest() == digest, "Input source changed: "+path)
            report["sourceUnchanged"] = True
            # Original public producer samples, not a second protocol or live
            # credentials. Consumers exercise the same optional frame fields.
            report["examples"] = {
                name: {key: frame[key] for key in
                       ("SessionId", "RequestId", "Revision", "DecisionId", "Region")}
                for name, frame in (("map", mapped), ("journey", encounter),
                                    ("settled", finished), ("restored", loaded))
            }
        finally:
            try:
                if host.poll() is None and client is not None:
                    try:
                        client.request("close")
                    except (ConnectionError, OSError):
                        pass  # Unknown delivery: do not retry, verify process exit.
                    check(host.wait(timeout=20) == 0, "Host close failed.")
            finally:
                if host.poll() is None:
                    host.terminate()
                    host.wait(timeout=10)
            text = log.read_text(encoding="utf-8", errors="replace")
            print(text)
            check(not any(line.lstrip().lower().startswith(
                ("error:", "script error:", "unhandled exception")) for line in text.splitlines()),
                "Native run emitted errors, even if a prior marker passed.")
            shutdown = [json.loads(line.split(":PASS ",1)[1]) for line in text.splitlines()
                        if line.startswith("ERATW_NATIVE_SHUTDOWN:PASS ")]
            check(len(shutdown) == 1 and all(shutdown[0].get(k) is True
                  for k in ("nativeStopped", "processingStopped", "readerReleased")), "Shutdown unverified.")
        print("ERATW_REGION:PASS "+json.dumps(report))
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    args = parser.parse_args()
    run(args.project)
