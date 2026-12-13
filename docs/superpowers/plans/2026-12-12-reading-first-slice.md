# Reading-first native scene slice

> Independent prototype from #24 at 2d2c5a6. This is not the #26/#27 feature implementation.

**Goal:** One playable view through the existing gEmuera entry point: an illustrative scene and an opaque reading column with visibly focused, wrapped choices.
**Architecture:** Restructure only the Godot workbench presentation. Reuse the same session and native guard; never retry or act on a newer, different choice. Original ERB and saves are unchanged.
**Stack:** Existing Godot Mono / .NET / gEmuera overlay. No new runtime dependencies or game assets.

- [x] In NextWorkbench.Tests.cs, assert actual reading and scene containers, resize to 720 and back, preserve the same focused choice and session, and exercise the displayed-button press/release through timed redisplay. Run the baseline self-test and confirm the UI assertion fails.
- [x] In NextWorkbench.cs and a visual partial, add wide/narrow reflow, restrained stage artwork and paper palette, a real font-size toggle, and secondary diagnostics. Wrap choice labels, preserve actionable focus where the meaning is unchanged, latch the displayed frame/value from press to activation and use the existing generation/decision guard.
- [ ] Recompose, compile and rerun the native fixture, run repository checks and unit discovery. Capture wide/narrow and large type when graphics is available; label synthetic ERB separately from original game.
- [ ] Verify diff excludes native/game rules, real assets, and other branches. Publish only the prototype branch; report exact checks and remaining risks.
