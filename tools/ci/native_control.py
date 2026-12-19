#!/usr/bin/env python3
"""Run actual MCP -> local transport -> native ERB, using only the original fixture.

This is an integration test, not an LLM benchmark or a private-game compatibility
claim. The test stops the native worker and requests normal Godot shutdown; both the
process exit and complete shutdown record must succeed.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import queue
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.content.catalog import build
from tools.native_client import NativeClient


class McpProcess:
    def __init__(self, database: Path, endpoint: Path):
        self.process = subprocess.Popen(
            [sys.executable, "-m", "tools.content", "mcp", "--database", str(database),
             "--native-endpoint", str(endpoint), "--allow-native-input"],
            cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8")
        self.messages = queue.Queue()
        self.serial = 0
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()
        self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                               "clientInfo": {"name": "native-integration", "version": "1"}})
        self.process.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        self.process.stdin.flush()

    def _read(self):
        for line in self.process.stdout:
            self.messages.put(line)
        self.messages.put(None)

    def rpc(self, method: str, params: dict):
        self.serial += 1
        self.process.stdin.write(json.dumps(
            {"jsonrpc": "2.0", "id": self.serial, "method": method, "params": params},
            ensure_ascii=False) + "\n")
        self.process.stdin.flush()
        line = self.messages.get(timeout=15)
        if line is None:
            raise RuntimeError("MCP process ended: " + self.process.stderr.read())
        reply = json.loads(line)
        if reply.get("id") != self.serial or "error" in reply:
            raise AssertionError(reply)
        return reply["result"]

    def tool(self, name: str, **arguments):
        reply = self.rpc("tools/call", {"name": name, "arguments": arguments})
        if reply.get("isError"):
            raise AssertionError(reply)
        return reply["structuredContent"]

    def close(self):
        self.process.stdin.close()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            self.process.wait(timeout=5)
        self.reader.join(timeout=5)
        self.process.stdout.close()
        self.process.stderr.close()


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def run(project: Path) -> None:
    project = project.resolve()
    with tempfile.TemporaryDirectory(prefix="next-native-control-") as temp:
        temp = Path(temp)
        game, endpoint, log = temp / "game", temp / "endpoint.json", temp / "native.log"
        shutil.copytree(project / "Next/fixture", game)
        build(game, temp / "content.sqlite", {})
        with log.open("w", encoding="utf-8") as output:
            host = subprocess.Popen(
                [os.environ["GODOT_BIN"], "--headless", "--path", str(project),
                 "res://Next/NextWorkbench.tscn", "--", "--game-root=" + str(game),
                 "--next-control=" + str(endpoint)],
                cwd=project, stdout=output, stderr=subprocess.STDOUT)
        mcp = None
        native = None
        try:
            started = time.monotonic()
            while not endpoint.exists():
                if host.poll() is not None or time.monotonic() - started > 30:
                    raise RuntimeError("Native control did not start.")
                time.sleep(.02)
            native = NativeClient(endpoint)

            def wait(predicate):
                started = time.monotonic()
                while time.monotonic() - started < 30:
                    if host.poll() is not None:
                        raise RuntimeError("Native host exited.")
                    frame = native.observe()["frame"]
                    if frame and frame.get("Error"):
                        raise AssertionError(frame["Error"])
                    if frame and predicate(frame):
                        return frame
                    time.sleep(.01)
                raise TimeoutError("Native observation did not reach the expected safe point.")

            def contains(frame, text):
                return any(text in line for line in frame["Lines"])

            initial = wait(lambda f: f["InputType"] == "IntValue" and contains(f, "NEXT_READY"))
            mcp = McpProcess(temp / "content.sqlite", endpoint)
            descriptors = mcp.rpc("tools/list", {})["tools"]
            for name in ("native_input", "native_choose"):
                check(not next(t for t in descriptors if t["name"] == name)["annotations"]["readOnlyHint"],
                      "Mutation advertised as read-only.")
            observed = mcp.tool("native_observe")["frame"]
            check(observed["SessionId"] == initial["SessionId"], "MCP observes another runtime.")
            chosen = mcp.tool("native_choose", context=observed["DecisionId"], value="10")
            check(chosen["queued"] and chosen["execution"] == "pending", "Choice was not queued.")
            frame = wait(lambda f: contains(f, "NEXT_STATE:10:"))
            check(frame["Receipt"]["Outcome"] == "handled", "No consumed-input receipt.")
            check(not mcp.tool("native_choose", context=observed["DecisionId"], value="10")["queued"],
                  "Old semantic choice repeated an effect.")
            check(not mcp.tool("native_input", session=observed["SessionId"], request=observed["RequestId"],
                               revision=observed["Revision"], value="10")["queued"], "Stale raw input accepted.")
            check(not mcp.tool("native_choose", context=frame["DecisionId"], value="999")["queued"],
                  "Invented button accepted.")
            check(mcp.tool("native_choose", context=frame["DecisionId"], value="80")["queued"],
                  "Refresh test was not queued.")
            timed = wait(lambda f: f["FunctionName"] == "NEXT_REFRESH_MENU")
            time.sleep(.45)
            refreshed = wait(lambda f: f["FunctionName"] == "NEXT_REFRESH_MENU" and f["RequestId"] != timed["RequestId"])
            check(refreshed["DecisionId"] == timed["DecisionId"], "Redisplay changed the choice guard.")
            check(not mcp.tool("native_input", session=timed["SessionId"], request=timed["RequestId"],
                               revision=timed["Revision"], value="81")["queued"], "Expired timer request accepted.")
            check(mcp.tool("native_choose", context=timed["DecisionId"], value="81")["queued"],
                  "Delayed guarded choice was not queued.")
            frame = wait(lambda f: f["FunctionName"] == "NEXT_MENU" and contains(f, "NEXT_REFRESH_DONE"))
            check(not mcp.tool("native_choose", context=timed["DecisionId"], value="81")["queued"],
                  "Consumed delayed choice was accepted twice.")
            history = mcp.tool("native_history", first=0, limit=256)
            check(history["total"] >= len(history["records"]) > 0, "Native journal unavailable.")
            samples = []
            for _ in range(30):
                start = time.perf_counter()
                mcp.tool("native_observe")
                samples.append((time.perf_counter() - start) * 1000)
            old = frame
            check(native.request("stop")["completed"], "Native stop failed.")
            check(native.observe()["frame"]["Ended"], "Stopped runtime remains active.")
            check(native.request("restart")["completed"], "Native restart failed.")
            frame = wait(lambda f: f["SessionId"] != old["SessionId"] and contains(f, "NEXT_STATE:0:"))
            check(not mcp.tool("native_choose", context=old["DecisionId"], value="10")["queued"],
                  "Previous-session intent accepted.")
            check(native.request("stop")["completed"], "Final native stop failed.")
            check(native.observe()["frame"]["Ended"], "Final native stop did not publish its terminal state.")
            report = {
                "mcpProtocol": "2025-06-18", "actualVm": True, "displayRefreshMs": 80,
                "delayedChoiceSeconds": .45, "staleRawRejected": True, "duplicateChoiceRejected": True,
                "nativeRestarts": 1, "worldReset": True,
                "observeSamplesMs": samples, "observeMedianMs": statistics.median(samples),
                "scope": "original ERB through independent MCP process; no cloud model or private game",
                "hostCleanup": "normal Godot close after native worker stop; full shutdown verified"
            }
        finally:
            if mcp is not None:
                mcp.close()
            try:
                if host.poll() is None and native is not None:
                    try:
                        native.request("close")
                    except (ConnectionError, OSError):
                        # A queued close may end the process before its reply is
                        # delivered. Do not retry: verify actual clean termination.
                        pass
                    check(host.wait(timeout=20) == 0, "Godot did not close cleanly.")
            finally:
                if host.poll() is None:
                    # Failure cleanup of this test's original fixture only.
                    host.terminate()
                    host.wait(timeout=10)
            text = log.read_text(encoding="utf-8", errors="replace")
            print(text)
            errors = [line for line in text.splitlines()
                      if line.lstrip().lower().startswith(("error:", "script error:", "unhandled exception"))]
            if errors:
                raise AssertionError("Native control run emitted errors: " + "\n".join(errors))
            shutdowns = [json.loads(line.split(":PASS ",1)[1]) for line in text.splitlines()
                         if line.startswith("ERATW_NATIVE_SHUTDOWN:PASS ")]
            check(len(shutdowns) == 1 and all(shutdowns[0].get(k) is True
                  for k in ("nativeStopped","processingStopped","readerReleased")), "Shutdown evidence missing.")
        print("ERATW_NATIVE_CONTROL:PASS " + json.dumps(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    run(parser.parse_args().project)
