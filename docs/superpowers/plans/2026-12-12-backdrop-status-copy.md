# Clear player-facing background state

- Independent frontend Draft #28 on `ca5e19b`. Shorten the status pill so it reads as part of the game rather than a diagnostic log. Distinguish default art (not mapped yet) from loading and a real load failure. Retain the detailed reason in tooltip and accessibility metadata; do not expose paths or change loading.
- First test the live 640×420 unmapped state: keep a short, fully visible label below 100 px, actual panoramic fallback, stable title and original pending VM, detailed “未配置” reason available outside the pill.
- Verify no stale image wins and missing PNG still reports a distinct failure with full reason. Keep mapped art clear of any fallback badge. Verify original Godot/ERB lanes and repository checks; no screen-reader or handheld claim.
