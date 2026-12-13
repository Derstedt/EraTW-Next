"""Grouped A03 checks; HTTP is real loopback, NativeStub is NOT a VM."""
from __future__ import annotations

from contextlib import closing
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import queue
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import test_ai_hybrid as fixture
from tools.ai.budget import Limits, SharedBudget
from tools.ai.context import Slot, canonical
from tools.ai.providers import ProviderFailure
from tools.ai.runtime import HybridRuntime, Policy
from tools.ci.hybrid_ai import Sidecar
from tools.content.catalog import Catalog, build

ROOT = Path(__file__).resolve().parents[1]
SCOPE = "0"*64


class SharedBudgetTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        game = self.folder/"game"
        (game/"ERB").mkdir(parents=True)
        (game/"CSV").mkdir()
        (game/"CSV/GameBase.csv").write_bytes("コード,1\n".encode())
        self.source = game/"ERB/MAIN.ERB"
        self.source.write_bytes(fixture.SOURCE.encode())
        self.database = self.folder/"content.sqlite"
        build(game, self.database, {})
        self.catalog = Catalog(self.database)
        self.addCleanup(self.catalog.close)
        self.slot = Slot("ERB/MAIN.ERB", "SCENE", hashlib.sha256(self.source.read_bytes()).hexdigest(),
                         actor="npc", actor_key="npc", bake=True, reuse_keys=("branch",))
        self.profile = self.folder/"profile.json"
        self.profile.write_text(canonical({"namespace": "budget-original", "slot": asdict(self.slot)}), encoding="utf-8")
        self.budget = SharedBudget(self.folder/"budget.sqlite", "original-account")
        self.budget.configure(Limits(3600, 1, 65536, 64), expected_revision=0)

    def options(self, provider):
        return ["--database", str(self.database), "--profile", str(self.profile),
                "--provider", str(provider), "--mode", "manual", "--network",
                "--max-output-budget", "512", "--budget-database", str(self.budget.path),
                "--budget-account", self.budget.account]

    def runtime(self, *, budget=None, generator=None, mode="manual"):
        return HybridRuntime(fixture.NativeStub(), self.catalog, Policy(mode, True),
                             generator or fixture.GeneratorStub(), budget=budget or self.budget)

    def test_creation_and_play_share_last_allowance_across_processes(self):
        arrived, release = threading.Event(), threading.Event()
        start = threading.Barrier(2)
        answers = queue.Queue()
        def wait_reply():
            arrived.set()
            if not release.wait(10):
                raise AssertionError("Test did not release the single HTTP response.")
        provider = self.folder/"provider.json"
        payload = fixture.ProviderTests.reply("chat", '{"text":"A quiet cup of tea.","cues":[]}')
        endpoint = self.folder/"endpoint.json"
        with fixture.tcp_native(fixture.NativeStub(), endpoint), fixture.http_reply(payload, before=wait_reply) as (url, requests):
            provider.write_text(canonical({"endpoint": url, "model": "original", "max_output_tokens": 64}), encoding="utf-8")
            peers = [Sidecar(endpoint, options=self.options(provider)) for _ in range(2)]
            def ask(i):
                try:
                    start.wait(5)
                    answers.put((i, peers[i].ask(operation=("bake", "narrate")[i], manual=True)))
                except Exception as exc:
                    answers.put(exc)
            threads = [threading.Thread(target=ask, args=(i,)) for i in range(2)]
            try:
                self.assertNotEqual(peers[0].proc.pid, peers[1].proc.pid)
                for thread in threads: thread.start()
                self.assertTrue(arrived.wait(8))
                loser = answers.get(timeout=8)
                if isinstance(loser, Exception): raise loser
                self.assertEqual(loser[1]["status"], "shared_budget")
                self.assertEqual(len(requests), 1)  # Before either HTTP result is available.
                self.assertEqual(self.budget.status()["charged_or_reserved"]["unresolved"], 1)
                release.set()
                winner = answers.get(timeout=8)
                if isinstance(winner, Exception): raise winner
                self.assertEqual(winner[1]["status"], ("draft", "generated")[winner[0]])
                self.assertEqual(winner[1]["budget"]["state"], "settled")
                self.assertEqual(len(requests), 1)
                ledgers = [peer.ask(operation="status") for peer in peers]
                self.assertEqual(sorted(x["ledger"]["attempts"] for x in ledgers), [0, 1])
                self.assertEqual([x["shared_budget"]["charged_or_reserved"]["calls"] for x in ledgers], [1, 1])
                receipt = winner[1]["budget"]
                self.assertEqual(self.budget.settle(receipt["id"], receipt["usage"]), receipt)
            finally:
                release.set()
                for thread in threads: thread.join(12)
                for peer in peers: peer.close()
            # A new process does not reset the account or retry the blocked generation.
            restarted = Sidecar(endpoint, options=self.options(provider))
            try:
                self.assertEqual(restarted.ask(manual=True)["status"], "shared_budget")
                self.assertEqual(restarted.ask(operation="status")["ledger"]["attempts"], 0)
            finally:
                restarted.close()
            self.assertEqual(len(requests), 1)
            print("A03_LAST_ALLOWANCE " + canonical({"native": "protocol double", "processes": 2,
                  "http_requests_before_reply": 1, "http_requests_total": len(requests),
                  "restart_attempts": 0, "cloud_requests": 0}))
        self.assertEqual(self.source.read_bytes(), fixture.SOURCE.encode())

    def test_crash_unknown_usage_window_and_configuration_do_not_refund(self):
        now = [100]
        budget = SharedBudget(self.folder/"crash.sqlite", "crash", clock=lambda: now[0])
        budget.configure(Limits(10, 1, 4096, 64), expected_revision=0)
        code = """import os,sys
from pathlib import Path
from tools.ai.budget import SharedBudget
b=SharedBudget(Path(sys.argv[1]),"crash",clock=lambda:100)
r=b.reserve(task="authoring",scope="0"*64,input_bytes=100,output_tokens=64)
b.dispatch(r["id"])
print(r["id"],flush=True)
os._exit(19)
"""
        child = subprocess.run([sys.executable, "-c", code, str(budget.path)],
                               cwd=ROOT, capture_output=True, text=True, timeout=10)
        self.assertEqual(child.returncode, 19)
        identifier = child.stdout.strip()
        self.assertEqual(budget.status()["records"][0]["state"], "sent")
        now[0] = 111
        self.assertEqual(budget.status()["charged_or_reserved"]["output_tokens"], 64)
        with self.assertRaisesRegex(ProviderFailure, "shared_budget_already_sent"): budget.cancel(identifier)
        with self.assertRaisesRegex(ProviderFailure, "shared_budget"):
            budget.reserve(task="narration", scope=SCOPE, input_bytes=1, output_tokens=1)
        self.assertEqual(budget.settle(identifier, None)["state"], "unknown")
        self.assertEqual(budget.settle(identifier, {"output": 7})["state"], "unknown")
        settled = budget.settle(identifier, {"input": 20, "output": 7, "cached": 2, "written": 0})
        self.assertEqual(settled["state"], "settled")
        self.assertEqual(budget.settle(identifier, settled["usage"]), settled)
        with self.assertRaisesRegex(ProviderFailure, "shared_budget_settlement_conflict"):
            budget.settle(identifier, {"output": 8})
        self.assertEqual(budget.status()["charged_or_reserved"]["calls"], 0)
        now[0] = 99  # A backwards wall clock cannot reopen an earlier window.
        self.assertEqual(budget.status()["window"]["start"], 110)
        active = budget.reserve(task="narration", scope=SCOPE, input_bytes=100, output_tokens=64)
        budget.configure(Limits(20, 0, 4096, 64), expected_revision=1)
        self.assertEqual(budget.status()["window"], {"start": 110, "end": 120})
        with self.assertRaisesRegex(ProviderFailure, "shared_budget"): budget.dispatch(active["id"])
        with self.assertRaisesRegex(ProviderFailure, "shared_budget_config_conflict"):
            budget.configure(Limits(), expected_revision=1)
        budget.cancel(active["id"])
        budget.configure(Limits(20, 1, 4096, 64), expected_revision=2)
        active = budget.reserve(task="decision", scope=SCOPE, input_bytes=100, output_tokens=64)
        budget.dispatch(active["id"])
        with self.assertRaisesRegex(ProviderFailure, "shared_budget_receipt"): budget.dispatch(active["id"])
        excess = budget.settle(active["id"], {"input": 20, "output": 70})
        self.assertTrue(excess["output_limit_exceeded"])
        self.assertEqual(budget.status()["charged_or_reserved"]["output_tokens"], 70)
        with self.assertRaises(ProviderFailure): budget.reserve(task="narration", scope=SCOPE, input_bytes=0, output_tokens=0)
        now[0] = 121
        self.assertEqual(budget.status()["window"], {"start": 120, "end": 140})
        # A wrong target DB is rejected, not upgraded or cleared.
        with self.assertRaisesRegex(ProviderFailure, "shared_budget_format"):
            SharedBudget(self.database, "wrong").configure(Limits(), expected_revision=0)

    def test_cancel_failures_and_offline_keep_native_and_budget_boundaries(self):
        cancelled = threading.Event()
        reserve = self.budget.reserve
        def cancel_after_reserve(**kwargs):
            receipt = reserve(**kwargs)
            cancelled.set()
            return receipt
        generator = fixture.GeneratorStub()
        runtime = self.runtime(generator=generator)
        with patch.object(self.budget, "reserve", side_effect=cancel_after_reserve):
            result = runtime.step(self.slot, namespace="scope", manual=True, cancel=cancelled)
        self.assertEqual(result["status"], "cancelled")
        self.assertEqual(result["budget"]["state"], "cancelled")
        self.assertEqual(runtime.ledger.attempts, 0)
        self.assertFalse(generator.calls)
        self.assertEqual(self.budget.status()["charged_or_reserved"]["calls"], 0)
        generator = fixture.GeneratorStub(ProviderFailure("transport"))
        runtime = self.runtime(generator=generator)
        result = runtime.step(self.slot, namespace="scope", manual=True)
        self.assertEqual(result["status"], "transport")
        self.assertEqual(result["budget"]["state"], "unknown")
        self.assertEqual(self.budget.status()["charged_or_reserved"]["output_tokens"], 64)
        self.assertEqual(runtime.step(self.slot, namespace="scope", manual=True)["status"], "already_attempted")
        self.assertEqual(len(generator.calls), 1)
        self.assertEqual(self.runtime().step(self.slot, namespace="scope", manual=True)["status"], "shared_budget")
        absent = SharedBudget(self.folder/"never-created.sqlite", "missing")
        self.assertEqual(self.runtime(budget=absent).step(self.slot, namespace="scope", manual=True)["status"],
                         "shared_budget_unavailable")
        self.assertFalse(absent.path.exists())
        with closing(sqlite3.connect(self.budget.path, isolation_level=None)) as locked:
            locked.execute("BEGIN IMMEDIATE")
            self.assertEqual(self.runtime().step(self.slot, namespace="scope", manual=True)["status"],
                             "shared_budget_unavailable")
            locked.rollback()
        # Classic/offline ignore missing optional budget and provider files entirely.
        endpoint = self.folder/"endpoint.json"
        with fixture.tcp_native(fixture.NativeStub(), endpoint):
            for mode in ("classic", "offline"):
                peer = Sidecar(endpoint, options=[*self.options(self.folder/"absent-provider"),
                    "--mode", mode, "--budget-database", str(absent.path)])
                try:
                    self.assertEqual(peer.ask(manual=True)["status"], "classic" if mode == "classic" else "offline_miss")
                    self.assertIsNone(peer.ask(operation="status")["shared_budget"])
                finally:
                    peer.close()
        self.assertFalse(absent.path.exists())
        # The request may have completed while SQLite became unavailable.
        # Do not adopt output or release its durable sent receipt; a status
        # failure is not a reason to repeat the network request.
        failed_settlement = SharedBudget(self.budget.path, "settlement-failure")
        failed_settlement.configure(Limits(3600, 1, 65536, 64), expected_revision=0)
        generator = fixture.GeneratorStub()
        runtime = self.runtime(budget=failed_settlement, generator=generator)
        with patch.object(failed_settlement, "settle",
                          side_effect=ProviderFailure("shared_budget_unavailable")):
            result = runtime.step(self.slot, namespace="scope", manual=True)
        self.assertEqual(result["status"], "shared_budget_unavailable")
        self.assertIsNone(result["overlay"])
        self.assertEqual(failed_settlement.status()["records"][0]["state"], "sent")
        self.assertEqual(len(generator.calls), 1)
        self.assertEqual(runtime.step(self.slot, namespace="scope", manual=True)["status"], "already_attempted")
        self.assertEqual(self.runtime(budget=failed_settlement).step(
            self.slot, namespace="scope", manual=True)["status"], "shared_budget")
        self.assertEqual(self.source.read_bytes(), fixture.SOURCE.encode())

    def test_local_admin_compare_swap_and_independent_caps(self):
        for field in ("max_calls", "max_input_bytes", "max_output_tokens"):
            account = "cap-"+field
            values = asdict(Limits(3600, 2, 100, 10))
            values[field] = 0
            budget = SharedBudget(self.budget.path, account)
            budget.configure(Limits(**values), expected_revision=0)
            with self.assertRaisesRegex(ProviderFailure, "shared_budget"):
                budget.reserve(task="authoring", scope=SCOPE, input_bytes=1, output_tokens=1)
            self.assertEqual(budget.status()["total_records"], 0)
        # Two independent operator processes cannot both replace the same revision.
        args = [sys.executable, "-m", "tools.ai", "budget-configure",
                "--database", str(self.budget.path), "--account", self.budget.account,
                "--expected-revision", "1", "--window-seconds", "7200", "--max-calls", "2",
                "--max-input-bytes", "65536", "--max-output-budget", "128"]
        children = [subprocess.Popen(args, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(2)]
        outputs = [child.communicate(timeout=10) for child in children]
        self.assertEqual(sorted(child.returncode for child in children), [0, 1])
        self.assertEqual(self.budget.status()["revision"], 2)
        errors = [json.loads(out) for out, err in outputs if b'"error"' in out]
        self.assertEqual(errors[0]["error"], "shared_budget_config_conflict")
        receipt = self.budget.reserve(task="authoring", scope=SCOPE, input_bytes=1, output_tokens=10)
        self.budget.cancel(receipt["id"])
        self.assertEqual(self.budget.cancel(receipt["id"])["state"], "cancelled")
        with self.assertRaises(ProviderFailure): self.budget.settle(receipt["id"], {"input": 0, "output": 0})
        with self.assertRaises(ValueError): self.budget.settle(receipt["id"], [])
        self.assertEqual(self.budget.status(limit=1)["total_records"], 1)


if __name__ == "__main__":
    unittest.main()
