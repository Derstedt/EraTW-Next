"""OS file publication primitives; never emulate no-clobber with exists+replace.

Callers flush completed files first and retain recovery material after any
attempt to replace an existing file. Neither operation is a content CAS.
"""
from __future__ import annotations

import ctypes
import errno
import os
from pathlib import Path
import sys


def _linux_rename(source: Path, destination: Path, flags: int) -> None:
    libc = ctypes.CDLL(None, use_errno=True)
    rename = getattr(libc, "renameat2", None)
    if rename is None:
        raise OSError(errno.ENOSYS, "Atomic renameat2 is unavailable.")
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int,
                       ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(-100, os.fsencode(source), -100, os.fsencode(destination), flags) != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(destination))


def publish_new(source: Path, destination: Path) -> None:
    if os.name == "nt":
        os.rename(source, destination)
    elif sys.platform.startswith("linux"):
        _linux_rename(source, destination, 1)  # RENAME_NOREPLACE
    else:
        os.link(source, destination)
        source.unlink()


def _windows_path(path: Path) -> str:
    # Native APIs do not inherit Python's long-path handling. All callers use
    # absolute workspace paths; preserve an already extended path and UNC form.
    value = str(path.absolute())
    if value.startswith("\\\\?\\"):
        return value
    return "\\\\?\\UNC\\" + value[2:] if value.startswith("\\\\") else "\\\\?\\" + value


def replace_preserving(source: Path, destination: Path, previous: Path) -> Path:
    """Replace destination, retaining the ACTUAL displaced file's inode/name.

    All paths must be on the same volume. source/previous belong to a newly
    created private recovery directory. If the call raises, keep the directory:
    Windows documents failures that occur after moving the old destination.
    """
    if os.name == "nt":
        from ctypes import wintypes
        replace = ctypes.WinDLL("kernel32", use_last_error=True).ReplaceFileW
        replace.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR,
                            wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p]
        replace.restype = wintypes.BOOL
        # No IGNORE_ACL_ERRORS and no unsupported WRITE_THROUGH flag.
        if not replace(_windows_path(destination), _windows_path(source), _windows_path(previous), 0, None, None):
            raise ctypes.WinError(ctypes.get_last_error())
        return previous
    if sys.platform.startswith("linux"):
        _linux_rename(source, destination, 2)  # RENAME_EXCHANGE; source now holds the old file.
        return source
    raise OSError(errno.ENOSYS, "Retaining replacement requires a platform adapter.")
