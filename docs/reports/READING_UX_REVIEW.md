# Reading UX check against game guidance

Scope: independent Draft #28 reading prototype on the pinned gEmuera and repository-authored neutral ERB. This is a design review, not a compliance certification. No private game art, physical desktop capture, screen reader, or controller has been tested here.

| Reference | Prototype evidence and limits | Next verification |
|---|---|---|
| [Xbox XAG 101: text display](https://learn.microsoft.com/en-us/xbox/accessibility/xbox-accessibility-guidelines/101) | 18/23 px presets, shared CJK body/option font with named fallback, actual viewport reflow at 1280 and 720. Sizes are Godot settings, not measured glyph heights on physical displays; two sampled characters aren't a glyph-coverage assessment. | Prototype 36 px geometry and tall-choice keyboard reading are tested below. Check rendered glyphs and overall reading flow on real displays before exposing 36 px. |
| [Xbox XAG 112: UI navigation](https://learn.microsoft.com/en-us/xbox/accessibility/xbox-accessibility-guidelines/112) | Existing Godot tests exercise keyboard paging, Esc and return focus for history and appearance; native event and modern controls use one VM. This verifies particular sequences, not every transition or multi-input platform support. | Repeat the read → choice → history → return flow with real keyboard and reader technology; add controller only if supported for this player. |
| [Xbox XAG 114: UI context](https://learn.microsoft.com/en-us/xbox/accessibility/xbox-accessibility-guidelines/114) | The stage title and fallback status are separate, and the input owner is marked for inline native. The footer now says 继续 when advancing dialogue and uses a persistent 文字 or 编号 label for data input. Native keyboard entry passed at 720×420. | Validate the cues with a screen reader and physical IME. |

For the reading screen, let the scene set the mood, then give prose and the action under the player's control the strongest cues. Don't add a second diagnostics dashboard. When real desktop and authorized media become available, compare the widest, shortest and densest known scenes before polishing decorative elements.

## 36 px feasibility at 720 × 420

The Linux headless Godot 4.7 harness temporarily applied 36 px (twice the 18 px default) to the original neutral ERB menu. The story retained 66 px of height and the entry, submit button, and scene caption stayed inside the host. The real six-line Chinese action, once the VM's line fragments were reunited, produced a 332 px button in an 82 px scrolling viewport. Its beginning and end were reachable without horizontal scrolling; reaching the end took a 251 px vertical offset in this run and preserved keyboard focus and the same pending request. Geometry can vary with platform font fallback.

The initial geometry probe set the scroll offset directly. A separate keyboard check now exercises the visible Page Up / Page Down prompt at both 23 and 36 px. Page keys travel through the focused tall action with a small overlap, stop at its ends, and neither submit nor move focus. The prompt hides when focus moves to a short choice; normal Enter still routes the original native selection.

The overflowing story itself now presents the same keys on its heading while focused, with a theme-colored [RichTextLabel focus outline](https://docs.godotengine.org/en/stable/classes/class_richtextlabel.html#class-richtextlabel-theme-style-focus). This reuses Godot’s existing keyboard scrolling rather than intercepting input. At both 23 and 36 px, the fixture verifies Shift+Tab from actions to story, reading earlier and latest text, and Tab back without sending a VM decision.

**The public presets remain 18/23 px.** At 36 px the story region above the options was only 66 px high, and these are layout/keyboard tests for synthetic content, not evidence of comfortable reading on a physical display. Before adding the setting, verify extended narrative, long menus, glyph legibility and assistive technology on a real display.
