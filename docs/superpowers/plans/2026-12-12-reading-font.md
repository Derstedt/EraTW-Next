# Frontend claim: CJK reading font preview and visible fallback

Base Draft #28 at 49d3503. No parallel UI ref changes; #29/#30 backend not modified. Only modern body text/choices and a sample in the existing appearance drawer. No packaged fonts, web downloads, legacy view changes, new file format or default save of custom fonts.
1. Real Godot test first: root keyboard selects Serif, startup warm/current point, hide/show and compact reflow preserve 23 px and actual selected body and choice fonts. A contrasting palette must not reset typography; cancel restores last-applied font; game request/receipt unchanged.
2. Add two session-only semantic choices (CJK Sans, CJK Serif) with OS family detection, one resource per available choice and explicit missing-family fallback. Display effective primary font or the engine default; glyph fallback remains normal. Headless test font discovery with empty-family fixture too.
3. Keep separate explicit Save default limited to features in existing schema; native whole-process fixtures, Python, exact-SHA workflow updates; no merge or claims about physical IME/screenshots.
