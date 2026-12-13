# Test mixed-script choices and preview the font players will actually read

- Own Draft #28, base `8fc026b`. Extend the original neutral wrapped-action story to contain simplified and traditional characters, spaces, curly punctuation, a Latin place name, and supplementary characters. Test exact text and accessible name after native continuations, first/last-line reachability and the same original numeric decision. A preserved code point is not a verified glyph.
- Make the existing Appearance font sample include short CJK and Latin text, without requiring a font that can display rare characters. At 640×420 and selected 23 px the prose sample and option sample must still be together with usable cancel/apply controls.
- Keep ERB contracts, font dependencies, routing and presets unchanged. Count actual Godot lanes and distinguish platform/font coverage from codepoint preservation.
