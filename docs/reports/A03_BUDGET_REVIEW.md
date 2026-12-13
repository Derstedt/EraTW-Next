# A03 shared account reservation review

Task #99; baseline #90 a7eb24f0dd4d197a60965382d49b483d5d5e98cd,
then red reproduction 81f358a6ba069e15ecd35dd2925256acde20b8af.
This is implementer review, not independent human approval or release acceptance.

## Design
Use the existing request path, provider counters and optional JSONL process.
One explicitly configured local SQLite account serializes short reservation,
dispatch and reconciliation transactions; no database lock spans HTTP.
The same file/account applies to authoring, narration and authorized decisions.
It is accounting, never game state, memory, a model tool or a new service.
The native VM, original sources, saves, UI and public Schema are unchanged.

A file lock plus atomically replacing a growing JSON document would require
custom recovery and whole-history rewrites. SQLite is already used by the
content tools and is in the Python standard library. Missing, wrong, busy or
unreadable configured ledgers fail before networking, never downgrade to
per-process accounting. Administrative operations are outside model JSONL.

Limits are centrally read, revision-CAS updates retain consumption. Unsent
reservations can be cancelled; a sent/unknown receipt cannot be refunded merely
because a process died, a game loaded or a wall-clock window ended. Known
provider usage reconciles idempotently, unknown delivery retains allowance.
Input bytes and requested output tokens are separate units, not currency.
Provider-reported overrun is recorded without clipping. Billing is unverified.
Explicit legacy calls without shared configuration remain per-process only;
they must not be presented as a coordinated paid-account integration.

## Validation and active review
Four grouped budget methods plus the existing 57 AI methods pass locally.
The original independent author/play JSONL and loopback HTTP counterexample
now produces one request before the first response, with the second worker
rejected and a restarted worker still blocked. This lane uses a native protocol
double, NOT a real VM or cloud model. Actual process termination after durable
dispatch, missing/partial usage, repeat/conflicting settlement, window rollover,
clock reversal, configuration competition, cancellation and offline paths
are included without adding dozens of similar tests.

Full local Python: 246 methods, 241 passed and 5 explicitly skipped (existing
platform, large-file and optional image cases). A test connection warning was
fixed by closing its SQLite connection, not suppressing warnings.

Checkpoint 9d080047e708f05d55795a6e37751d436bd9c6aa passed all four
triggered workflows: Bootstrap 49092308883, Foundation 49092308880,
Native 49092308904 and source evidence 49092308907. Windows native job
151011383141 actually completed the old native/author/MCP/AI/H04/H07
steps and the shared-budget steps, without a retry or relaxed timeouts.

Artifact 16666339468 (a01-original-49092308904), ZIP SHA256
b6f19ac7c539e1cb53e5dacd684af3cb7b5de3f98b503fc7c9b057a7017eca49,
was downloaded and parsed: seven original VM branches, four protected
branches with zero requests, three generated and reviewed offline reuses,
one reply discarded after real native restart/LOAD. Four local HTTP requests
remain four settled receipts after LOAD; 14,200 actual request bytes and
40 fixture-reported output tokens. Those token/cache counters are synthetic
HTTP response data, NOT a cloud bill. On/off VM parity, unchanged sources,
81 source joins and invalid-annotation native fallback remain true.

The existing hybrid_ai path also passed its two-independent-JSONL
author/play last-allowance assertions at an actual native AI_SETTLED wait.
This final revision additionally returns that existing report to the CI
artifact beside the full A01 report, instead of keeping it only in job logs.
No extra player executable or VM simulation was introduced.

Post-checkpoint review added a counterexample to an existing grouped method:
the provider replied but durable settlement became unavailable. No overlay
is adopted, the receipt remains sent, the same process does not auto-retry,
and a new process cannot spend that held allowance again. The final local
246-method suite still passes with the same five explicit skips.

The final commit's exact CI and downloaded evidence must be checked separately
in PR #120; the checkpoint green result is not its substitute. #97's existing
intermittent Windows editor import/quit failure is not closed by this pass.
No new local real-VM or private historical-A acceptance is claimed: the local
preserved native source kit lacks the upstream Git history required by compose.
The exact Git checkout/build/VM evidence above comes from Windows CI.
No private scripts, assets, fonts, saves or credentials are included.

## Local performance checkpoint
Reserve + durable dispatch + settle (three FULL-sync transactions), five warmups then
30 samples: no old rows median 27.215 ms / P95 79.775 ms / max 83.809 ms;
10,000 prior-window settled rows median 57.030 ms / P95 128.471 ms / max 140.264 ms.
Raw data: `a03-budget-performance.json`. This container filesystem is not a
Windows production disk benchmark or a game frame budget. The work stays off
the VM/UI thread; no lock spans HTTP. The large-history lane was slower in this run; the query still scans account
history, but this measurement does not isolate SQL from filesystem variance.
There is no ledger compaction yet. Do not market this as zero overhead or
complete release performance acceptance.

Reproduce the same storage-only measurement from the repository root:

```python
import json,sqlite3,tempfile,time,statistics
from pathlib import Path
from contextlib import closing
from tools.ai.budget import SharedBudget,Limits
from tools.ai.context import canonical
results=[]
for history in [0,10000]:
 with tempfile.TemporaryDirectory() as name:
  b=SharedBudget(Path(name)/"budget.sqlite","perf",clock=lambda:200)
  b.configure(Limits(100,1000,10000000,1000000),expected_revision=0)
  if history:
   with closing(sqlite3.connect(b.path)) as c:
    c.executemany("INSERT INTO reservations VALUES (?,?,?,?,?,?,?,?,?,?,?)",
     [(f"old-{i}","perf","narration","0"*64,0,0,"settled",2000,64,12,
       canonical({"input":500,"output":12,"cached":0,"written":0})) for i in range(history)])
    c.commit()
  samples=[]
  for i in range(35):
   t=time.perf_counter()
   r=b.reserve(task="narration",scope="0"*64,input_bytes=3000,output_tokens=64)
   b.dispatch(r["id"])
   b.settle(r["id"],{"input":800,"output":12,"cached":0,"written":0})
   elapsed=(time.perf_counter()-t)*1000
   if i>=5:samples.append(elapsed)
  results.append({"settled_prior_window_rows":history,"unit":"ms","samples":samples,
    "median":statistics.median(samples),"p95":sorted(samples)[28],"max":max(samples),
    "charged":b.status()["charged_or_reserved"]})
print(json.dumps({"scope":"local SQLite reserve+dispatch+settle, includes FULL fsync; no HTTP, VM or UI",
 "sqlite":sqlite3.sqlite_version,"results":results},indent=2))
```
