# Backdrop safe composition

- Claim: presentation only, Draft #28, base `505401c` exact checks green. No change to #31's extraction, mapping format, file loader, or original native surface.
- Cover is useful for near aspect ratios, but a 720×62 strip can discard most of a landscape or portrait. Use actual stage/texture sizes; when cover would retain less than 45% of the image, center the whole image on a palette matte. Keep regular cover where the crop is moderate.
- Test real horizontal and vertical local PNGs with pinned Godot and original neutral ERB on wide/short/wide, actual texture mode, unchanged caption/VM, no texture reload on resize, existing stale/missing fallback. No desktop screenshot claim.
- Keep fallback artwork when no usable local image. Avoid duplicate fallback art mixing with a fitted local image.
