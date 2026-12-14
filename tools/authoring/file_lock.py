"""One OS-owned lock per document; a dead process cannot leave it held.

Keep the zero-length lock file: unlinking it could split concurrent writers
between an old inode and a new one. These are cooperative workspace locks, not
locks on source documents or isolation against non-cooperating editors.
"""
from contextlib import contextmanager
import errno
import os
from pathlib import Path

from .document import AuthoringError


@contextmanager
def document_lock(path: Path):
    if path.is_symlink():
        raise AuthoringError("path", "Lock file is a symlink.")
    if path.is_dir():
        raise AuthoringError("legacy_lock", "Stop old author-service instances and confirm migration of this legacy directory lock.")
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        if os.name == "nt":
            import msvcrt
        else:
            import fcntl
        try:
            if os.name == "nt":
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            if error.errno in (errno.EACCES, errno.EAGAIN):
                raise AuthoringError("busy", "Another author-service operation holds this document.") from error
            raise
        try:
            yield
        finally:
            if os.name == "nt":
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)
