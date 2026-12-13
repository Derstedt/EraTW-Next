# Local custom appearance default

- Claim: frontend only, Draft #28; base `fa7a042`, #26 has no newer commit and #27 has no branch. No changes to game inputs, saves, assets, or backend contracts.
- First drive the real drawer: choose night, low-contrast accent and requested serif, prove Apply and Cancel do not write, explicitly save, then verify a fresh native process restores intent and keeps text/focus readable. Also start from unchanged v1 bytes, upgrade explicitly, and retain future/invalid bytes without overwriting.
- Persist the preset plus two bounded values in local schema v2. Read v1 unchanged, and refuse duplicates/unknown fields. Store a stable requested font ID, not font files or OS paths. Keep existing temporary-file publication and fallback rules.
- Run pinned Godot Mono/ERB, repository tests, and self-review. Publish only the tested isolated branch, leaving #28 in Draft; rollback by reverting this slice, not rewriting branch history. Private game, OS IME and graphical hardware remain unverified. A previous UI build may not read v2 but will leave the bytes intact.
