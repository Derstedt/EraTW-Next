# Distinguish reading tools from compatibility controls

- Independent frontend Draft #28 on `0e94bac`. The existing row puts Appearance after native/diagnostic controls, with equal weight. Keep Large text, History, and Appearance together as the first group. Keep both native controls and Diagnostics visible and directly reachable as a secondary group, without adding a menu or changing their behavior.
- Verify keyboard Tab order on the actual 720×420 window from “大字” through History, Appearance, both native buttons, Diagnostics, with the original waiting request unchanged. Verify expected group geometry, no clipped or overlapping controls, and existing end-to-end theme and native escapes before changing defaults.
- Use local visual hierarchy and the existing palette/focus roles, not contrast reduction or new assets. Test first, five original neutral Godot lanes and repository checks on green. Draft only; geometry is not a physical screenshot.
