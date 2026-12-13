#!/usr/bin/env python3
"""Original H07 on/off comparison through the fixed VM, not a private-game or model test."""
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
from tools.content.catalog import Catalog, build
from tools.authoring.document import SourceDocument
from tools.ci.region_projection import check, field


def prepare(project: Path, folder: Path, enabled: bool):
    game = folder/"game"
    shutil.copytree(project/"Next/fixture", game)
    for source in (ROOT/"tests/fixtures/region_native").iterdir():
        (game/("CSV" if source.suffix.lower() == ".csv" else "ERB")/source.name).write_bytes(source.read_bytes())
    main = (game/"ERB/MAIN.ERB").read_text(encoding="utf-8-sig")
    # This is an original fixture copy, never an edit to private ERB or the H04 baseline.
    main = main.replace("MASTER = 0", "RANDOMIZE 12345\nMASTER = 0", 1)
    main = main.replace('PRINTBUTTON "Native loop", 604',
                        'PRINTBUTTON "Native loop", 604\nPRINTBUTTON "Author options", 605')
    main = main.replace("    CASE 604\n        BEGIN TRAIN",
                        "    CASE 605\n        CALL H07_OPTIONS\n    CASE 604\n        RANDOMIZE 12345\n        BEGIN TRAIN")
    main = main.replace("CASE 400\n    DOTRAIN 400", "CASE 400\n    DOTRAIN 400\nCASE 605\n    CALL H07_OPTIONS")
    main = main.replace("@EVENTCOMEND\n", '@EVENTCOMEND\nCALL KOJO_MESSAGE_SEND("COMMAND", 300, TARGET)\n', 1)
    (game/"ERB/MAIN.ERB").write_bytes(b"\xef\xbb\xbf" + main.encode("utf-8"))
    kojo = (ROOT/"tests/fixtures/kojo_native/KOJO.ERB").read_text(encoding="utf-8-sig")
    (game/"ERB/KOJO.ERB").write_bytes(b"\xef\xbb\xbf" + kojo.encode("utf-8"))
    originals = {p.relative_to(game).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                 for base in ("ERB", "CSV") for p in (game/base).iterdir() if p.is_file()}
    profile = {"Adapter": "tw-a-4910", "Id": "original-neutral-H07",
               "Files": {p: digest for p, digest in originals.items() if p.startswith("ERB/")}}
    if enabled:
        declarations = []
        name = ""
        definitions = {f["line"]: f["name"] for f in SourceDocument.load(kojo.encode("utf-8")).functions()}
        for number, line in enumerate(kojo.splitlines(), 1):
            name = definitions.get(number, name)
            values = None
            if "PRINT H07_ALPHA:" in line:
                values = {"Voice": "character", "CharacterNumber": 1, "Disposition": "original"}
            elif "PRINT H07_COMPANION:" in line:
                values = {"Voice": "character", "CharacterNumber": 2}
            elif "PRINTL H07_NARRATOR:" in line:
                values = {"Voice": "narrator"}
            elif "PRINTL H07_REFUSAL:" in line:
                values = {"Disposition": "explicit-refusal"}
            elif line.strip() == "RETURN 0" and number > 1 and "FLAG:80 == 3" in kojo.splitlines()[number-2]:
                values = {"Disposition": "intentional-silence"}
            if values is not None:
                declarations.append({"File": "ERB/KOJO.ERB", "Function": name, "Line": number, **values})
        check(len(declarations) == 5, "The original reviewed declarations moved.")
        profile["Kojo"] = {"Annotations": declarations}
    profile_path = folder/"region.json"
    profile_path.write_text(json.dumps(profile), encoding="utf-8")
    watch = folder/"watch.json"
    watch.write_text(json.dumps([{"Key": key, "Variable": "FLAG", "Indices": [index]}
        for key, index in (("gateCalls", 90), ("ableCalls", 91), ("predicateCalls", 92))]), encoding="utf-8")
    return game, originals, profile_path, watch


def fragments(records):
    """Use native UTF-16 offsets; Python code-point positions are not interchangeable."""
    for record in records:
        data = (record.get("Text") or "").encode("utf-16-le")
        for span in record.get("KojoSpans") or []:
            text = data[span["Start"]*2:(span["Start"]+span["Length"])*2].decode("utf-16-le")
            yield text, span["Context"], span


def run_one(project: Path, enabled: bool, *, exercise_ai: bool = False):
    with tempfile.TemporaryDirectory(prefix="next-kojo-") as name:
        folder = Path(name)
        game, originals, profile, watch = prepare(project, folder, enabled)
        endpoint, log = folder/"endpoint.json", folder/"host.log"
        probe = None
        if exercise_ai and enabled:
            from tools.ci.ai_kojo import KojoAIProbe
            probe = KojoAIProbe(folder, game, profile, endpoint)
        review_args = probe.player_ui_arguments(log) if probe is not None else []
        with log.open("w", encoding="utf-8") as output:
            host = subprocess.Popen([os.environ["GODOT_BIN"], "--headless", "--path", str(project),
                "res://Next/NextWorkbench.tscn", "--", "--game-root="+str(game),
                "--next-control="+str(endpoint), "--next-watch="+str(watch),
                "--next-region="+str(profile), *review_args], cwd=project, stdout=output, stderr=subprocess.STDOUT)
        client = None
        try:
            started = time.monotonic()
            while not endpoint.exists():
                check(host.poll() is None, "Host exited before endpoint: "+log.read_text(errors="replace")[-3000:])
                check(time.monotonic()-started < 30, "Endpoint timeout.")
                time.sleep(.02)
            client = NativeClient(endpoint)

            def wait(predicate):
                started = time.monotonic()
                frame = None
                while time.monotonic()-started < 20:
                    check(host.poll() is None, "Host exited during H07.")
                    frame = client.observe()["frame"]
                    if frame:
                        check(not frame.get("Error"), str(frame.get("Error")))
                        if not frame["Ended"] and predicate(frame):
                            return frame
                    time.sleep(.01)
                raise TimeoutError("Expected frame not reached: "+json.dumps(frame, ensure_ascii=False))

            def at(function):
                return wait(lambda f: f["FunctionName"] == function and f["RequestId"] >= 0)

            def choose(frame, value):
                if frame["TimeoutMs"] > 0:
                    wait(lambda f: f["RequestId"] != frame["RequestId"] and f["DecisionId"] == frame["DecisionId"])
                result = client.request("choose", context=frame["DecisionId"], value=str(value))
                check(result.get("queued"), "Choice rejected; do not retry unknown delivery: "+str(result))

            def history(first=0):
                result = []
                total = client.observe()["journalCount"]
                while first < total:
                    page = client.request("history", first=first, limit=256)
                    check(page.get("ok"), "History unavailable.")
                    rows = page["records"]
                    check(rows and rows[0]["Sequence"] == first + 1, "History gap.")
                    result.extend(rows)
                    first += len(rows)
                return result

            def trained_after(previous):
                return wait(lambda f: f["RequestId"] != previous["RequestId"] and
                            f["InputType"] == "IntValue" and f["FunctionName"] == "")

            first = at("MENU")
            check(bool(first.get("Kojo")) == enabled, "Optional trace mode changed.")
            choose(first, 400)
            mapped = at("COM400")
            choose(mapped, 22)
            journey = at("SKIP_MOVE")
            check(journey["Region"]["Current"]["Room"] == 53, "Premature arrival.")
            choose(journey, 1)
            arrived = at("MENU")
            check(arrived["Region"]["Movement"]["Progress"] == "arrived", "Movement did not finish.")
            choose(arrived, 500)
            choose(at("TARGET_CHANGE"), 1)
            ready = at("MENU")
            # Save/load are genuine original operations before entering the real train loop.
            choose(ready, 600)
            saved = wait(lambda f: f["FunctionName"] == "MENU" and f["RequestId"] != ready["RequestId"])
            choose(saved, 300)
            changed = wait(lambda f: f["FunctionName"] == "MENU" and f["RequestId"] != saved["RequestId"])
            epoch = changed.get("Kojo", {}).get("Epoch")
            choose(changed, 601)
            restored = wait(lambda f: f["FunctionName"] == "MENU" and f["RequestId"] != changed["RequestId"])
            check(restored["Region"]["Current"] == saved["Region"]["Current"], "Load did not restore.")
            if enabled:
                check(restored["Kojo"]["Epoch"] > epoch and restored["Region"]["Action"] is None,
                      "Load retained future trace/action context.")
            choose(restored, 604)
            ready = wait(lambda f: f["FunctionName"] == "" and f["InputType"] == "IntValue")
            results, sample = [], None
            options = None
            for mode in range(7):
                if options is None:
                    choose(ready, 605)
                    options = at("H07_OPTIONS")
                choose(options, mode)
                options = None
                idle = at("KOJO_MESSAGE_SEND")
                if enabled:
                    idle_trace = history()[-1].get("Kojo")
                    check(idle_trace and idle_trace["Phase"] == "wait" and
                          idle_trace["CommandRequestId"] is None,
                          "Unrelated event reused the last settled action or lost its wait.")
                    implicit = [r["Kojo"] for r in history() if r.get("Kojo") and
                                r["Kojo"]["Phase"] == "return" and
                                r["Kojo"]["Source"]["Function"] == "H07_IMPLICIT"]
                    check(implicit and implicit[-1]["Boundary"] == "implicit-return-not-settlement",
                          "Implicit return used the next function's source.")
                check(client.submit(idle, "")["queued"], "Unowned event WAIT rejected.")
                ready = trained_after(idle)
                start = client.observe()["journalCount"]
                before = ready
                choose(ready, 300)
                if mode in (0, 6):
                    question = at("H07_QUESTION")
                    check(question["Region"]["Action"]["FollowingTrainWait"] is None, "Question is not settlement.")
                    if enabled:
                        prior = history(start)
                        check(any(r.get("Kojo", {}).get("Phase") == "wait" for r in prior), "Input boundary absent.")
                    choose(question, 1 if mode == 0 else 2)
                pause = at("EVENTCOMEND")
                check(pause["Region"]["Action"]["FollowingTrainWait"] is None, "WAIT is not settlement.")
                check(client.submit(pause, "")["queued"], "Original WAIT rejected.")
                ready = trained_after(pause)
                effect = ready["Region"]["Action"]
                check(effect["FollowingRequestId"] == ready["RequestId"] and
                      effect["FollowingTrainWait"]["Spirit"] == field(before, 0, "BASE", 1)-3,
                      "Actual delayed cost changed.")
                rows = history(start)
                texts = [r.get("Text") for r in rows if r["Kind"] == "append"]
                results.append({"mode": mode, "text": texts, "world": ready["World"],
                                "position": ready["Region"]["Current"],
                                "spirit": field(ready, 0, "BASE", 1)})
                if probe is not None:
                    probe.event(client, ready, rows, mode)
                    if mode == 1:
                        def advance():
                            choose(ready, 605)
                            return at("H07_OPTIONS")
                        options = probe.advance_while_ui_reply_is_held(ready, advance)
                if not enabled:
                    check(all(not r.get("Kojo") and not r.get("KojoSpans") for r in rows), "Disabled trace emitted metadata.")
                    continue
                traces = [r["Kojo"] for r in rows if r.get("Kojo")]
                dispatch = [t for t in traces if t["Phase"] == "enter" and t["Source"]["Function"] == "KOJO_MESSAGE_SEND" and t["Event"] == "COMMAND"]
                check(len(dispatch) == 1 and dispatch[0]["CommandRequestId"] == before["RequestId"],
                      "Post-command dispatch not linked to the original action.")
                check(any(t["Phase"] == "settlement" for t in traces), "Actual train settlement absent.")
                check(any(t["Phase"] == "control" for t in traces), "Actual branch destinations absent.")
                resolver = next(t for t in traces if t["Phase"] == "return" and t["Source"]["Function"] == "M_KOJO_K1")
                check(resolver["Author"]["Prefix"] == ("" if mode == 2 else "_B" if mode == 1 else "_A"),
                      "Wrong actual author resolver.")
                if mode == 0:
                    fs = list(fragments(rows))
                    alpha = next(c for text, c, _ in fs if "H07_ALPHA" in text)
                    companion = next(c for text, c, _ in fs if "H07_COMPANION" in text)
                    check(alpha["Voice"]["CharacterNumber"] == 1 and companion["Voice"]["CharacterNumber"] == 2 and
                          companion["Target"] == 2, "Buffered mixed speakers attributed to flush-time TARGET.")
                    check(any(c["Voice"]["Kind"] == "narrator" for _, c, _ in fs), "Explicit narrator missing.")
                    aside = [c for text, c, _ in fs if "H07_IDLE" in text]
                    check(aside and all(c["Author"] is None and c["Route"] == "unknown" for c in aside),
                          "Nested unrelated dispatch inherited the outer author's identity/route.")
                    check(any("H07_UNKNOWN" in text and c["Voice"]["Kind"] == "unknown" for text, c, _ in fs),
                          "TARGET invented a speaker.")
                    wrap_line = next(i for i, line in enumerate(
                        (game/"ERB/KOJO.ERB").read_text(encoding="utf-8-sig").splitlines(), 1) if "PRINTL H07_WRAP" in line)
                    wrap = [(text, c, s) for text,c,s in fs if c["Source"]["Line"] == wrap_line]
                    check(len(wrap) > 1 and any(s["OriginOffset"] > 0 for _,_,s in wrap), "Wrapped source offset lost.")
                    check(any(r.get("Line", {}).get("IsLogicalLine") is False for r in rows if r["Kind"] == "append"),
                          "Physical wrapping collapsed into a paragraph boundary.")
                    check(any(t["Source"]["Function"] == "H07_ONCE" for t in traces), "Expression call missing.")
                    check(any(r["Kind"] == "remove" and r.get("Kojo", {}).get("Boundary") == "remove" for r in rows)
                          and any("H07_TRANSIENT" in (r.get("Text") or "") for r in rows),
                          "Native deletion lost its original output/source order.")
                    sample = {"records": rows, "frame": ready}
                elif mode == 1:
                    check(any(t["Source"]["Function"] == "M_KOJO_B_MESSAGE_COM_K1_300" for t in traces),
                          "Selected alternate author did not execute.")
                elif mode == 2:
                    check(any(t["Route"] == "native-generic" for t in traces), "Native fallback misclassified.")
                elif mode == 3:
                    check(any(t["Disposition"] == "intentional-silence" for t in traces), "Explicit silence absent.")
                elif mode == 4:
                    check(any(t["Disposition"] == "explicit-refusal" for t in traces), "Explicit refusal absent.")
                elif mode == 5:
                    check(not any(t["Disposition"] in ("intentional-silence", "supplementable") for t in traces),
                          "An empty unclassified branch was declared a gap/silence.")
                elif mode == 6:
                    check(any("H07_OTHER_CONDITION" in (t or "") for t in texts), "Alternate actual condition lost.")
            random_lines = [line for item in results for line in item["text"]
                            if line and line.startswith("H07_RANDOM:")]
            check(len(random_lines) == 2 and random_lines[0] != random_lines[1],
                  "RNG comparison must exercise a non-degenerate seeded stream.")
            timing = []
            for _ in range(30):
                started = time.perf_counter()
                check(client.observe()["frame"]["World"] == ready["World"], "Observation reexecuted predicate.")
                timing.append((time.perf_counter()-started)*1000)
            if enabled:
                db = folder/"catalog.sqlite"
                build(game, db)
                catalog = Catalog(db)
                try:
                    seen = set()
                    for row in history():
                        sources = []
                        if row.get("Kojo"):
                            sources.extend([row["Kojo"]["Source"], row["Kojo"].get("Selected")])
                        sources.extend(s["Context"]["Source"] for s in row.get("KojoSpans") or [])
                        for source in sources:
                            if not source or not source["Revision"] or source["Line"] < source["DefinitionLine"]:
                                continue
                            key = (source["File"], source["Function"], source["DefinitionLine"], source["Line"])
                            if key in seen: continue
                            loc = catalog.locate_native(path=source["File"], revision=source["Revision"],
                                function=source["Function"], definition_line=source["DefinitionLine"], line=source["Line"])
                            check(loc["start"] < loc["end"] and loc["offset_unit"] == "byte", "Bad native source join.")
                            seen.add(key)
                finally:
                    catalog.close()
                check(len(seen) > 20, "Source joins did not cover the actual route.")
                if probe is not None:
                    def restore_for_late_reply():
                        previous_session = ready["SessionId"]
                        check(client.request("restart").get("completed"), "Real restart failed during model request.")
                        fresh = wait(lambda f: f["SessionId"] != previous_session and f["FunctionName"] == "MENU")
                        choose(fresh, 601)
                        loaded = wait(lambda f: f["FunctionName"] == "MENU" and f["RequestId"] != fresh["RequestId"])
                        check(loaded["Region"]["Action"] is None and
                              loaded["Region"]["Current"] == saved["Region"]["Current"],
                              "Original LOAD retained future action or lost saved position.")
                        return loaded
                    ready = probe.after_route(restore_for_late_reply)
                bad = json.loads(profile.read_text(encoding="utf-8"))
                bad["Kojo"]["Annotations"][0]["Voice"] = "invalid-role"
                profile.write_text(json.dumps(bad), encoding="utf-8")
                old_session = ready["SessionId"]
                check(client.request("restart").get("completed"), "Native restart did not complete.")
                fallback = wait(lambda f: f["SessionId"] != old_session and f["FunctionName"] == "MENU")
                check(fallback["Kojo"]["Status"] == "unavailable" and fallback["Region"]["Status"] == "observed",
                      "Bad optional annotation blocked the native game or was silently accepted.")
                choose(fallback, 300)
                wait(lambda f: f["FunctionName"] == "MENU" and f["RequestId"] != fallback["RequestId"])
            for path, digest in originals.items():
                check(hashlib.sha256((game/path).read_bytes()).hexdigest() == digest, "Source changed: "+path)
            return {"enabled": enabled, "results": results, "sample": sample,
                    "sourceUnchanged": True, "observeMs": timing,
                    "observeMedianMs": statistics.median(timing),
                    "sourceJoins": len(seen) if enabled else 0,
                    "invalidAnnotationNativeFallback": enabled,
                    "ai": probe.report() if probe is not None else None}
        finally:
            try:
                if host.poll() is None and client:
                    try:
                        client.request("close")
                    except (ConnectionError, OSError):
                        pass  # Unknown delivery is never retried.
                    check(host.wait(timeout=20) == 0, "Host close failed.")
            finally:
                if host.poll() is None:
                    host.terminate()
                    host.wait(timeout=10)
            text = log.read_text(encoding="utf-8", errors="replace")
            print(text)
            check(not any(line.lstrip().lower().startswith(("error:", "script error:", "unhandled exception"))
                          for line in text.splitlines()), "Native errors must fail even after PASS.")
            shutdown = [json.loads(line.split(":PASS ", 1)[1]) for line in text.splitlines()
                        if line.startswith("ERATW_NATIVE_SHUTDOWN:PASS ")]
            check(len(shutdown) == 1 and all(shutdown[0].get(k) is True for k in
                  ("nativeStopped", "processingStopped", "readerReleased")), "Shutdown unverified.")


def run(project: Path, *, exercise_ai: bool = False):
    on = run_one(project.resolve(), True, exercise_ai=exercise_ai)
    off = run_one(project.resolve(), False)
    check(on["results"] == off["results"], "Observation changed native text, RNG, predicate count or settlement.")
    report = {"actualVm": True, "scope": "original H07 only; no private game / model / physical UI",
              "enabled": on, "disabled": off, "parity": True, "cloudRequests": 0}
    print("ERATW_KOJO:PASS "+json.dumps(report))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--ai", action="store_true", help="Exercise existing AI JSONL on the same original route.")
    args = parser.parse_args()
    run(args.project, exercise_ai=args.ai)
