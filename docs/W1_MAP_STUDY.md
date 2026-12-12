# W1 / U03 map and exit list study

[Issue #46](https://github.com/Derstedt/EraTW-Next/issues/46) · [native handoff #23](https://github.com/Derstedt/EraTW-Next/issues/23#issuecomment-7659954828)

The original Qingwu Valley preview runs in the Godot client project, but this scene **does not connect to a game or open a VM**. Its data is invented, including the route statuses, place names, and visible person. The main game's entry point, native menus and saves are unchanged.

The atlas and list share a presentation model keyed by region and local place identifier. Pointer or keyboard selects an exit for inspection only. Copper denotes current position or selected route, and the list states availability in words; unresolved data is not shown as blocked. The layout stacks at narrow widths. Until H03/H04 provide a confirmed mapping, the study does not submit an action or guess how to reach a place.

From the pinned gEmuera project assembled by `tools/compose_gemuera.py`, build the C# project and import assets using the usual [native integration steps](NATIVE_PLAYABLE.md). Then enter the preview explicitly:

```sh
"$GODOT_BIN" --path .local/gemuera --resolution 1280x720 res://Next/NextMapStudy.tscn
"$GODOT_BIN" --headless --path .local/gemuera res://Next/NextMapStudy.tscn -- --next-map-check
```

Review the route marker and corresponding list at 1280×720 and 720×600. The focused exit may be selected with Enter. The automated scene check sends pointer and keyboard events, confirms the same local identifier in two regions does not collapse into one, checks the compact bounds, and verifies no native frame appeared. This is not a rendered-window screenshot or W1 gameplay evidence.
