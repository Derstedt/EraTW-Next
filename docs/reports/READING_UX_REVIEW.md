# Reading UX check against game guidance

Scope: independent Draft #28 reading prototype on the pinned gEmuera and repository-authored neutral ERB. This is a design review, not a compliance certification. No private game art, physical desktop capture, screen reader, or controller has been tested here.

| Reference | Prototype evidence and limits | Next verification |
|---|---|---|
| [Xbox XAG 101: text display](https://learn.microsoft.com/en-us/xbox/accessibility/xbox-accessibility-guidelines/101) | 18/23 px presets, shared CJK body/option font with named fallback, actual viewport reflow at 1280 and 720. Sizes are Godot settings, not measured glyph heights on physical displays; two sampled characters aren't a glyph-coverage assessment. | Measure rendered glyphs and try 200% with long localized choices and transcript on a real display before exposing a larger setting. |
| [Xbox XAG 112: UI navigation](https://learn.microsoft.com/en-us/xbox/accessibility/xbox-accessibility-guidelines/112) | Existing Godot tests exercise keyboard paging, Esc and return focus for history and appearance; native event and modern controls use one VM. This verifies particular sequences, not every transition or multi-input platform support. | Repeat the read → choice → history → return flow with real keyboard and reader technology; add controller only if supported for this player. |
| [Xbox XAG 114: UI context](https://learn.microsoft.com/en-us/xbox/accessibility/xbox-accessibility-guidelines/114) | The stage title and fallback status are separate, and the input owner is marked for inline native. The ordinary footer still needs to distinguish waiting to continue from entering a number or text. | Current slice: label the input type persistently and label the next action; verify native receipts and usability in a short viewport. |

For the reading screen, let the scene set the mood, then give prose and the action under the player's control the strongest cues. Don't add a second diagnostics dashboard. When real desktop and authorized media become available, compare the widest, shortest and densest known scenes before polishing decorative elements.
