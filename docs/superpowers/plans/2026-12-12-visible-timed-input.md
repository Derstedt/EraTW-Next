# Visible timed input

- Frontend #28 only, base `d1dbd79`. No game timer, save, or packet-contract changes.
- Pinned upstream `TINPUT` and `TINPUTS` set a duration, not remaining time, and separately set `DisplayTime`. Follow the author's choice: a quiet local cue only for a visible timer on a live interactive request. No countdown, no reveal for hidden timers, no cue for passive waits or duplicate cue on native UI.
- Test at 720×420 with neutral ERB public-timer then hidden-timer on the same VM. Existing native timeout/default remains. Confirm no focus theft or extra submissions; local presentation metadata is absent from serialized/frame API and history.
- Verify against the native console with pinned Godot, repository checks, and Draft only.
