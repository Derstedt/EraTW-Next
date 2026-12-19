"""Read ordinary Godot PCK v2/v3/v4 members, including an executable footer.

No executable, script, encrypted member or delta patch is loaded. Format reference:
Godot core/io/file_access_pack.cpp (MIT); this is an independent data reader.
"""
from __future__ import annotations
import hashlib
import os
import struct
from pathlib import Path
from tools.authoring.document import AuthoringError
from .source import canonical


class Pck:
    def __init__(self, path: Path):
        self.location = path.resolve(strict=True)
        self.stream = self.location.open("rb")
        try:
            self.end = os.fstat(self.stream.fileno()).st_size
            self.start = 0
            if self._read(4) != b"GDPC":
                if self.end < 12:
                    raise AuthoringError("pck", "No PCK header or executable footer.")
                self.stream.seek(self.end - 12)
                size, magic = self._unpack("<Q4s")
                self.start = self.end - 12 - size
                self.end -= 12
                if magic != b"GDPC" or self.start < 0:
                    raise AuthoringError("pck", "Invalid PCK footer.")
                self.stream.seek(self.start)
                if self._read(4) != b"GDPC":
                    raise AuthoringError("pck", "Footer does not point to a PCK.")
            self.version, major, minor, patch, flags, base = self._unpack("<5IQ")
            self.engine = [major, minor, patch]
            if self.version not in (2, 3, 4) or flags & ~2:
                raise AuthoringError("pck", "Unsupported/encrypted/sparse PCK; no members were guessed.")
            base += self.start if self.version >= 3 or flags & 2 else 0
            if self.version >= 3:
                directory = self.start + self._unpack("<Q")[0]
                if not self.start + 40 <= directory <= self.end - 4:
                    raise AuthoringError("pck", "Directory is outside the PCK.")
                self.stream.seek(directory)
            else:
                self._read(64)
            count = self._unpack("<I")[0]
            if count > (self.end - self.stream.tell()) // 40:
                raise AuthoringError("pck", "Impossible directory member count.")
            self.entries = {}
            for _ in range(count):
                length = self._unpack("<I")[0]
                name = self._read(length).rstrip(b"\0").decode("utf-8")
                name = canonical(name.removeprefix("res://"))
                offset, size, digest, member_flags = self._unpack("<QQ16sI")
                offset += base
                if name in self.entries or offset < self.start or offset + size > self.end:
                    raise AuthoringError("pck", "Duplicated member or member outside the PCK.")
                # Preserve unsupported flags so unrelated ordinary assets remain readable.
                self.entries[name] = (offset, size, digest, member_flags)
            self.names = sorted(self.entries)
        except BaseException:
            self.close()
            raise

    def _read(self, count: int) -> bytes:
        if count < 0 or count > self.end - self.stream.tell():
            raise AuthoringError("pck", "Truncated PCK structure.")
        data = self.stream.read(count)
        if len(data) != count:
            raise AuthoringError("pck", "PCK changed or was truncated while reading.")
        return data

    def _unpack(self, fmt: str):
        return struct.unpack(fmt, self._read(struct.calcsize(fmt)))

    def read(self, path: str) -> bytes:
        canonical(path)
        if path not in self.entries:
            raise AuthoringError("missing", "PCK member not found.")
        offset, size, digest, flags = self.entries[path]
        if flags:
            raise AuthoringError("pck", "Encrypted/removal/delta member requires its native loader.")
        self.stream.seek(offset)
        data = self._read(size)
        if hashlib.md5(data, usedforsecurity=False).digest() != digest:
            raise AuthoringError("conflict", "PCK member MD5 does not match its directory.")
        return data

    def close(self):
        self.stream.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
