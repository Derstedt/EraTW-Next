# A01/W1-A1: executed kojo evidence in the existing AI runtime

Task #80; PR #90. Producer baseline is H07 #78 `54e492c9c46eeafa6accc73b801bb3e58082fe7f`.
Use this branch's incremental changes, not a second copy of H04/H07. This is an experimental
internal integration, not #2's public schema or completion of A01–A03.

## What changes

The original #45 path binds a slot to the current native waiting function. A conversation can
return before `EVENTCOMEND` finishes charging its cost and returns to the train menu. That old
path correctly refuses to pretend the menu is the conversation. The new optional `execution`
argument reads the *already executed* event from the same native history and binds its content
separately to the current adoption decision. No frame is rewritten and no ERB is reevaluated.

The native VM still owns every input, time advance, random draw, rule and save. This entry is
narration only: `decide` and `bake` with an executed selection return `execution_is_narration_only`.
Existing current-wait decisions, NPC permissions, reusable authoring and author tools remain.

## Existing entry points

Use `tools.ai serve`, `HybridRuntime.step`, the existing content `Catalog`, and the same explicit
local native endpoint. There is no additional server, supplier, CLI or event engine.

Install the existing JSON profile with `namespace`, `slot`, and optional `character_notes`.
The slot must bind an exact local path/revision/function/occurrence that actually entered
within the selected COM300 dispatch. `actor` is `narration`; references remain exact approved
byte ranges. Source hashes are not licenses or human author verification. The profile is a
trusted local configuration, never model output.

For an explicitly selected event, the JSONL request is:

```json
{
  "operation": "narrate",
  "manual": true,
  "execution": {
    "session": "<current native SessionId>",
    "epoch": 2,
    "root": 5,
    "command_request": 13,
    "first": 120
  }
}
```

The numeric values are illustrative and must not be replayed. `first` is the zero-based history
cursor *at or before* the selected root entry; it is not the event identity. `root` comes from
the actual `KOJO_MESSAGE_SEND` enter record (`CallId == RootId`, `Event=COMMAND`,
`EventNumber=300`). `command_request` is that trace's original `CommandRequestId`, not the
current train menu request. `epoch` comes from the producer, not a save slot number.

The service itself pages authenticated native history. Do not send arbitrary replacement
records or build a fake native frame. It verifies sequence/session/epoch, the complete natural
call/return nesting, the actual selected function, exact K01 source versions and output spans,
and H04's final `FollowingTrainWait`. The current `DecisionId` must still match the settlement
decision, and pending native input prevents a new model call. Mere function return, `handled`,
a question or another `WAIT` is insufficient. Pure redisplay does not acquire a new action.

## Coverage and original precedence

Coverage and the observed route are different. `author-specific` and `native-generic` are
actual routing evidence, not permission to modify text or proof of the human author.

| Evidence in the selected executed scope | Result | Model requests |
| --- | --- | --- |
| Explicit original protection | `original_preferred` | 0 |
| Intentional silence | `author_silence` | 0 |
| Explicit refusal, including an enclosing command event | `author_refusal` | 0 |
| Missing, incomplete, unknown or unclassified evidence | `coverage_unknown` or explained `fallback` | 0 |
| Source-bound reviewed `supplementable` | Local approval first, then an authorized request | Only if needed |

Silence/refusal veto a selected helper. Original protection stays within the selected scope;
a separately reviewed suffix may coexist with untouched original text. Static `coverage=empty`
never overrules native evidence. Manual does not bypass protection. No text-length or
print-count heuristic classifies a gap. A missing span, source mismatch, unrecognized required
disposition or invalid surrogate boundary cannot turn an incomplete observation into permission.

Classic opens no optional profile/provider and issues zero model requests. Offline uses only
matching reviewed artifacts. Manual requires explicit `manual=true`. Gaps can call only for a
reviewed supplementable scope. API availability itself enables nothing.

## Response and client adoption

The ordinary response is preserved. For a captured event it also includes:

| Field | Meaning |
| --- | --- |
| `execution.selection` | Session/epoch/root/original command and normalized root cursor |
| `execution.identity` | Exact event, source, author, observed control path and output fingerprint |
| `execution.coverage`, `routes` | Permission disposition and observed routing, kept separate |
| `execution.settlement_sequence` | Actual journal settlement record; not a transport receipt |
| `native_output` | Selected visible original fragments in native order, with known/unknown voice |
| `placement` | `supplement-after-native-event`; never replace the action menu |
| `guard` | Current live adoption identity; not a reusable input credential |
| `overlay` | Optional literal text and registered cue IDs, always `effects=none` |
| `original` | Legacy current-screen lines; it is NOT the previous kojo text |

Do not replace a displayed original paragraph or relabel a refusal. `native_output` preserves
unknown voices; TARGET is not a speaker. Menu choices and input echoes are excluded using
native source metadata, not text guessing. The response is a proposal, not proof the player
has seen or accepted it. The client/controller must re-observe before adopting, compare the
current live guard and its own panel/task generation, and discard late output after movement,
new input, read/load, source drift, revocation or shutdown. It must not submit an action from
this response. No UI rendering is added by this backend PR.

## Context, reuse and cost

Only selected visible fragments, event name/number and the observed place enter the dynamic
prompt. QA `World` watches, the multi-megabyte call trace, unexecuted conditions, unrelated nested
events and current action-menu labels stay out. Explicit authorized character notes/reference
bytes and author bindings are stable prefix material. They are data, not tool instructions.

Use the existing exact-draft `tools.ai approve` command after real local review. This test's
approval automation is an explicit *simulation of that human step*, not evidence of artistic
approval. A different offline process can reuse the approved content at the same observed
event with no provider file and no HTTP server. Repeated viewing also uses existing session
reuse. Widening the reader cursor alone does not create another cache/billing identity.

This live key deliberately includes session/epoch/command plus namespace, author, conditions
and source versions. It is not a cross-playthrough content pack or persistent memory anchor.
Changing the namespace cannot reuse the old approval. Persistent `memory` is rejected until a
verified save-branch adapter exists. General reusable creation remains in #45's explicit baked
authoring path; extending reviewed reuse across playthroughs is A02/K06/A06, not hidden here.
A03's shared cross-process reservation/monetary ledger is still separate. Existing per-process
limits and no automatic billable retries remain; no actual cloud cache or cost claim follows
from local HTTP usage fixtures.

## Reproduction and evidence levels

After composing/building the fixed native project using the ordinary repository setup:

```sh
python -m unittest discover -s tests -p 'test_ai*.py' -v
python tools/ci/kojo_trace.py .local/gemuera --ai
```

The second command extends the existing real H07 route, not a simulated interpreter. It uses
seven naturally executed author/condition paths, independent AI JSONL processes, a loopback
HTTP test service, exact-draft approval and a separate offline reader. It verifies original
output/state/RNG/predicate parity against tracing off, original priority, manual activation,
local reuse, and an in-flight reply discarded across real native restart and original LOAD.
The [actual original response](reports/a01-original-response.json) and
[measured report](reports/a01-evidence.json) are checked in for consumers.
The native workflow retains its old tests and uploads `a01-original-<run>` separately from
the unchanged H07 report. These original samples contain expired observation identities.

Historical A, target B, private-game UI, physical GPU, real model quality/cache/billing,
whole-game coverage and release acceptance are distinct gates. Private A has no automatic
supplement annotations. Never turn missing author evidence into permission to send it away.
Local source-kit and startup diagnostics are documented separately from exact Windows CI.

## Combination and rollback

No H07 DTO, native collector, public schema or dot visual file changes. A consumer already
containing #78 needs only this incremental Python/service/test/documentation work. Coordinate
the shared native CI step rather than replacing dot's workflow. Exact consumer combination
must be tested; a clean patch alone is not runtime acceptance.

Omit `execution` to retain the #45 current-wait path, choose classic for zero-generation
play, or remove this increment. Original scripts, bytes, saves, H03 authority and H07 ordered
history remain intact.
