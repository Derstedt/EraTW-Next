# Fit the appearance preview using the available width

- Independent frontend Draft #28 on `db85b67`. The short-window appearance comparison currently uses an arbitrary 660 px cutoff. Check whether the full controls, article sample, and representative choice can already fit at 640×420 with large text and dark theme.
- RED with the actual preview fixture: the fixed threshold hides the full card even where it can fit. Use the editor and preview minimum widths, panel padding, and group gap instead of a screen-size guess. If needed, keep an inline sample when the groups cannot fit, without touching settings persistence.
- Verify 640×420 and 720×420 remain readable; at greater height or smaller widths the card should not obstruct the current screen. Retain focus on reflow, cancel returns the original font and VM receipt, and all original smoke lanes continue.
