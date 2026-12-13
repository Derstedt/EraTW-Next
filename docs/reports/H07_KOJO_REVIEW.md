# H07/W1-A1 review and recovery checkpoints

Base: #62 `9f178e3d93a2b387301c001b7d48ae76a0bb802c`; task #67.
Plan and shared symbols were registered before implementation. This is implementer review,
not an independent human approval. #44 remains the product plan. Historical A is not target B.

## Design review

- Observe the original call stack and actual selected control destination. Never reevaluate a
  predicate, call a function for inspection, or use additional random values.
- Reuse PresentationJournal. `kojo` records are diagnostic metadata in that same ordered log,
  not display mutations. Extend the shared cursor to pass over this known type before enabling
  its producer; full history retains it. Unknown operations still fail. Existing screen code
  stays unchanged. A standalone old binary requires the matching reader update.
- Attach source ranges at actual native buffer append, not at line flush. Preserve segmentation,
  layout, native truncation and choice identity. Keep fragment identity through wrapping/merging
  so rewritten prefixes are not mistaken for new dialogue.
- Distinguish observed author route from authored disposition. No output is never proof of
  silence or a gap. Only an explicit reviewed source-bound annotation can supply a confirmed
  speaker/narrator, silence, refusal or supplementary slot. TARGET stays an independent fact.
- K01 retains the exact original encoding/revision/definition/statement byte ranges. This is
  a locator, not a new AST, author permission, public sidecar format or executable model output.
- H04 remains responsible for return-time and following native train-wait observations.
  H07 relates to that evidence rather than calculating effects.

## Recoverable producer checkpoint

This commit preserves the compiled native producer and paired cursor on the own H07 branch.
It is NOT H07 acceptance. K01 locator, original acceptance fixtures and review results are
being committed separately; they must be present before the final PR is accepted.
Local compilation uses the retained pinned source kit, not a native Git checkout, and reports
an offline NuGet vulnerability-query warning. No clean vulnerability scan is claimed.
Real A, #64 combination and new exact-SHA remote CI remain pending. No private scripts,
assets, fonts, saves, credentials or original game logs are included.
