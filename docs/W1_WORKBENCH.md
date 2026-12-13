# W1 shared Godot workbench

This checkpoint stacks pinned #28 `22f988b`, #47 `6c43707`, #50 `040cea2`, and #51 `28f6674` (combined baseline tree `0b2e95bef3708f16743fb6e53ec29bc549de3991`). It does not merge those drafts or modify the native engine, rules, or saves.

**Window check for Snow:** use a separate copy of the pinned [gEmuera compose/build](NATIVE_PLAYABLE.md) setup from this branch. Run these commands after compose, .NET build, and asset import (PowerShell, with `$godot` and `$project` pointing at your binaries and composed test project):

```powershell
& $godot --path $project --resolution 1280x720 res://Next/NextWorkbench.tscn -- --next-w1-original
& $godot --path $project --resolution 720x600 res://Next/NextWorkbench.tscn -- --next-w1-original
```

Wait for the bundled original ERB to start. Open **探索**, pick an exit to read its details, open **同场人物**, inspect a person, then return to the atlas. Try both pointer and Tab/Enter. Escape from the atlas returns to reading; **原生菜单** opens the same native surface and **返回探索** returns to the atlas or person. Back from the atlas restores the original story choices. To check the fallback, start the same bundled ERB *without* the original-display flag: the explorer must show unavailable facts rather than sample names. The fixture flag never supplies data when an explicit game root is passed on a normal launch.

Keep screenshots at 1280×720 and 720×600. For actual A data, do not share it or its saves or visuals here; this checkpoint has no H04 producer binding. The native boundary test in `tools/ci/native.py` exercises the real workbench and original ERB in headless Godot and compares session, request, receipt and journal after navigation. It is not a physical input, rendered window, movement, or actual A acceptance.

For the candidate-identity follow-up, inspect the two routes to 望潮桥. They
must show different details without submitting anything. Activating the one
map marker moves focus to its routes but does not pick one. The route marked
身份未明 must leave a native-menu fallback and not become a selectable action.
The sample identities just exercise lookup and focus; only H04 can identify
actual game candidates, and H03 is still responsible for submission.

## Original layered character
With `--next-w1-original`, enter **探索 → 同场人物 → 青岚**. The ferry
keeper uses the original neutral coat/head/scarf above the existing river
backdrop. Select **白芷**: the stage falls back to the landscape, without
reusing the previous face. Check both window widths above and return to the
atlas or native menu.

`integrations/gemuera/w1-original-portrait/` is the unedited output of the
#41 exporter at `c89356f7c10767bd288f9ec569cfcd4fe265c117`, using only the
repository contributors' original neutral art, not either private game
source. The exporter's default authorization flag was not changed and
confers no rights for other packages. Renderer order is explicitly coat,
head, scarf; scarf frames keep 500/550 ms durations and the signed offsets.
The debug sample does not bind actual game character IDs, clothing,
expressions, or game clocks and is not official game art.

Opening **原生菜单** from the atlas or a person offers **返回探索**:
the explicit return goes to the page that opened it. During a forced or
timed native wait the return stays unavailable until the native request
changes. Full view remains available; leaving it during a required native wait restores the embedded native surface rather than hiding the wait. A different decision clears the old inspection instead of
reviving a stale route or actor. Opening the compatibility surface from
ordinary reading, or explicitly switching to the full native view, does
not create this return shortcut.

When using the existing local background map, the atlas and portrait
backdrop share the single texture accepted for the native scene. The
atlas keeps route lines and controls above a dimmed copy; the character
page fits very narrow images to avoid cutting a sliver. Inspecting a
route never changes the image. A missing or unmapped scene falls back
across all panels. This does not identify any location omitted by H04.
