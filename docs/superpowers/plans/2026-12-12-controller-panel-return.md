# Close reading overlays with the mapped controller cancel action

- Frontend Draft #28 on `6bd7469`. Check that controller Back (the configured cancel action if present, otherwise standard B for these panels only) closes History and cancels Appearance, with focus returned to the corresponding toolbar opener and no original VM input consumed.
- Reproduce with real Godot event routing in a native neutral ERB session. Keep keyboard Escape and IME handling, honor existing mapping (the neutral build contains no controller cancel binding), handle only when an overlay is open, and do not add general controller support or intercept the native screen.
- Run the five original native and repository gates. Label as synthetic controller events, not a plugged-in controller/device test.
