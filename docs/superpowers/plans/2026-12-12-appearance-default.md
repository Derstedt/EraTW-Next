# Frontend claim: persist an explicitly saved default palette

Based on 6f21412 in independent Draft #28. Same owner, no overlapping remote UI draft or #29 dependency. Scope: two existing presets and only the per-user frontend preference, no asset copies, cross-window messaging, custom editor, public schema or VM changes.
1. Add root-window tests that prove preview/cancel/apply-for-now do not write, explicit save writes, the next process reads it, and unknown settings bytes are preserved. Verify the current missing save control fails.
2. Read one small private versioned preference before constructing the theme. Add a separate Save default action, use a temporary sibling plus same-directory replace, and leave the window/document untouched on error. Keep current session-only Apply and Cancel/Esc.
3. Use isolated preference paths for all three actual Godot/MONO launches; keep existing fixture and input/viewport gates. Record remote Windows native failure separately (headless editor import timeout before smoke on 6f21412, no weakened gate). No automatic merge.
