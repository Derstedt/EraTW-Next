"""Complete unified previews anchored to validated byte edits, not fuzzy matching.

LF is the patch record separator; CR and other Unicode separators stay in the
payload. The source codec/BOM is not changed. This is a display diff, not an
encoding-converting write API. Whole-file replacements need not be minimal.
"""
from __future__ import annotations

from array import array
from bisect import bisect_right
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .document import Edit


def _line_boundaries(data: bytes, encoding: str, bom: int) -> array:
    newline = "\n".encode(encoding)
    width = 2 if encoding.startswith("utf-16") else 1
    result = array("Q", [bom])
    for match in re.finditer(re.escape(newline), data):
        if match.start() >= bom and (match.start() - bom) % width == 0:
            result.append(match.end())
    if result[-1] != len(data):
        result.append(len(data))
    return result


def _lines(text: str) -> list[str]:
    # str.splitlines also splits U+0085/U+2028, which are not patch records.
    parts = text.split("\n")
    return [part + "\n" for part in parts[:-1]] + ([parts[-1]] if parts[-1] else [])


def _range(start: int, count: int) -> str:
    return str(start + 1) if count == 1 else f"{start + (count != 0)},{count}"


def _emit(prefix: str, lines: list[str]) -> str:
    return "".join(prefix + line if line.endswith("\n") else
                   prefix + line + "\n\\ No newline at end of file\n" for line in lines)


def unified_preview(before: bytes, after: bytes, encoding: str, bom: int,
                    edits: list[Edit], context: int = 3) -> str:
    """Use exact unchanged spans as anchors; include every changed byte range.

    The caller must first validate edits using SourceDocument.edit. Memory is a
    packed line index plus the returned hunks, not two lists of all source lines.
    Repeated lines cannot create a quadratic SequenceMatcher search.
    """
    if before == after:
        return ""
    bounds = _line_boundaries(before, encoding, bom)
    count = len(bounds) - 1
    final_lf = before.endswith("\n".encode(encoding))
    groups: list[list[int]] = []
    delta = 0
    for edit in sorted(edits, key=lambda item: (item.start, item.end)):
        if edit.expected == edit.replacement:
            continue
        first = bisect_right(bounds, edit.start) - 1
        if edit.start == len(before) and count and not final_lf:
            first -= 1  # Appending to a non-terminated last line changes it.
        last = min(count, bisect_right(bounds, edit.end))
        low, high = max(0, first - context), min(count, last + context)
        before_delta = delta
        delta += len(edit.replacement.encode(encoding)) - (edit.end - edit.start)
        if groups and low <= groups[-1][1]:
            groups[-1][1] = max(groups[-1][1], high)
            groups[-1][3] = delta
        else:
            groups.append([low, high, before_delta, delta])

    output = ["--- before\n+++ after\n"]
    line_delta = 0
    for low, high, start_delta, end_delta in groups:
        a = _lines(before[bounds[low]:bounds[high]].decode(encoding))
        b = _lines(after[bounds[low] + start_delta:bounds[high] + end_delta].decode(encoding))
        b_low = low + line_delta
        line_delta += len(b) - len(a)
        prefix = 0
        while prefix < min(len(a), len(b)) and a[prefix] == b[prefix]:
            prefix += 1
        suffix = 0
        while suffix < min(len(a), len(b)) - prefix and a[-1 - suffix] == b[-1 - suffix]:
            suffix += 1
        if prefix == len(a) == len(b):
            continue
        trim_front = max(0, prefix - context)
        trim_back = max(0, suffix - context)
        a_end, b_end = len(a) - trim_back, len(b) - trim_back
        output.append(f"@@ -{_range(low + trim_front, a_end - trim_front)} "
                      f"+{_range(b_low + trim_front, b_end - trim_front)} @@\n")
        output.append(_emit(" ", a[trim_front:prefix]))
        output.append(_emit("-", a[prefix:len(a) - suffix]))
        output.append(_emit("+", b[prefix:len(b) - suffix]))
        output.append(_emit(" ", a[len(a) - suffix:a_end]))
    return "".join(output)
