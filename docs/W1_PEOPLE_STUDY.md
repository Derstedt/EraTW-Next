# W1 / U05 people inspector

[Issue #49](https://github.com/Derstedt/EraTW-Next/issues/49) · [native handoff #23](https://github.com/Derstedt/EraTW-Next/issues/23)

This scene uses original fictional participants and does not open a game. It separates **who you are inspecting** from **the target reported by the game**. The reading pane shows only supplied, visible facts; a missing value displays as unobserved. Shared display names are not IDs, rearranging a list must not retarget inspection, and a participant disappearing clears the details. A new session clears prior inspection. There is no input submission or state change in the sample.

Using a C#-built and imported project prepared by [the normal native integration steps](NATIVE_PLAYABLE.md):

```sh
"$GODOT_BIN" --path .local/gemuera --resolution 1280x720 res://Next/NextPeopleStudy.tscn
"$GODOT_BIN" --headless --path .local/gemuera res://Next/NextPeopleStudy.tscn -- --next-people-check
```

Review the roster and details at 1280×720 and the stacked view at 720×600. The scene-tree check is not OS input, a rendered screenshot, or a native actor-action test. A verified H04 snapshot and H03 confirmation remain necessary before connecting this UI to real people or commands.
