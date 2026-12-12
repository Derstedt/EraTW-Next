# Inline native interaction

**Baseline:** d7b4cce; #25 handoff to #26. This work uses its own resume branch; no theme editor or background importer duplication.
**Goal:** Keep the current reading shell and expose the same native VM inline, while retaining explicit full native mode.
**Implementation:** Keep the native container parent fixed. Align its rectangle to the scene slot in inline mode, to the host rectangle in full mode. Forward gameplay key events only while the native surface owns focus; modern gameplay controls are read-only while native is active. Modal history and lifecycle transitions suspend forwarding. Do not modify VM, ERB semantics, file format, or input transport.
**Verification:** First run a failing real-engine fixture that requires inline mode, modern focus isolation, one native wait receipt, return focus, 720 px alignment, and the same viewport/session. Then implement host changes and run full existing smoke/authoring and Python checks. Headless routed input is not evidence of OS-level focus, actual pointer or IME acceptance. Record exact base and outcome.
**Rollback:** Use the prior branch or revert these changes only; no save migration.
