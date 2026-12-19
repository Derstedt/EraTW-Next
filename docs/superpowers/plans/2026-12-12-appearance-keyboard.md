# Appearance keyboard focus

- Scope: Draft #28 only, base `0a56303`; do not duplicate #26/#27 or touch VM/input contracts. Prior exact-head checks green.
- Use the keyboard behavior from the [W3C modal dialog pattern](https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/) as a design reference, not an ARIA or assistive technology compliance claim for Godot. Open on the selected preset; Tab and Shift+Tab visit only enabled controls in reading order and wrap; Escape exits and restores opener. Keep native text editing/IME priority while composing.
- First demonstrate any failure via real root window key events at 720 px; exercise invalid hex, forward/backward wrapping, reopening, same VM/request/receipt, and usable keyboard after dismissing.
- Keep editable appearance controls above their Apply/Save/Cancel actions. No files persisted in the focus test and no physical IME/screenshots claimed. Verify through pinned native fixture and existing checks; update Draft #28 with proof and rollback by revert.
