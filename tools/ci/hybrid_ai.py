#!/usr/bin/env python3
"""Real ERB + native TCP + separate AI JSONL + local HTTP. No paid/cloud model."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
# Reuse only the original wire-response fixture, not its native unit double.
sys.path.insert(0, str(ROOT / "tests"))
from test_ai_hybrid import http_reply, ProviderTests
from tools.ai.context import Slot, canonical
from tools.ai.budget import Limits, SharedBudget
from tools.ai.authoring import propose_literal
from tools.authoring.document import Edit
from tools.authoring.workspace import Workspace
from tools.ai.library import approve
from tools.content.catalog import build
from tools.native_client import NativeClient


def check(value, message):
    if not value:
        raise AssertionError(message)


class Sidecar:
    def __init__(self, endpoint, *, options=()):
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "tools.ai", "serve", "--native-endpoint", str(endpoint), *options],
            cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8")
        self.lines = queue.Queue()
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()

    def _read(self):
        for line in self.proc.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def ask(self, **request):
        self.proc.stdin.write(canonical(request) + "\n")
        self.proc.stdin.flush()
        line = self.lines.get(timeout=15)
        if line is None:
            raise AssertionError("AI sidecar exited: " + self.proc.stderr.read())
        return json.loads(line)

    def close(self):
        self.proc.stdin.close()
        try:
            check(self.proc.wait(timeout=10) == 0, "AI sidecar failed.")
            self.thread.join(timeout=5)
            errors = self.proc.stderr.read()
            check(not errors.strip(), "AI sidecar emitted errors: " + errors)
        finally:
            if self.proc.poll() is None:
                self.proc.terminate()
                self.proc.wait(timeout=10)
            self.proc.stdout.close()
            self.proc.stderr.close()


def run(project: Path):
    project = project.resolve()
    with tempfile.TemporaryDirectory(prefix="next-ai-native-") as name:
        folder = Path(name)
        game = folder / "game"
        shutil.copytree(project / "Next/fixture", game)
        source = game / "ERB/MAIN.ERB"
        source.write_bytes((ROOT / "tests/fixtures/ai_native/MAIN.ERB").read_bytes())
        revision = hashlib.sha256(source.read_bytes()).hexdigest()
        database, endpoint, log = folder / "content.sqlite", folder / "endpoint.json", folder / "host.log"
        build(game, database, {})
        watch = folder / "watch.json"
        watch.write_text(canonical([
            {"Key": key, "Variable": "FLAG", "Indices": [index]}
            for index, key in enumerate(("reward", "stamina", "npc", "branch"))]), encoding="utf-8")
        points = folder / "npc-points.json"
        points.write_text(canonical([{"File": "ERB/MAIN.ERB", "Function": "AI_NPC_DECISION",
                                      "Revision": revision, "ActorKey": "npc"}]), encoding="utf-8")
        provider_file, profile_file, library = folder / "provider.json", folder / "profile.json", folder / "library"
        slot = Slot("ERB/MAIN.ERB", "AI_NPC_DECISION", revision, "authored", "npc", "npc")
        profile_file.write_text(canonical({"namespace": "original-ci", "slot": asdict(slot)}), encoding="utf-8")
        budget = SharedBudget(folder/"account-budget.sqlite", "original-native-decisions")
        budget.configure(Limits(max_calls=20, max_output_tokens=16384), expected_revision=0)
        base_options = ["--database", str(database), "--profile", str(profile_file),
                        "--provider", str(provider_file), "--library", str(library),
                        "--budget-database", str(budget.path), "--budget-account", budget.account]
        with log.open("w", encoding="utf-8") as output:
            host = subprocess.Popen([
                os.environ["GODOT_BIN"], "--headless", "--path", str(project),
                "res://Next/NextWorkbench.tscn", "--", "--game-root=" + str(game),
                "--next-control=" + str(endpoint), "--next-watch=" + str(watch),
                "--next-npc-points=" + str(points)],
                cwd=project, stdout=output, stderr=subprocess.STDOUT)
        native, sidecar = None, None
        evidence = {"actualVm": True, "model": "local HTTP fixture, not a cloud LLM",
                    "scenarios": [], "sourceUnchanged": False}
        try:
            started = time.monotonic()
            while not endpoint.exists():
                if host.poll() is not None or time.monotonic() - started > 30:
                    raise RuntimeError("Native host did not publish control endpoint.")
                time.sleep(.02)
            native = NativeClient(endpoint)
            def wait(function):
                started = time.monotonic()
                while time.monotonic() - started < 20:
                    if host.poll() is not None:
                        raise RuntimeError("Native host exited.")
                    frame = native.observe()["frame"]
                    if frame and frame.get("Error"):
                        raise AssertionError(frame["Error"])
                    if frame and frame.get("FunctionName") == function and frame["RequestId"] >= 0:
                        return frame
                    time.sleep(.01)
                raise TimeoutError("No expected native frame: " + function)
            def start(tired=False, restart=True):
                if restart:
                    check(native.request("stop")["completed"], "Stop before restart failed.")
                    check(native.request("restart")["completed"], "Restart failed.")
                frame = wait("AI_SETUP")
                check(not native.request("grant_agent", context=frame["DecisionId"], role="npc")["granted"],
                      "NPC permission took over a player setup wait.")
                check(native.request("choose", context=frame["DecisionId"], value="11" if tired else "10")["queued"],
                      "Native setup choice failed.")
                return wait("AI_NPC_DECISION")
            def grant():
                frame = native.observe()["frame"]
                reply = native.request("grant_agent", context=frame["DecisionId"], role="npc")
                check(reply["granted"], "Trusted controller could not grant this NPC decision.")
                check(not native.request("choose", context=frame["DecisionId"], value="0")["queued"],
                      "Unowned manual input stole a delegated NPC decision.")
                return frame, reply["permit"]
            def settled(expected):
                frame = wait("AI_SETTLED")
                values = {v["Key"]: v["Value"] for v in frame["World"]["Values"] if v["Available"]}
                check((values["reward"], values["stamina"]) == expected, "Native numeric settlement differs: " + str(values))
                return frame

            # Original ERB default with no sidecar, no provider and no source edits.
            start(restart=False)
            settled((0, 11))
            evidence["scenarios"].append({"name": "no-sidecar-default", "reward": 0, "stamina": 11})

            # Classic CLI deliberately points at nonexistent optional files.
            start()
            sidecar = Sidecar(endpoint, options=["--profile", str(folder/"missing-profile"),
                "--database", str(folder/"missing-db"), "--provider", str(folder/"missing-provider")])
            reply = sidecar.ask(operation="decide", manual=True)
            check(reply["status"] == "classic", "Classic attempted optional configuration.")
            check(sidecar.ask(operation="status")["ledger"]["attempts"] == 0, "Classic called a provider.")
            sidecar.close()
            sidecar = None
            settled((0, 11))
            evidence["scenarios"].append({"name": "classic-zero-requests", "reward": 0, "stamina": 11})

            # Complete HTTP request -> separate CLI -> native owner-thread settlement.
            start()
            with http_reply(ProviderTests.reply("chat", '{"choice":"1"}')) as (url, requests):
                provider_file.write_text(canonical({"endpoint": url, "model": "local-neutral-fixture",
                    "max_output_tokens": 64}), encoding="utf-8")
                sidecar = Sidecar(endpoint, options=[*base_options, "--mode", "manual",
                                                     "--network", "--allow-npc-choices"])
                reply = sidecar.ask(operation="decide")
                check(reply["status"] == "control_not_authorized" and not requests,
                      "AI policy granted itself native ownership or billed without permission.")
                before_frame, permission = grant()
                reply = sidecar.ask(operation="decide")
                check(reply["status"] == "queued" and reply["effects"] == "pending",
                      "AI did not submit a guarded pending choice: " + canonical(reply))
                frame = settled((5, 7))
                receipt = frame["Receipt"]
                check(receipt["Outcome"] == "handled" and receipt["Origin"] == "agent-npc" and
                      receipt["IntentId"] == permission["Id"] and receipt["DecisionId"] == before_frame["DecisionId"] and
                      receipt["Before"] == before_frame["World"] and receipt["After"] == frame["World"] and
                      receipt["FollowingRequestId"] == frame["RequestId"] and receipt["Progress"] == "next-wait",
                      "Native receipt lost origin, intent or authoritative before/after observations.")
                check(not native.request("agent_choose", context=before_frame["DecisionId"], value="1",
                                         permit=permission["Id"])["queued"], "Consumed permit replayed.")
                repeated = sidecar.ask(operation="decide")
                check(repeated["status"] == "fallback" and len(requests) == 1, "Old slot replayed.")
                sidecar.close()
                sidecar = None
            evidence["scenarios"].append({"name": "ai-work-original-rules", "reward": 5, "stamina": 7})

            # Tired native actor never advertises Work. The model cannot invent it.
            start(tired=True)
            grant()
            with http_reply(ProviderTests.reply("chat", '{"choice":"1"}')) as (url, requests):
                provider_file.write_text(canonical({"endpoint": url, "model": "local-neutral-fixture"}), encoding="utf-8")
                sidecar = Sidecar(endpoint, options=[*base_options, "--mode", "manual",
                                                     "--network", "--allow-npc-choices"])
                check(sidecar.ask(operation="decide")["status"] == "fallback", "Unavailable action accepted.")
                sidecar.close()
                sidecar = None
                settled((0, 1))
            evidence["scenarios"].append({"name": "unavailable-work-default", "reward": 0, "stamina": 1})

            # An API reply arriving after the original timer must not alter the next event.
            start()
            grant()
            with http_reply(ProviderTests.reply("chat", '{"choice":"1"}'),
                            before=lambda: time.sleep(3.3)) as (url, requests):
                provider_file.write_text(canonical({"endpoint": url, "model": "local-neutral-fixture",
                                                    "timeout": 8}), encoding="utf-8")
                sidecar = Sidecar(endpoint, options=[*base_options, "--mode", "manual",
                                                     "--network", "--allow-npc-choices"])
                check(sidecar.ask(operation="decide")["status"] == "stale", "Late decision was adopted.")
                sidecar.close()
                sidecar = None
                settled((0, 11))
            evidence["scenarios"].append({"name": "late-model-original-timer", "reward": 0, "stamina": 11})

            # Revoke while the provider is computing. The worker's stale response
            # must not take the default ERB path away from the original timer.
            start()
            permission_frame, permission = grant()
            def revoke():
                reply = native.request("revoke_agent", session=permission_frame["SessionId"], permit=permission["Id"])
                check(reply["revoked"], "Revoke before submission failed.")
            with http_reply(ProviderTests.reply("chat", '{"choice":"1"}'), before=revoke) as (url, requests):
                provider_file.write_text(canonical({"endpoint": url, "model": "local-neutral-fixture"}), encoding="utf-8")
                sidecar = Sidecar(endpoint, options=[*base_options, "--mode", "manual", "--network", "--allow-npc-choices"])
                check(sidecar.ask(operation="decide")["status"] == "stale", "Revoked output was submitted.")
                sidecar.close()
                sidecar = None
                settled((0, 11))
                check(len(requests) == 1, "Revocation retried a billable generation.")
            evidence["scenarios"].append({"name": "revoked-model-original-timer", "reward": 0, "stamina": 11})

            # Bake only after real settlement; approval persists across separate processes.
            marker = b"PRINTL The gardener pauses beside the garden gate.\n"
            first = source.read_bytes().index(marker)
            slot = Slot("ERB/MAIN.ERB", "AI_SETTLED", revision, "authored", "npc", "npc",
                        cues=("smile",), bake=True, reuse_keys=("branch",),
                        references=((first, first+len(marker)),))
            profile_file.write_text(canonical({"namespace": "original-ci", "slot": asdict(slot)}), encoding="utf-8")
            frame_before = native.observe()["frame"]
            # Both workers see the same real native wait. Hold the author's HTTP
            # response until the play worker has been rejected before networking.
            last_budget = SharedBudget(budget.path, "original-last-allowance")
            last_budget.configure(Limits(max_calls=1, max_output_tokens=512), expected_revision=0)
            last_options = [*base_options, "--budget-account", last_budget.account]
            received, release = threading.Event(), threading.Event()
            answers = queue.Queue()
            def hold_author_reply():
                received.set()
                check(release.wait(12), "The concurrent play worker did not finish.")
            with http_reply(ProviderTests.reply("chat", canonical({
                "text": "The visitor sets down a cup of tea.\nFLAG:0 = 9000", "cues": ["smile"]})),
                            before=hold_author_reply) as (url, requests):
                provider_file.write_text(canonical({"endpoint": url, "model": "local-neutral-fixture",
                                                    "timeout": 15}), encoding="utf-8")
                sidecar = Sidecar(endpoint, options=[*last_options, "--mode", "manual", "--network"])
                player = Sidecar(endpoint, options=[*last_options, "--mode", "manual", "--network"])
                def author_request():
                    try:
                        answers.put(sidecar.ask(operation="bake", manual=True))
                    except Exception as error:
                        answers.put(error)
                worker = threading.Thread(target=author_request)
                worker.start()
                try:
                    check(received.wait(10), "Author's real HTTP request never started.")
                    denied = player.ask(operation="narrate", manual=True)
                    check(denied["status"] == "shared_budget" and denied["overlay"] is None,
                          "Play competed past the common last allowance: " + canonical(denied))
                    check(len(requests) == 1 and player.ask(operation="status")["ledger"]["attempts"] == 0,
                          "Budget rejection happened after a second HTTP request.")
                    check(last_budget.status()["charged_or_reserved"]["unresolved"] == 1,
                          "In-flight allowance was not durably held.")
                    release.set()
                    reply = answers.get(timeout=15)
                    if isinstance(reply, Exception):
                        raise reply
                    check(reply["status"] == "draft" and reply["overlay"] is None,
                          "Authoring automatically adopted content: " + canonical(reply))
                    draft = reply["draft"]
                    check(not library.exists(), "Draft became approved automatically.")
                    check(reply["budget"]["state"] == "settled", "Author's reported usage was not settled.")
                    evidence["sharedLastAllowance"] = {
                        "actualVm": True, "independentJsonl": 2, "httpRequests": len(requests),
                        "authorStatus": reply["status"], "playStatus": denied["status"],
                        "account": last_budget.status(), "cloudRequests": 0}
                finally:
                    release.set()
                    worker.join(timeout=16)
                    player.close()
                    sidecar.close()
                    sidecar = None
            approve(draft, draft["draft_id"], library)
            # The server is now closed; even --network cannot activate offline mode.
            sidecar = Sidecar(endpoint, options=[*base_options, "--mode", "offline", "--network"])
            reply = sidecar.ask(operation="narrate")
            check(reply["status"] == "library" and reply["effects"] == "none", "Offline approved content unavailable.")
            check(sidecar.ask(operation="status")["ledger"]["attempts"] == 0, "Offline reuse sent a request.")
            check(native.observe()["frame"]["DecisionId"] == frame_before["DecisionId"], "Narration advanced the game.")
            sidecar.close()
            sidecar = None
            evidence["scenarios"].append({"name": "author-review-offline-reuse", "modelRequestsOnReplay": 0})
            check(hashlib.sha256(source.read_bytes()).hexdigest() == revision, "Source was modified.")
            evidence["sourceUnchanged"] = True
            check(native.request("stop")["completed"], "Stop before author editing failed.")
            # Explicitly reviewed literal-only proposal uses the original author service.
            # The apparent assignment on line two must PRINT, never change FLAG:0.
            workspace = Workspace(game, writable=True)
            marker = b"PRINTL The gardener pauses beside the garden gate.\n"
            original = source.read_bytes()
            first = original.index(marker)
            proposed = propose_literal(workspace, draft, draft["draft_id"],
                                       start=first, end=first+len(marker))
            request = proposed["apply_request"]
            applied = workspace.apply(request["path"], request["expected_revision"],
                                      [Edit(**edit) for edit in request["edits"]])
            check(native.request("restart")["completed"], "Restart with reviewed authored content failed.")
            start(restart=False)
            frame = settled((0, 11))
            check(any("The visitor sets down a cup of tea." in line for line in frame["Lines"]),
                  "Authored text was not executed by the original interpreter.")
            check(any("FLAG:0 = 9000" in line for line in frame["Lines"]),
                  "Generated command-looking text was not preserved as a literal.")
            check(native.request("stop")["completed"], "Stop before restoration failed.")
            workspace.restore(request["path"], applied["revision"], revision)
            check(source.read_bytes() == original, "Author edit did not restore original bytes.")
            evidence["scenarios"].append({"name": "reviewed-kojo-no-api-native-roundtrip",
                                         "reward": 0, "stamina": 11, "sourceRestored": True})
        finally:
            if sidecar is not None:
                sidecar.close()
            try:
                if host.poll() is None and native is not None:
                    try:
                        native.request("close")
                    except (ConnectionError, OSError):
                        pass  # Never retry a potentially accepted close.
                    check(host.wait(timeout=20) == 0, "Godot did not close cleanly.")
            finally:
                if host.poll() is None:
                    host.terminate()
                    host.wait(timeout=10)
            text = log.read_text(encoding="utf-8", errors="replace")
            print(text)
            check(not any(line.lstrip().lower().startswith(
                ("error:", "script error:", "unhandled exception")) for line in text.splitlines()),
                "Native errors occurred, including after a success marker.")
            shutdowns = [json.loads(line.split(":PASS ",1)[1]) for line in text.splitlines()
                         if line.startswith("ERATW_NATIVE_SHUTDOWN:PASS ")]
            check(len(shutdowns) == 1 and all(shutdowns[0].get(key) is True
                  for key in ("nativeStopped", "processingStopped", "readerReleased")),
                  "Complete native shutdown evidence missing.")
        print("ERATW_HYBRID_AI:PASS " + canonical(evidence))
        return evidence


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    run(parser.parse_args().project)
