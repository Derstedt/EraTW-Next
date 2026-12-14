"""A01 assertions on the existing H07 route, using real native/JSONL/HTTP processes.

Imported only by kojo_trace's optional AI acceptance lane. No new player service,
provider adapter, simulated interpreter or private-game fixtures.
"""
from __future__ import annotations

from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import queue
import statistics
import subprocess
import sys
import threading
import time

from tools.ai.context import Slot, canonical, live_guard
from tools.ai.budget import Limits, SharedBudget
from tools.authoring.document import SourceDocument
from tools.content.catalog import build
from tools.ci.hybrid_ai import Sidecar, check, http_reply, ProviderTests


class KojoAIProbe:
    def __init__(self, folder: Path, game: Path, region: Path, endpoint: Path):
        self.folder, self.endpoint = folder, endpoint
        self.database, self.library = folder/"ai-content.sqlite", folder/"ai-approved"
        self.profile, self.provider = folder/"ai-profile.json", folder/"ai-provider.json"
        source = (game/"ERB/KOJO.ERB").read_bytes()
        doc = SourceDocument.load(source)
        definitions = {f["line"]: f["name"] for f in doc.functions()}
        config = json.loads(region.read_text(encoding="utf-8"))
        declarations, function = [], ""
        for line, text in enumerate(doc.text.splitlines(), 1):
            function = definitions.get(line, function)
            if any(token in text for token in (
                    "PRINTL H07_BETA:", "PRINTL H07_GENERIC:", "PRINTL H07_OTHER_CONDITION")):
                declarations.append({"File": "ERB/KOJO.ERB", "Function": function,
                                     "Line": line, "Disposition": "supplementable"})
        check(len(declarations) == 3, "Original reviewed supplement annotations moved.")
        config["Kojo"]["Annotations"].extend(declarations)
        region.write_text(canonical(config), encoding="utf-8")
        build(game, self.database, {})
        slot = Slot("ERB/KOJO.ERB", "KOJO_MESSAGE_SEND",
                    hashlib.sha256(source).hexdigest(), coverage="empty")
        self.profile.write_text(canonical({"namespace": "original-A01-event-only",
            "slot": asdict(slot), "character_notes": "Neutral original riverside conversation."}), encoding="utf-8")
        self.budget = SharedBudget(folder/"ai-budget.sqlite", "original-A01-A03")
        self.budget.configure(Limits(max_calls=4, max_output_tokens=256), expected_revision=0)
        self.binding = ["--database", str(self.database), "--profile", str(self.profile),
                        "--budget-database", str(self.budget.path), "--budget-account", self.budget.account]
        self.cases, self.requests = [], 0
        self.last_selection = None
        self.sample = None
        self.client_preview = None
        self.client_preview_count = 0
        self.once_ticket = None

    def provider_config(self, url):
        self.provider.write_text(canonical({"endpoint": url, "model": "local-neutral-fixture",
            "max_output_tokens": 64, "timeout": 15}), encoding="utf-8")

    @staticmethod
    def select(frame, records):
        roots = [r for r in records if r.get("Kojo") and r["Kojo"]["Phase"] == "enter"
                 and r["Kojo"]["CallId"] == r["Kojo"]["RootId"]
                 and r["Kojo"]["Event"] == "COMMAND" and r["Kojo"]["EventNumber"] == 300]
        check(len(roots) == 1, "Select the actual naturally entered command event.")
        trace = roots[0]["Kojo"]
        return {"session": frame["SessionId"], "epoch": trace["Epoch"], "root": trace["RootId"],
                "command_request": trace["CommandRequestId"], "first": records[0]["Sequence"]-1}

    def player_ui_arguments(self, log):
        self.ui_log, self.ui_gate = log, self.folder / "approved-ui-ready"
        repository = Path(__file__).resolve().parents[2]
        # Replace only this fixture's worker root. The wrapper holds a genuine
        # one-shot stdout reply; production launcher and reader are unchanged.
        worker = self.folder / "review-worker"
        (worker / "tools").mkdir(parents=True)
        self.slow_ready, self.slow_release = (self.folder / f"review-{name}" for name in ("ready", "release"))
        (worker / "tools/player_offline_once.py").write_text(
            "import json, subprocess, sys, time\n"
            "from pathlib import Path\n"
            f"root = {str(repository)!r}\n"
            f"ready = Path({str(self.slow_ready)!r})\n"
            f"release = Path({str(self.slow_release)!r})\n"
            "result = subprocess.run([sys.executable, '-m', 'tools.player_offline_once', *sys.argv[1:]], "
            "cwd=root, input=sys.stdin.buffer.read(), capture_output=True, timeout=5)\n"
            "if result.returncode == 0 and not ready.exists():\n"
            "    answer = json.loads(result.stdout)\n"
            "    assert answer['status'] == 'ready' and answer['text'] == 'The sound of the river lingers.'\n"
            "    ready.touch()\n"
            "    until = time.monotonic() + 5\n"
            "    while not release.exists() and time.monotonic() < until:\n"
            "        time.sleep(.01)\n"
            "sys.stdout.buffer.write(result.stdout)\n"
            "raise SystemExit(result.returncode)\n",
            encoding="utf-8")
        return [
            # A01 exercises the reader in a supported layout, not the engine's
            # implicit headless size (which can hide the review control).
            "--next-window-size=1280x720",
            "--next-review-python=" + sys.executable, "--next-review-root=" + str(worker),
            "--next-review-database=" + str(self.database), "--next-review-profile=" + str(self.profile),
            "--next-review-library=" + str(self.library), "--next-review-test-gate=" + str(self.ui_gate),
        ]

    def _wait_for_ui(self, marker, *, timeout=12):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            # The host log remains local to the original temporary fixture.
            if marker in self.ui_log.read_text(encoding="utf-8", errors="replace"):
                return
            time.sleep(.03)
        raise AssertionError("The real Godot reviewed-supplement control did not reach " + marker)

    def _player_once(self, ticket):
        result = subprocess.run(
            [sys.executable, "-m", "tools.player_offline_once", "--native-endpoint", str(self.endpoint),
             "--database", str(self.database), "--profile", str(self.profile),
             "--library", str(self.library)],
            cwd=Path(__file__).resolve().parents[2],
            input=canonical(ticket) + "\n", capture_output=True, text=True, encoding="utf-8", timeout=20)
        check(result.returncode == 0 and not result.stderr,
              "Private one-shot offline renderer bridge failed: " + result.stderr)
        return json.loads(result.stdout)

    def event(self, native, frame, records, mode):
        selection = self.select(frame, records)
        self.last_selection = selection
        from tools.player_supplement import PreviewTicket, read_reviewed_supplement, still_current
        from tools.ai.execution import ExecutionSelection
        ticket = PreviewTicket(ExecutionSelection(**selection), live_guard(frame), generation=1)
        check(frame["FunctionName"] == "" and frame["Region"]["Action"]["FollowingTrainWait"] is not None,
              "The probe must run after kojo returns and original delayed settlement completes.")
        expected = ("original_preferred", "generated", "generated", "author_silence",
                    "author_refusal", "coverage_unknown", "generated")[mode]
        if mode == 0:
            # Classic ignores even missing optional files and an executed-event selection.
            classic = Sidecar(self.endpoint, options=["--profile", str(self.folder/"missing"),
                "--database", str(self.folder/"missing-db"), "--provider", str(self.folder/"missing-api")])
            try:
                check(classic.ask(execution=selection)["status"] == "classic", "Classic opened optional configuration.")
                check(classic.ask(operation="status")["ledger"]["attempts"] == 0, "Classic issued a request.")
            finally:
                classic.close()

        payload = ProviderTests.reply("chat", canonical({"text": "The sound of the river lingers.", "cues": []}))
        timings = []
        with http_reply(payload) as (url, requests):
            self.provider_config(url)
            options = [*self.binding, "--provider", str(self.provider), "--library", str(self.library),
                       "--mode", "manual" if mode == 1 else "gaps", "--network", "--max-calls", "1"]
            sidecar = Sidecar(self.endpoint, options=options)
            try:
                if mode == 1:
                    check(read_reviewed_supplement(sidecar.ask, native.observe, ticket, lambda: 1) is None and
                          not requests, "Player preview used a network-configured sidecar.")
                    check(sidecar.ask(execution=selection)["status"] == "original_preferred" and not requests,
                          "Manual mode generated without an explicit request.")
                started = time.perf_counter()
                reply = sidecar.ask(execution=selection, manual=mode == 1)
                timings.append((time.perf_counter()-started)*1000)
                check(reply["status"] == expected, f"Mode {mode}: expected {expected}, got {reply}")
                check(reply["effects"] == "none", "Narration acquired rule effects.")
                check(len(requests) == int(expected == "generated"), "Protected/unknown content was billed.")
                if expected == "generated":
                    check(reply["placement"] == "supplement-after-native-event" and reply["native_output"],
                          "Original event fragments must remain separate from the current action menu.")
                    for _ in range(3):
                        started = time.perf_counter()
                        reused = sidecar.ask(execution=selection, manual=True)
                        timings.append((time.perf_counter()-started)*1000)
                        check(reused["status"] == "session_reuse", "Repeated view generated a second request.")
                    check(len(requests) == 1, "Repeated event request was billed.")
                    body = requests[0]["body"]
                    dynamic = json.loads(body["messages"][-1]["content"])["observation"]
                    check(set(dynamic) == {"viewpoint", "event", "native_output", "place"},
                          "Detailed runtime trace or arbitrary world fields reached the model.")
                    rendered = canonical(body)
                    for private in ("gateCalls", "ableCalls", "predicateCalls", "H07_IDLE"):
                        check(private not in rendered, "QA watch/unrelated nested event leaked: "+private)
                    texts = [part["text"] for part in dynamic["native_output"]]
                    check(not any(t in ("Listen", "Thank them", "1", "2") for t in texts),
                          "Native choices or echoed input became model dialogue.")
                    draft_path = self.folder/"reviewed-draft.json"
                    draft_path.write_text(canonical(reply["draft"]), encoding="utf-8")
                    # Human-review simulation is explicit and separate from the runtime process.
                    approved = subprocess.run([sys.executable, "-m", "tools.ai", "approve",
                        "--draft", str(draft_path), "--reviewed-id", reply["draft"]["draft_id"],
                        "--library", str(self.library)], cwd=Path(__file__).resolve().parents[2],
                        capture_output=True, text=True, encoding="utf-8", timeout=10)
                    check(approved.returncode == 0 and json.loads(approved.stdout)["status"] == "approved",
                          "Explicit exact-draft approval failed.")
                    self.sample = {"selection": selection, "response": reply,
                                   "request_body_bytes": len(canonical(body).encode("utf-8"))}
                else:
                    check(sidecar.ask(execution=selection, manual=True)["status"] == expected and not requests,
                          "Manual request overrode protected or unknown native intent.")
                status = sidecar.ask(operation="status")
                check(status["ledger"]["attempts"] == len(requests), "Request accounting differs.")
                check(status["shared_budget"]["charged_or_reserved"]["calls"] == self.requests+len(requests),
                      "A fresh AI process reset shared account usage.")
                if expected == "generated":
                    check(reply["budget"]["state"] == "settled", "Reported usage did not settle the reservation.")
            finally:
                sidecar.close()
            request_count = len(requests)
        # The HTTP server is now stopped. This is a distinct runtime process.
        offline = Sidecar(self.endpoint, options=[*self.binding, "--mode", "offline",
                          "--library", str(self.library), "--provider", str(self.folder/"absent-api")])
        try:
            result = offline.ask(execution=selection)
            check(result["status"] == ("library" if expected == "generated" else expected),
                  "Offline review reuse/protection differs from live evidence.")
            check(offline.ask(operation="status")["ledger"]["attempts"] == 0, "Offline billed a model.")
            # Exercise the actual consumer against an independent, offline
            # JSONL process and the same live native endpoint.
            preview = read_reviewed_supplement(offline.ask, native.observe, ticket, lambda: 1)
            if expected == "generated":
                check(preview is not None and preview.text == "The sound of the river lingers." and
                      still_current(preview, native.observe, lambda: 1) and
                      not still_current(preview, native.observe, lambda: 2),
                      "Client failed to adopt only the reviewed text in the current panel.")
                self.client_preview = (preview, native.observe)
                self.client_preview_count += 1
            else:
                check(preview is None, "Client displayed protected/unknown original output as a supplement.")
            check(offline.ask(operation="status")["ledger"]["attempts"] == 0,
                  "Client-side preview issued an offline model request.")
        finally:
            offline.close()
        if mode == 6:
            self.once_ticket = {"execution": selection, "generation": 12,
                "wait": {key: frame[key] for key in ("SessionId", "DecisionId", "RequestId", "Revision")}}
            once = self._player_once(self.once_ticket)
            check(once == {"status": "ready", "generation": 12, "wait": self.once_ticket["wait"],
                           "identity": result["execution"]["identity"],
                           "text": "The sound of the river lingers."},
                  "The actual offline one-shot reply did not bind the selected event to the pinned wait.")
            wrong = {**self.once_ticket, "wait": {**self.once_ticket["wait"], "Revision": frame["Revision"] + 1}}
            check(self._player_once(wrong) == {"status": "unavailable"},
                  "A stale/incorrect observed revision was accepted at the one-shot boundary.")
            self.ui_gate.touch()
            self._wait_for_ui("ERATW_OFFLINE_REVIEW_UI:PASS")
        check(live_guard(native.observe()["frame"]) == live_guard(frame),
              "Reading/AI altered the current native wait, world, receipt or evidence.")
        self.requests += request_count
        self.cases.append({"mode": mode, "status": expected, "requests": request_count,
            "offline": result["status"], "execution": reply.get("execution"),
            "runtimeStepMs": timings, "runtimeStepMedianMs": statistics.median(timings),
            "historyBytes": len(canonical(records).encode("utf-8")),
            "promptBytes": self.sample["request_body_bytes"] if expected == "generated" else 0})

    def advance_while_ui_reply_is_held(self, frame, advance):
        Path(str(self.ui_gate) + ".slow").touch()
        until = time.monotonic() + 6
        while not self.slow_ready.exists() and time.monotonic() < until:
            time.sleep(.02)
        check(self.slow_ready.exists(), "The deliberately held worker did not produce a valid approved reply.")
        try:
            started = time.monotonic()
            next_wait = advance()
            check(next_wait["SessionId"] == frame["SessionId"] and
                  next_wait["RequestId"] != frame["RequestId"],
                  "Native input did not reach another wait in the same game session.")
            self._wait_for_ui("ERATW_OFFLINE_REVIEW_INFLIGHT:PASS", timeout=4 - (time.monotonic() - started))
        finally:
            self.slow_release.touch()
        return next_wait

    def after_route(self, restore):
        """The model is in flight while the real host restarts and LOADs an old save."""
        received, release = threading.Event(), threading.Event()
        replies = queue.Queue()
        def before_reply():
            received.set()
            release.wait(12)
        with http_reply(ProviderTests.reply("chat", '{"text":"Late river detail.","cues":[]}'),
                        before=before_reply) as (url, requests):
            self.provider_config(url)
            sidecar = Sidecar(self.endpoint, options=[*self.binding, "--provider", str(self.provider),
                "--mode", "manual", "--network", "--max-calls", "1"])
            def ask():
                try:
                    replies.put(sidecar.ask(execution=self.last_selection, manual=True))
                except Exception as error:
                    replies.put(error)
            thread = threading.Thread(target=ask)
            thread.start()
            try:
                check(received.wait(10), "The real HTTP request never started.")
                restored = restore()
                from tools.player_supplement import still_current
                check(self.client_preview is not None and
                      not still_current(*self.client_preview, lambda: 1),
                      "A previously displayed supplement survived native restore.")
                check(self.once_ticket is not None and
                      self._player_once(self.once_ticket) == {"status": "unavailable"},
                      "The offline player bridge replayed an obsolete event after native restore.")
                self._wait_for_ui("ERATW_OFFLINE_REVIEW_CLEARED:PASS")
                release.set()
                result = replies.get(timeout=15)
                if isinstance(result, Exception):
                    raise result
                check(result["status"] == "stale" and result["overlay"] is None,
                      "A late model reply crossed actual native restart/LOAD.")
                repeated = sidecar.ask(execution=self.last_selection, manual=True)
                check(repeated["status"] == "fallback" and repeated["error"] == "stale" and len(requests) == 1,
                      "Old event identity was accepted or retried after restore.")
                self.requests += len(requests)
                check(result["budget"]["state"] == "settled" and
                      self.budget.status()["charged_or_reserved"]["calls"] == self.requests,
                      "Native LOAD or discarded text refunded a sent model request.")
            finally:
                release.set()
                thread.join(timeout=16)
                sidecar.close()
        return restored

    def report(self):
        check(len(self.cases) == 7 and self.requests == 4 and self.client_preview_count == 3,
              "Incomplete native AI/client acceptance.")
        return {"actualVm": True, "independentJsonl": True, "localHttpRequests": self.requests,
                "cloudRequests": 0, "lateRestoreRejected": True,
                "sharedBudget": self.budget.status(),
                "scope": "original event-only approvals; not persistent memory or cloud model quality",
                "cases": self.cases, "sample": self.sample,
                "clientOfflinePreviews": self.client_preview_count, "clientLateRestoreRejected": True,
                "offlineOnce": True, "offlineOnceStaleRejected": True, "offlineWorkbenchUi": True,
                "offlineWorkbenchInflightDiscarded": True}
