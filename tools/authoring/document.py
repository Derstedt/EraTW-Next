"""Byte-preserving source edits. Offsets are byte offsets, NOT UTF-16 indices."""
from __future__ import annotations

import codecs
import difflib
import hashlib
from functools import cached_property
import re
from dataclasses import dataclass
from typing import Iterator


class AuthoringError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Edit:
    start: int
    end: int
    expected: str
    replacement: str


@dataclass(frozen=True)
class Proposal:
    before_revision: str
    after_revision: str
    data: bytes
    diff: str

    @property
    def changed(self) -> bool:
        return self.before_revision != self.after_revision


@dataclass(frozen=True)
class SourceDocument:
    data: bytes
    encoding: str
    bom_length: int
    text: str

    @classmethod
    def load(cls, data: bytes, encoding: str | None = None) -> "SourceDocument":
        markers = ((b"\xef\xbb\xbf", "utf-8"),
                   (b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be"))
        marker, detected = next(((m, e) for m, e in markers if data.startswith(m)), (b"", None))
        if data.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
            raise AuthoringError("encoding", "UTF-32 requires an explicit future codec adapter.")
        try:
            selected = codecs.lookup(encoding).name if encoding else detected or "utf-8"
        except LookupError as error:
            raise AuthoringError("encoding", "Unknown encoding.") from error
        allowed = {"utf-8", "utf-16-le", "utf-16-be", "cp932", "shift_jis", "gbk"}
        if selected not in allowed:
            raise AuthoringError("encoding", f"Explicitly supported codecs: {sorted(allowed)}.")
        if detected and selected != detected:
            raise AuthoringError("encoding", "Declared encoding conflicts with BOM.")
        try:
            text = data[len(marker):].decode(selected, errors="strict")
        except UnicodeError as error:
            raise AuthoringError("encoding", "Cannot decode losslessly; specify the actual codec.") from error
        return cls(data, selected, len(marker), text)

    @cached_property
    def revision(self) -> str:
        return hashlib.sha256(self.data).hexdigest()

    def edit(self, expected_revision: str, edits: list[Edit]) -> bytes:
        if expected_revision != self.revision:
            raise AuthoringError("conflict", "Source revision changed; regenerate the patch.")
        for edit in edits:
            if (type(edit.start) is not int or type(edit.end) is not int or
                    not isinstance(edit.expected, str) or not isinstance(edit.replacement, str)):
                raise AuthoringError("range", "Edits require integer byte offsets and string fragments.")
        if not edits:
            return self.data
        ordered = sorted(edits, key=lambda item: (item.start, item.end))
        cursor = self.bom_length
        previous_start: int | None = None
        parts = [self.data[:cursor]]
        for edit in ordered:
            if not (cursor <= edit.start <= edit.end <= len(self.data)) or edit.start == previous_start:
                raise AuthoringError("range", "Overlapping, ambiguous, BOM-overwriting or out-of-bounds edits.")
            try:
                # Decoding each untouched segment once proves both edit endpoints
                # are character boundaries without O(file_size * edit_count) rescans.
                self.data[cursor:edit.start].decode(self.encoding, errors="strict")
                old = self.data[edit.start:edit.end].decode(self.encoding, errors="strict")
                if old != edit.expected:
                    raise AuthoringError("conflict", "Expected text does not match the exact byte range.")
                new = (self.data[edit.start:edit.end] if old == edit.replacement else
                       edit.replacement.encode(self.encoding, errors="strict"))
            except UnicodeError as error:
                raise AuthoringError("encoding", "Split character or replacement not representable.") from error
            parts.extend((self.data[cursor:edit.start], new))
            cursor = edit.end
            previous_start = edit.start
        try:
            self.data[cursor:].decode(self.encoding, errors="strict")
        except UnicodeError as error:
            raise AuthoringError("encoding", "Edit endpoint splits a character.") from error
        parts.append(self.data[cursor:])
        return b"".join(parts)

    def propose(self, expected_revision: str, edits: list[Edit]) -> Proposal:
        result = self.edit(expected_revision, edits)
        if result == self.data:
            return Proposal(self.revision, self.revision, self.data, "")
        after = SourceDocument.load(result, self.encoding)
        difference = "".join(difflib.unified_diff(
            self.text.splitlines(keepends=True), after.text.splitlines(keepends=True),
            fromfile="before", tofile="after"))
        return Proposal(self.revision, after.revision, result, difference)

    def lines(self) -> Iterator[tuple[int, int, str]]:
        """Yield exact byte ranges, retaining CRLF/LF/CR and any BOM."""
        start = self.bom_length
        if self.encoding.startswith("utf-16"):
            little = self.encoding.endswith("le")
            cursor = start
            while cursor < len(self.data):
                unit = int.from_bytes(self.data[cursor:cursor + 2], "little" if little else "big")
                if unit in (10, 13):
                    end = cursor + 2
                    if unit == 13 and end + 2 <= len(self.data):
                        following = int.from_bytes(self.data[end:end + 2], "little" if little else "big")
                        if following == 10:
                            end += 2
                    yield start, end, self.data[start:end].decode(self.encoding)
                    start = cursor = end
                else:
                    cursor += 2
        else:
            # CR/LF bytes cannot be trail bytes in the supported multibyte codecs.
            for match in re.finditer(rb"\r\n|\r|\n", self.data[self.bom_length:]):
                end = self.bom_length + match.end()
                yield start, end, self.data[start:end].decode(self.encoding)
                start = end
        if start < len(self.data):
            yield start, len(self.data), self.data[start:].decode(self.encoding)

    def functions(self) -> list[dict]:
        """Lexical navigation only; not an ERB parser, reachability or grammar validator."""
        result: list[dict] = []
        occurrences: dict[str, int] = {}
        for line_number, (start, end, line) in enumerate(self.lines(), 1):
            match = re.match(r"^[ \t]*@([^\s(;]+)", line)
            if not match:
                continue
            name = match.group(1)
            occurrence = occurrences.get(name, 0)
            occurrences[name] = occurrence + 1
            if result:
                result[-1]["end"] = start
            result.append({"name": name, "occurrence": occurrence, "line": line_number,
                           "start": start, "end": len(self.data), "confidence": "lexical"})
        return result
