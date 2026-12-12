# Give large text room before expanding the preset

- Frontend draft #28 base `2dd987c`. Use the existing 720×420 neutral native menu. At internal 36 px the story occupies only 66 px because decorative stage and vertical chrome compete for height. First require 96 px in the live story rectangle, with stage caption, choices, input, submit and the native wait preserved. Use the same native fixture on the existing 18/23 px defaults as regression coverage.
- Shrink decorative stage and excess spacing only in short, narrow modern reading at 36 px. Keep the scene title and status, same text size and action area. Assert that falling back to 23 px restores the regular stage, and the input and keyboard behavior match the base.
- Run five actual Godot neutral ERB lanes; no new public size control, physical readability or game-content claim. Keep draft-only delivery.
