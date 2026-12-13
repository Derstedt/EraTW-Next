"""Same-machine Q03/A03 measurements against the exact trusted #120 module.

Original accounting fixtures only. No model, HTTP, VM, UI or private game data.
Timing is descriptive; semantic mismatches fail, noisy millisecond ratios do not.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import platform
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.ai import budget as current

BASELINE = "8bef013457048cc4d0d201f0dab5c7c686ba1d36"
BASELINE_HASH = "df2dc00b6e3b9fe2d4e66e970528034645b80202614c9ef60b31ecee5d936a16"
SCOPE = "0"*64
USAGE = {"input": 800, "output": 12, "cached": 0, "written": 0}


def load_baseline(path):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != BASELINE_HASH:
        raise ValueError("Use unmodified tools/ai/budget.py from #120 at " + BASELINE)
    spec = importlib.util.spec_from_file_location("tools.ai._performance_baseline", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def summary(samples):
    ordered = sorted(samples)
    return {"samples": samples, "median": statistics.median(samples),
            "p95": ordered[math.ceil(.95*len(ordered))-1], "max": max(samples)}


def paired(before, after, samples, *, repeat=1):
    """Alternate order within each pair; warmups do the same actual operations."""
    values = [[], []]
    for i in range(samples+5):
        for index in ((0, 1) if i % 2 == 0 else (1, 0)):
            call = (before, after)[index]
            start = time.perf_counter_ns()
            for _ in range(repeat):
                call()
            elapsed = (time.perf_counter_ns()-start)/1e6/repeat
            if i >= 5:
                values[index].append(elapsed)
    return {"unit": "ms/operation", "warmups": 5, "iterations_per_sample": repeat,
            "before": summary(values[0]), "after": summary(values[1])}


def seed(budget, expired, active, unresolved):
    with closing(sqlite3.connect(budget.path)) as con:
        for prefix, count, window, state in (
                ("old", expired, 0, "settled"), ("live", active, 200, "settled"),
                ("pending", unresolved, 0, "unknown")):
            con.executemany("INSERT INTO reservations VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                ((f"{prefix}-{i}", budget.account, "narration", SCOPE, window, 0,
                  state, 2000, 64, 64 if state == "unknown" else 12,
                  None if state == "unknown" else json.dumps(USAGE))
                 for i in range(count)))
        con.commit()


def lifecycle(budget):
    receipt = budget.reserve(task="narration", scope=SCOPE, input_bytes=3000, output_tokens=64)
    budget.dispatch(receipt["id"])
    budget.settle(receipt["id"], USAGE)


def query_evidence(budget, con):
    trace = []
    con.set_trace_callback(trace.append)
    result = budget._totals(con, 200)
    con.set_trace_callback(None)
    plan = [tuple(row) for row in con.execute("EXPLAIN QUERY PLAN " + trace[-1])]
    steps = [0]
    def progress():
        steps[0] += 1
        return 0
    con.set_progress_handler(progress, 1)
    try:
        assert budget._totals(con, 200) == result
    finally:
        con.set_progress_handler(None, 0)
    return {"plan": plan, "sqlite_vm_steps": steps[0], "totals": result}


def compatibility(folder, old):
    """Use the actual old class before and after adding the derived index."""
    path = folder/"upgrade.sqlite"
    previous = old.SharedBudget(path, "mixed", clock=lambda: 200)
    previous.configure(old.Limits(100, 10, 100000, 1000), expected_revision=0)
    seed(previous, 10000, 0, 1)
    with closing(sqlite3.connect(path)) as con:
        snapshot = con.execute("SELECT * FROM reservations ORDER BY rowid").fetchall()
    upgraded = current.SharedBudget(path, "mixed", clock=lambda: 200)
    # Correct before upgrade too; request-time operations do not create an index.
    assert upgraded.status() == previous.status()
    start = time.perf_counter_ns()
    upgraded.configure(current.Limits(100, 10, 100000, 1000), expected_revision=1)
    upgrade_ms = (time.perf_counter_ns()-start)/1e6
    with closing(sqlite3.connect(path)) as con:
        assert con.execute("SELECT * FROM reservations ORDER BY rowid").fetchall() == snapshot
        assert con.execute("PRAGMA user_version").fetchone()[0] == 1
    for sender, receiver in ((previous, upgraded), (upgraded, previous)):
        receipt = sender.reserve(task="authoring", scope=SCOPE, input_bytes=30, output_tokens=64)
        receiver.dispatch(receipt["id"])
        sender.settle(receipt["id"], USAGE)
    assert upgraded.status() == previous.status()
    return {"exact_old_module_read_write_after_upgrade": True,
            "old_rows_unchanged": len(snapshot), "schema_version": 1,
            "upgrade_including_full_sync_ms": upgrade_ms}



def mixed_processes(folder, baseline_path):
    """Actual old/new budget workers, not an HTTP or native-game simulation."""
    path = folder/"mixed-processes.sqlite"
    budget = current.SharedBudget(path, "mixed-processes", clock=lambda: 200)
    budget.configure(current.Limits(100, 1, 100000, 64), expected_revision=0)
    seed(budget, 10000, 0, 0)
    code = """import json,sys
from pathlib import Path
from tools.ai import budget as current
from tools.ai.providers import ProviderFailure
from tools.ci.measure_budget import load_baseline
module=load_baseline(Path(sys.argv[1])) if sys.argv[3]=='before' else current
b=module.SharedBudget(Path(sys.argv[2]),'mixed-processes',clock=lambda:200)
print('ready',flush=True)
if sys.stdin.readline().strip()!='go': raise RuntimeError('missing start signal')
try:
 r=b.reserve(task='narration',scope='0'*64,input_bytes=3000,output_tokens=64)
 b.dispatch(r['id'])
 print(json.dumps({'status':'sent'}),flush=True)
except ProviderFailure as e:
 print(json.dumps({'status':str(e)}),flush=True)
"""
    children = [subprocess.Popen([sys.executable, "-c", code, str(baseline_path), str(path), version],
                    cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                for version in ("before", "after")]
    try:
        # Signal both workers before awaiting either result.
        for child in children:
            child.stdin.write("go\n")
            child.stdin.close()
            child.stdin = None
        outcomes = []
        for child in children:
            stdout, stderr = child.communicate(timeout=15)
            assert child.returncode == 0 and not stderr.strip(), stderr
            ready, result = stdout.splitlines()
            assert ready == "ready"
            outcomes.append(json.loads(result)["status"])
        assert sorted(outcomes) == ["sent", "shared_budget"], outcomes
        state = budget.status()["charged_or_reserved"]
        assert state["calls"] == state["unresolved"] == 1
        return {"exact_old_new_processes": 2, "outcomes": outcomes,
                "retained_allowance": state, "http_or_cloud_requests": 0}
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
            child.communicate()


def run(baseline_path, samples):
    old = load_baseline(baseline_path)
    report = {"scope": "local accounting only; SQL vs FULL-sync storage vs status; no HTTP/VM/GPU",
              "baseline_commit": BASELINE, "baseline_source_sha256": BASELINE_HASH,
              "candidate_source_sha256": hashlib.sha256(Path(current.__file__).read_bytes()).hexdigest(),
              "python": platform.python_version(), "sqlite": sqlite3.sqlite_version,
              "platform": platform.platform(), "processor": platform.processor(),
              "cpu_count": os.cpu_count(),
              "journal_mode": "delete", "synchronous": "FULL", "cases": []}
    # No RAM-only SQLite, reduced fsync, removed history, or cached balance.
    with tempfile.TemporaryDirectory(prefix="eratw-budget-perf-") as name:
        folder = Path(name)
        report["compatibility"] = compatibility(folder, old)
        report["mixed_processes"] = mixed_processes(folder, baseline_path)
        cases = [("empty", 0, 0, 0), ("expired-10k", 10000, 8, 3),
                 ("expired-100k", 100000, 8, 3), ("current-10k", 0, 10000, 3),
                 ("unresolved-10k", 100000, 8, 10000)]
        for label, expired, active, unresolved in cases:
            budgets = []
            for version, module in (("before", old), ("after", current)):
                budget = module.SharedBudget(folder/f"{label}-{version}.sqlite", "perf", clock=lambda: 200)
                budget.configure(module.Limits(100, 1000000, 10**10, 10**9), expected_revision=0)
                seed(budget, expired, active, unresolved)
                budgets.append(budget)
            before, after = budgets
            case = {"name": label, "expired_settled": expired, "current_settled": active,
                    "old_unknown": unresolved}
            with closing(sqlite3.connect(before.path)) as left, closing(sqlite3.connect(after.path)) as right:
                left.row_factory = right.row_factory = sqlite3.Row
                case["queries"] = [query_evidence(before, left), query_evidence(after, right)]
                assert case["queries"][0]["totals"] == case["queries"][1]["totals"]
                # Timed separately from progress-handler instrumentation.
                case["sql_only"] = paired(lambda: before._totals(left, 200),
                                          lambda: after._totals(right, 200), samples, repeat=5)
            case["full_lifecycle"] = paired(lambda: lifecycle(before), lambda: lifecycle(after), samples)
            case["status_first_page"] = paired(before.status, after.status, samples)
            left, right = before.status(), after.status()
            assert left["charged_or_reserved"] == right["charged_or_reserved"]
            assert left["total_records"] == right["total_records"] == expired+active+unresolved+samples+5
            case["final_totals"] = left["charged_or_reserved"]
            case["rows_preserved"] = left["total_records"]
            case["database_bytes"] = [b.path.stat().st_size for b in budgets]
            for b in budgets:
                with closing(sqlite3.connect(b.path)) as con:
                    assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            report["cases"].append(case)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True, help="Trusted #120 tools/ai/budget.py")
    parser.add_argument("--samples", type=int, default=30)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 5 <= args.samples <= 1000:
        parser.error("--samples must be between 5 and 1000")
    result = run(args.baseline.resolve(), args.samples)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({"output": str(args.output), "cases": len(result["cases"]),
                      "semantic_checks": "passed", "cloud_requests": 0}))
