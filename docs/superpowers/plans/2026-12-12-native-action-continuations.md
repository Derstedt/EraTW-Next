# Native button line continuations

- Claim: #28 reading presentation, base `ac4c403`, exact prior checks green. Keep upstream input, journal lines, resources, API fields and renderer behavior unchanged.
- At pinned gEmuera `ff3ce7e`, `ConsoleButtonString.DivideAt` creates a new button fragment and copies its value, generation, title and error position, but has no logical identity. Equal submit values on separate author buttons are legitimate. Do not deduplicate by value or heuristics.
- Neutral ERB first proves an extra-long label splits into multiple captured choices and two distinctly authored equal-value choices survive. Link only real splits via an internal object identity in the pinned overlay, then reassemble the captured labels in native order. Existing native lines are not rewritten.
- Validate exact hook matching, fixture/receipt, real Godot and prior paging, plus repo gates. Rollback the commit and recompose on a fresh pinned checkout if the older composer rejects the new managed file. No protocol or game assets involved.
