# Frontend claim: session-only accent editing and readable focus

Draft #28 independent UI branch at d55b461. Existing #26/#27 remote work remains separate; no backend or public schema.
- Add a routed Godot keyboard regression first: typed #RRGGBB changes a resolved accent role, incomplete text cannot be applied, and low-contrast selection keeps semantic text/focus readable while the swatch stays true. Cancel restores the previously applied value, reset goes back to the preset, and game receipt/session stay unchanged.
- Add one small swatch-and-hex row to the appearance drawer; preview only and never execute arbitrary theme files/code. Separate chosen color from effective text, focus and chrome colors. Keep the default preference format unchanged; custom accent is an explicit session-only slice.
- Require three Linux native original ERB scenarios and repo/Windows CI verification by exact commit. No claim of screenshot, physical IME or private assets. Publish checkpoint to existing Draft #28, unmerged.
