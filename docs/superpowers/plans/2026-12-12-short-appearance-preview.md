# Short-window appearance preview

- Frontend #28 only, base `ebd85fe`, no competing branch and prior exact CI green.
- Measure 720×420 / 23 px while night and serif are selected. Ensure reading choices are demonstrable on their real colors and font even if the settings take the space formerly used by the game transcript. Confirm/Cancel must remain on screen and focus must survive reflow.
- Use a bounded, inert sample panel beside settings when the window is short and wide enough to hold both; preserve the inline sample at ordinary sizes. Reuse actual text/choice typography and safe palette tokens, not a separate style scheme. No change to persistence, VM, assets, or native view.
- Verify with the Godot root viewport and neutral ERB, then publish only the validated Draft slice. No desktop rendering or physical accessibility claim.
