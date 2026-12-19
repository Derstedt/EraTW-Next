# W1 shared Godot workbench

This checkpoint stacks pinned #28 `22f988b`, #47 `6c43707`, #50 `040cea2`, and #51 `28f6674` (combined baseline tree `0b2e95bef3708f16743fb6e53ec29bc549de3991`). It does not merge those drafts or modify the native engine, rules, or saves.

**Window check for Snow:** use a separate copy of the pinned [gEmuera compose/build](NATIVE_PLAYABLE.md) setup from this branch. Run these commands after compose, .NET build, and asset import (PowerShell, with `$godot` and `$project` pointing at your binaries and composed test project):

```powershell
& $godot --path $project --resolution 1280x720 res://Next/NextWorkbench.tscn -- --next-w1-original --next-window-size=1280x720
& $godot --path $project --resolution 720x600 res://Next/NextWorkbench.tscn -- --next-w1-original --next-window-size=720x600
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
route never changes the image. After an observed native arrival, the new
image is briefly revealed from the theme's base color on all surfaces.
The previous image is not crossfaded, and the position, text and controls
remain immediate. Reduce motion, launch, and native LOAD skip the effect.
A missing or unmapped scene falls back across all panels. This does not
identify any location omitted by H04.

## H04 original or verified local play
Use the existing launcher with an exact locally reviewed H04 region profile
(`--region`; see [H04 region notes](H04_NATIVE_REGION.md)). First use the
native **Move** command, then **探索** to inspect the currently drawn atlas.
Only a unique advertised exit can be confirmed; unknown passability and
cost remain native decisions. If native values are ambiguous, use the original
menu. Cancelling a selection does not move. Confirming enters the native
surface for any intermediate choice. If the native mailbox explicitly
rejects that exact confirmation as stale before consumption, the inline
view says it did not execute. Nothing is resent. **返回探索** uses the next already
observed location, never the chosen destination as a prediction. The people
page presents only observed actors and state, with interactions still in the
native menu. Cold-save and ownership checks are handled by the existing H04
fixture; no private assets or dialogue are included here.

`python tools/ci/world_movement.py .local/gemuera` uses original neutral
ERB through this same Godot workbench. It is not an actual A playthrough or
a rendered-window check. Add `--author-title` to run the original script's
explicit title choices before world initialization. **留在标题** stays in the
original menu; **开始旅程** enters the first observed area in the same VM.
Explore is unavailable at this pre-initialization title; no save slots or
startup decisions are invented by the client.

If the window rejects an invalid game directory, **选择游戏目录…** lets an
unscoped launch retry with a trusted directory (containing ERB and CSV, DAT
or resources). It never starts the bundled example as a substitute. A
launch with extra options such as a watch profile or local control must be
restarted with matching configuration instead. Headless invalid starts
still return an error, not a waiting recovery window.

Use **查看附近** to magnify the observed cells around the current place.
When screen-space markers overlap, they become non-interactive dots and
all original exits stay in the list. A larger or zoomed view can restore
separate map buttons. Add `--dense-atlas` to the original runner to check
neighboring **Riverside** and **Reed gate** at 720×600. Neither view submits
or changes an exit.

When the original menu advertises a unique target for the inspected person,
**设为交互目标** sends that original choice once. Inspection does not select a
target. The target label changes only after the native observation changes,
and this control sends no separate conversation command or inferred cost.
If a matching original choice is not visible and unique, use **原生菜单**.

For W1, the confirmed original target can show a separate **执行** button
for the verified native COM300 option when H04 advertises it. The action
uses the original menu's label and hands any extra steps back to the same
native surface. Unknown affordances remain in the original menu. Choosing a
target never runs this command; submission does not name a speaker, imply
that the action settled, or predict any cost. The original history retains
transient dialogue even when native code clears the current menu. When a
workbench-started conversation returns, the people page can show changed
player readings at the native call boundary. A pending wait, missing value,
or a later load does not supply an observation. These are not costs or a
claim about later settlement.

### Snow: original H04 window
After compose, C# build and the usual Godot asset import, set `GODOT_BIN`
to the verified Godot Mono executable. These start a real, manually
operated original workbench, not the automated input test:

```powershell
python tools/ci/world_movement.py .local/gemuera --window 1280x720
python tools/ci/world_movement.py .local/gemuera --window 720x600
```

To exercise recovery, the original **Move** menu's ambiguous **Locked store**
entry is rejected by the native gate; the app never invents an independent
modern action for it. A confirmed **Riverside** trip offers the native
**Stop here** during the encounter. Return to **探索** to see the interrupted
journey and current **Lantern room**, with no stale confirmation. Reopen
**Move**, explicitly confirm **Riverside** again, and continue in the
original encounter. Return
to exploration and select **返回阅读** to check the stage title has changed
from **Lantern room** to **Riverside**. The original encounter must not
present **Riverside** as the current location before arrival. Reopen
**探索**, open the people page, and use **Inspect people** in
**原生菜单**. Return with **返回探索**, then inspect **Gardener** before
confirming the target and **执行：Talk**. The relationship section shows only
the inspected person's observed values. The original target list exposes
the Gardener's affection but not trust; after native target confirmation,
the native status can supply trust. Inspecting another person never reuses
the Gardener's values. Appearance and equipment text remain verbatim in the
original menu and history. The client does not label `LOOK_AT` or
`SHOW_EQUIP_2` text as belonging to a named person: the target when the
function returns may differ from the target under which a line was buffered.
This does not change original display, save data, numerical observations
or the separately bound original portrait.
Filled accent buttons commit original input only when available: departure,
target selection and the currently supported interaction. Navigation, cancel
and history remain subdued; disabled actions lose the fill. The collapsed
**查看其他原生选项** panel shows up to eight actual entries from the current
native menu. Focus a row and press Enter to inspect the full original label
and its observed status. This is the current native menu, not a list of
actions for the person being inspected. Same-value, gate-denied and
unevaluated entries stay distinct. Inspecting a row never executes it;
**前往原生菜单** separately
hands focus to the same original wait and clears the preview.
The appearance drawer also offers **静音** as a preview of this run's game
audio mixer. **取消** restores the prior mute state; **应用本次** retains it
without changing author volume or saving an audio preference. It does not
start, stop or advance the original game.
Open **历史** to see the original line if the menu cleared it. Each
launch uses an isolated original fixture and bound profile. For private
A, use the separately reviewed local game/profile; these commands do not
touch it.

To inspect the optional H07 role headings, append
`--kojo-history-preview` to either original window command. Execute the
original Talk action, return to the people page, open **回看刚才的原生记录**
and toggle **演出预览**. Raw history is the default. A fully source-bound
line with reviewed voice spans may display **角色发言** and **旁白** in
the original span order. Wrapped or partially supported lines keep their
original form; switching off the preview always shows the original line breaks. This slice does not
assign actor names, portraits or wardrobe, infer author intent, or change input.
Without the preview flag, the same original command does not enable Kojo.
For a separately reviewed local game and region profile containing the
explicit H07 annotations, the launcher also accepts
`--region <profile> --history-performance-preview`. The presentation switch
does not configure the producer or send data to a network or model. Add
`--live-performance-preview` separately to show verified role headings in
the reading rail during play. The default live rail remains original, and
the native input surface and original history always remain available.
When H07 is available, the reading rail's **演出预览** button toggles between
the current original and its reviewed role captions without consuming input.
The control is hidden without an observed H07 profile and does not change
the history view or save a cross-session preference.

For the original W1 fixture, append both `--kojo-history-preview` and
`--kojo-live-preview` to exercise a real **WAIT** between the original
conversation and the next native menu. The reading rail shows only the
currently displayed spans, and the original key advances the native wait.
With `--capture-dir` this also captures the live passage in both widths.
When a verified current backdrop is available, the wide live reading rail
retains a small scene strip alongside the original input surface. An authored
pause at 720×600 can use a shallower strip; a short window or large compact
text gives that space back to the passage. The strip reuses the actual
current image and cannot take focus or infer a speaking character.

For automated screenshot evidence on a graphical Godot host such as Snow, use a
**new directory** (no uploads, no capture of the private game):

```powershell
python tools/ci/world_movement.py .local/gemuera --capture-dir .local/w1-captures --kojo-history-preview
```

This mode drives the original fixture and captures the departure confirmation,
people card, other native options and optional history preview from the rendered viewport at
1280×720 and 720×600. It checks root and viewport dimensions and the visible
control after resize, then verifies the raw PNG dimensions; the ordinary
start/restore checks still inspect the actual initial root sizes. It uses
isolated application settings, refuses a headless driver or reused directory,
and does not claim physical GPU or hand-operated evidence. Only
`ERATW_W1_CAPTURE_SET:PASS` confirms the full set. Without the history
flag, it still captures map, people and the native options list. **--window** remains manual and separate.

Append `--observed-backdrops` to either window command to use two original
test swatches, driven by the native fixture's observed player location.
With `--capture-dir` this adds the arrived **reading** stage at both sizes.
The runner checks that an encounter does not display the destination early,
then matches one decoded texture across the arrived chart, reading and people
views. The second process checks that the native save selects the right image
again. These swatches are only for verification, not shipped game artwork.

Append `--original-portrait` to the original W1 command to put the exported
three-layer study into the normal people page. Inspect the observed
**Gardener** to see the labeled fictional sample and **Visitor** to clear it.
The preview does not select an interaction target, identify a speaker or
claim the character wore these layers. **外观 → 减少动态** holds the portrait
at its first frame. Preview is reversible; **应用本次** is session-local,
and **设为默认** remembers the choice independently of game saves. In capture mode this adds a focused
portrait view at both window sizes, independently of the people action view.

The automated original W1 check saves in **Riverside**, makes the actual
return trip to **Lantern room**, then uses original **Load** without
restarting. It checks that native location, time and people match the save
again, abandons the future backdrop and inspected person, and rejects the
old menu decision. After closing that Godot process, a separate process
loads the same slot again. Neither load changes the native save bytes.
No new save controller or file format is involved.

After a verified return from the native COM300 call, **回看刚才的原生记录**
opens the existing local history at the interaction's start. It preserves
the unfiltered native text in order, not an inferred speaker or separate
script. The historic page may include neighboring menu output; long
interactions still use the normal next-page control. The shortcut does not
replay anything and disappears after changing session or loading.

The window command hands its size to the workbench as well as to Godot.
The workbench applies it once after the native host initializes; users
can still resize the window normally. On Windows, check the resulting
root viewport and the original screenshot size, not just the command.
On both sizes check Paper/Night/custom accent, especially person rows and
the departure hint before confirming.

The people page keeps the portrait/background as the main composition at
wide widths, with identity, original interaction target and observed
status alongside it. At 720×600 the scene sits above the dossier and the
action rail still identifies the selected person. Try the original art
entry with 青岚, then 白芷: switching to someone without an explicitly
bound original portrait should leave only the backdrop, not the last face.

The H04 atlas fits only observed native cells, with one shared scale for
rows and columns and a distinct, non-clickable current-location mark.
Numbered map pins refer to the exit list. Cells without a safe distinct
pin remain on the list; current-position actions are also listed rather
than covering the location mark. A gap, decorative line, or neighboring
cell does not imply a passable route or distance.


### Atlas shortcuts to visible people

The atlas shows up to two observed names under **人物速览**. Select a name to
inspect that person's dossier without changing the original target or sending
an action. The roster uses the same labels for visible namesakes. **返回地图**
restores the originating control and scroll on the same map/decision; stale or
departed identities do not open another person. **同场人物** still opens the
full roster.

### Optional reviewed offline supplement

Normal play does not start a review process or access an approval library.
To opt in, provide all of `--offline-review-database`,
`--offline-review-profile`, and `--offline-review-library` with the existing
local `--control` endpoint and a reviewed `--region` profile. After the
latest supported original episode actually settles, **本地补充** can open
its separate reviewed text, without replacing original speech or the
native menu. In very short windows it yields space to the original
passage. A different wait, movement, load or leaving the view clears it.

The click runs one private `tools.player_offline_once` process with the
captured event, exact native wait and view generation. It never configures a
model provider, executes a cue or submits input. A missing, stale or
unreviewed result leaves the native game unchanged. Approval is not reusable
across unrelated sessions; the examples are stamped with expired identities.
See [A01 executed context](A01_EXECUTED_CONTEXT.md).

### Q03 hardware-frame baseline (manual, no screenshots)

Record the exact source SHA and engine package. Set `GODOT_BIN` to the prepared
Godot console binary and use the same fixture flags twice on Snow, changing
only the actual window size for the comparison:

```powershell
python tools/ci/world_movement.py .local/gemuera --window 720x600 --gpu-baseline --author-title --dense-atlas --observed-backdrops --original-portrait --speaker-portrait --kojo-history-preview --kojo-live-preview
python tools/ci/world_movement.py .local/gemuera --window 1280x720 --gpu-baseline --author-title --dense-atlas --observed-backdrops --original-portrait --speaker-portrait --kojo-history-preview --kojo-live-preview
```

The ordinary commands intentionally use tiny original swatches for quick
correctness checks. For a separate full-size artwork workload, add
`--full-size-backdrops` to the same manual command; it requires both
`--gpu-baseline` and `--observed-backdrops` and cannot run with PNG capture.
Before Godot starts it generates textured, deterministic 1920×1080 RGB8 PNGs
for the same three original room keys. The one-time
`ERATW_W1_BACKDROP_FIXTURE` line gives dimensions, SHA-256, compressed bytes and
decoded RGB payload, plus the compression runtime version. These are synthetic
test inputs, not private assets or measurements of GPU memory or frame timing.
Keep the exact generated hashes,
window, renderer and route fixed for comparisons. Compare both frame-time
spikes and the wait from native arrival to the first correct artwork (or time
spent on fallback); the fixture log does not measure that wait or prove
display presentation. A fresh process gives a cold client cache, not
necessarily cold OS file pages.

This mode uses an isolated temporary game/app profile and manual input. The
one-time `ERATW_W1_GPU_BASELINE` JSON line reports the actual runtime
adapter, driver/API, renderer, root and viewport, process ID, VSync and cap.
It is not a GPU timing result or proof against a software adapter. Headless
reports unavailable. Leaving out both `--window` and `--capture-dir` would
normally select **headless**, not a windowed timing pass. Run the existing
separate PNG capture for visuals only; never include its readback/write in
pacing samples.

Use the same route, map → encounter → Riverside → Gardener → original
dialogue → map, for at least three separate cold and warm passes. Record OS
graphics driver version, refresh and scaling alongside JSON. If PresentMon
is already available, capture only this process with
`PresentMon.exe --process_id <pid> --output_file w1-warm-720.csv --qpc_time_ms --no_track_input`,
retaining dropped-frame rows. Summarize the local CSV without sending it
anywhere:

```powershell
python tools/ci/w1_presentmon_summary.py w1-warm-720.csv --pid <pid>
```

If that process has multiple swap chains, inspect the local CSV and add
`--swap-chain <address>`; the tool never chooses one by frame count.
For an already annotated transition interval, add both `--start-ms` and
`--end-ms` using the same `CPUStartQPCTime` clock from `--qpc_time_ms`.
This filters by CPU-frame start on an inclusive-start/exclusive-end range,
so an interval at the boundary can still span the cut. It cannot infer
native arrival, first correct art, or visible fallback duration.

Compare sample counts and nearest-rank P50/P95/P99/max for each metric,
rather than a single average. “Present” is inter-Present, not a GPU job;
display duration uses the reported column named in the result. Missing
metrics are null, not zero; a display trace entirely marked unavailable
is not proof of universal frame drops. Optionally set `--frame-budget-ms`
using the intended refresh rate for a count above that reference. See the
[PresentMon Console CSV definitions](https://github.com/GameTechDev/PresentMon/blob/main/README-ConsoleApplication.md#csv-columns).
Use
[Godot Visual Profiler](https://docs.godotengine.org/en/4.7/tutorials/scripting/debug/debugger_panel.html#visual-profiler)
in a separate attribution pass; Linux headless timing, CPU script time,
GPU render work and OS display cadence are distinct. For the [PresentMon
OpenGL limitations](https://github.com/GameTechDev/PresentMon/blob/main/README.md#analyzing-opengl-and-vulkan-applications),
report missing counters as unavailable. Keep traces local, no game files,
saves, screenshots or private paths in shared reports.
