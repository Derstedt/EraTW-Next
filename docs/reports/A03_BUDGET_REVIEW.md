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

## Checkpoint verification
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

Existing hybrid_ai and kojo_trace acceptance lanes are being extended to test
the same budget against the real original VM, including restart/LOAD. Their
execution and exact remote CI are NOT yet accepted at this checkpoint.
No private scripts, assets, fonts, saves or credentials are included.
