"""Classify non-executable ERB source material without producing any IR."""
from __future__ import annotations

from .symbols import _without_disabled


# File-level evidence, not a Unit state or a successful translation.
INERT_REASONS = frozenset({'blank', 'comments', 'disabled'})


def inert_reason(raw: bytes) -> str | None:
    """Return the strongest evidence present, or None if any line is uncertain."""
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        return None

    # EraStreamReader applies renames before testing comments or disabled state.
    # Without a rename table we cannot certify the resulting line boundaries.
    if '[[' in text or ';!;' in text or ';#;' in text:
        return None
    if any(not ch.isprintable() and ch not in '\r\n\t\u3000' for ch in text):
        return None

    # Match ReadLine exactly. Full-width indentation depends on SystemAllowFullSpace.
    lines = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    active = _without_disabled(lines)
    reason = 'disabled' if len(active) < len(lines) else 'blank'
    for line in active:
        content = line.lstrip(' \t')
        if not content:
            continue
        if not content.startswith(';'):
            return None
        if reason == 'blank':
            reason = 'comments'
    return reason
