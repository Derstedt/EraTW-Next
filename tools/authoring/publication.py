"""Publish a completed sibling file without overwriting an existing name.

Windows and Linux use rename rather than hard links. Other platforms retain the
previous link-based behavior; they are not part of the validated platform matrix.
Callers own staging-file cleanup and must flush content before publication.
"""
from __future__ import annotations

import ctypes
import errno
import os
from pathlib import Path
import sys


def publish_new(source: Path, destination: Path) -> None:
    if os.name == "nt":
        # Unlike POSIX rename(), Windows rename never replaces an existing name.
        os.rename(source, destination)
    elif sys.platform.startswith("linux"):
        libc = ctypes.CDLL(None, use_errno=True)
        rename = getattr(libc, "renameat2", None)
        if rename is None:
            raise OSError(errno.ENOSYS, "Atomic no-replace rename is unavailable.")
        rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int,
                           ctypes.c_char_p, ctypes.c_uint]
        rename.restype = ctypes.c_int
        # AT_FDCWD=-100; RENAME_NOREPLACE=1. Failure never falls back to replace().
        if rename(-100, os.fsencode(source), -100, os.fsencode(destination), 1) != 0:
            code = ctypes.get_errno()
            raise OSError(code, os.strerror(code), str(destination))
    else:
        os.link(source, destination)
        source.unlink()
