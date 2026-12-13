# Reading UX check against game guidance

Scope: independent Draft #28 reading prototype on the pinned gEmuera and repository-authored neutral ERB. This is a design review, not a compliance certification. No private game art, physical desktop capture, screen reader, or controller has been tested here.

| Reference | Prototype evidence and limits | Next verification |
|---|---|---|
| [Xbox XAG 101: text display](https://learn.microsoft.com/en-us/xbox/accessibility/xbox-accessibility-guidelines/101) | 18/23 px presets, shared CJK body/option font with named fallback, actual viewport reflow at 1280 and 720. Sizes are Godot settings, not measured glyph heights on physical displays; two sampled characters aren't a glyph-coverage assessment. | Prototype 36 px geometry and tall-choice keyboard reading are tested below. Check rendered glyphs and overall reading flow on real displays before exposing 36 px. |
| [Xbox XAG 112: UI navigation](https://learn.microsoft.com/en-us/xbox/accessibility/xbox-accessibility-guidelines/112) | Existing Godot tests exercise keyboard paging, Esc and return focus for history and appearance; native event and modern controls use one VM. This verifies particular sequences, not every transition or multi-input platform support. | Repeat the read → choice → history → return flow with real keyboard and reader technology; add controller only if supported for this player. |
| [Xbox XAG 114: UI context](https://learn.microsoft.com/en-us/xbox/accessibility/xbox-accessibility-guidelines/114) | The stage title and fallback status are separate, and the input owner is marked for inline native. The footer now says 继续 when advancing dialogue and uses a persistent 文字 or 编号 label for data input. Native keyboard entry passed at 720×420. | Validate the cues with a screen reader and physical IME. |

For the reading screen, let the scene set the mood, then give prose and the action under the player's control the strongest cues. Don't add a second diagnostics dashboard. When real desktop and authorized media become available, compare the widest, shortest and densest known scenes before polishing decorative elements.

## 36 px feasibility at 720 × 420

The Linux headless Godot 4.7 harness temporarily applied 36 px (twice the 18 px default) to the original neutral ERB menu. The story originally retained only 66 px of height. The large-type narrow layout now trims decorative stage and surrounding whitespace, increasing the measured story region to 98 px while retaining the entry, submit button, and scene caption inside the host. The same fixture returns to the ordinary layout when set back to 23 px. The real six-line Chinese action, once the VM's line fragments were reunited, produced a 332 px button in an 82 px scrolling viewport. Its beginning and end were reachable without horizontal scrolling; reaching the end took a 251 px vertical offset in this run and preserved keyboard focus and the same pending request. Geometry can vary with platform font fallback.

The initial geometry probe set the scroll offset directly. A separate keyboard check now exercises the visible Page Up / Page Down prompt at both 23 and 36 px. Page keys travel through the focused tall action with a small overlap, stop at its ends, and neither submit nor move focus. The prompt hides when focus moves to a short choice; normal Enter still routes the original native selection.

The overflowing story itself now presents the same keys on its heading while focused, with a theme-colored [RichTextLabel focus outline](https://docs.godotengine.org/en/stable/classes/class_richtextlabel.html#class-richtextlabel-theme-style-focus). This reuses Godot’s existing keyboard scrolling rather than intercepting input. At both 23 and 36 px, the fixture verifies Shift+Tab from actions to story, reading earlier and latest text, and Tab back without sending a VM decision.

**The public presets remain 18/23 px.** Even with the extra 32 px at 36 px, this is still a limited window with competing story and action areas. These layout and keyboard tests use synthetic content and are not evidence of comfortable reading on a physical display. Before adding the setting, verify extended narrative, long menus, glyph legibility and assistive technology on a real display.

## Reading measure on a wide display

At 2560×720, the original reading column was 1,180 px wide even with 18 px type. A centered column now uses the actual width of roughly 40 representative Han glyphs in the selected font (about 720 px at 18 px or 920 px at 23 px in the test environment). This is a design reference from [Xbox XAG 101](https://learn.microsoft.com/en-us/gaming/accessibility/xbox-accessibility-guidelines/101) and [W3C guidance on visual presentation](https://www.w3.org/WAI/WCAG22/Understanding/visual-presentation), not a hard character count or conformance claim. The stage and equal left/right gutters keep the prose left-aligned, and actions and entry remain on the same grid. The 1280×720 layout is restored on resizing; Chinese punctuation, mixed-width text, and platform font fallback can change the actual glyph count.

## Reading toolbar hierarchy

Large text, History, and Appearance form the first group. Inline native, full native, and Diagnostics remain one click away in a separated, visually quieter group; readable text and the existing focus outline are retained. At 720×420 the fixture verifies that Tab traverses the two groups in that order and that neither group escapes its container or sends an input to the VM.

## Fallback scenery at compact proportions

A narrow, 720×62 stage now has its own quiet dusk panorama instead of center-cropping the near-square illustration to an 8% sliver. This is [responsive art direction](https://developer.mozilla.org/en-US/docs/Web/HTML/Guides/Responsive_images) applied to the built-in fallback only: the tall illustration returns on an ordinary stage, and valid mapped user art still takes priority. Godot's fixture checks real bundled texture selection, aspect retention, scene-label geometry and unchanged input ownership. It does not establish design quality on a physical display.

## Appearance comparison in a shorter, narrower window

The comparison card is based on available room for actual editors, gutters, and comparison content instead of a fixed 660 px cutoff. At 640×420 the in-session appearance sheet now shows both the reading font sample and the representative choice beside the controls; actions stay available and cancel still reverts. At 720×600 the existing inline sample returns. This is desktop window geometry, not a mobile support claim.

## Background status without diagnostic copy in the scene

A fallback badge now says “默认背景” when a scene has no assigned art and distinguishes loading from failure. The full reason is available in its tooltip and accessibility metadata. At 640×420 the unmapped badge occupies at most 100 px instead of the previous 217 px and does not overlap the scene title. The tests also retain the explicit missing-image reason and check that a stale mapped image cannot overwrite the fallback.

## Controller return from reading overlays

History and Appearance accept the mapped controller Cancel action, with B scoped to those panels when the project has no button binding. Appearance cancels the draft, and both restore focus without advancing the original VM. Five native runs use injected Godot joypad events. This is not a physical-controller result and does not imply general controller support. Keyboard Escape, focus traversal and IME cancel stay on their original paths.

## Mixed-script choice and font sample

Appearance now previews a CJK/Latin phrase in the actual selected font alongside a sample choice. The neutral ERB uses a deliberately wrapped choice containing Simplified and Traditional Chinese, English text and spaces, punctuation, one supplementary Han code point and an emoji. The adapter must preserve the complete authored string and its accessibility name while the existing reading and choice flows keep the original numeric action. The mixed-string test exposed a gap between the font measurement and the shaped label’s minimum height. The option now reserves at least the shaped label’s height while preserving the existing sizing allowance so the scroll boundary includes its last line. This checks content and layout, not whether every platform has a glyph for the tested characters.

## Windows font discovery

[Issue #39](https://github.com/Derstedt/EraTW-Next/issues/39) records a Windows 11 DirectWrite enumeration error reproduced independently of game content. Windows now probes the existing font-family preference order directly, using the [engine’s named SystemFont API](https://docs.godotengine.org/en/stable/classes/class_systemfont.html). It still verifies the resolved name and representative Han glyphs and keeps the explicit fallback. Non-Windows discovery and strict stderr checks are unchanged. The prior Windows evidence is for [candidate #40](https://github.com/Derstedt/EraTW-Next/pull/40), not a substitute for this integration head’s Windows CI or physical desktop testing.
