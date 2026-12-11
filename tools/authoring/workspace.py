"""Authorized local workspaces, conflict checks, backups and atomic publication.

All cooperating writers must use this service. A hash check followed by rename is
NOT a filesystem compare-and-swap against non-cooperating external editors.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import Iterator

from .document import AuthoringError, Edit, Proposal, SourceDocument
from .publication import publish_new
from . import recovery


class Workspace:
    def __init__(self, root: Path, *, writable: bool = False):
        self.root = root.resolve(strict=True)
        if not self.root.is_dir():
            raise AuthoringError("path", "Workspace root must be a directory.")
        self.writable = writable

    def path(self, relative: str) -> Path:
        if (not relative or "\\" in relative or re.match(r"^[A-Za-z]:", relative) or
                any(part in ("", ".", "..") for part in relative.split("/"))):
            raise AuthoringError("path", "Use a canonical relative path with forward slashes.")
        parts = PurePosixPath(relative).parts
        if PurePosixPath(relative).is_absolute() or any(part.casefold() == ".eratw-next" for part in parts):
            raise AuthoringError("path", "Absolute or internal paths are not documents.")
        path = self.root
        for part in parts:
            path /= part
            if path.is_symlink():
                raise AuthoringError("path", "Symlinks are not followed inside author workspaces.")
        if not path.resolve(strict=False).is_relative_to(self.root):
            raise AuthoringError("path", "Path escapes the workspace.")
        return path

    def read(self, relative: str, encoding: str | None = None) -> SourceDocument:
        path = self.path(relative)
        if not path.is_file():
            raise AuthoringError("missing", "Document does not exist.")
        return SourceDocument.load(path.read_bytes(), encoding)

    def _metadata(self) -> Path:
        path = self.root / ".eratw-next"
        if path.is_symlink():
            raise AuthoringError("path", "Metadata directory is a symlink.")
        path.mkdir(exist_ok=True)
        return path

    @staticmethod
    def _path_id(relative: str) -> str:
        key = relative.casefold() if os.name == "nt" else relative
        return hashlib.sha256(key.encode()).hexdigest()

    @contextlib.contextmanager
    def _lock(self, relative: str) -> Iterator[Path]:
        if not self.writable:
            raise AuthoringError("read_only", "Writing requires explicit author-workspace authorization.")
        metadata = self._metadata()
        lock = metadata / f"{self._path_id(relative)}.lock"
        try:
            lock.mkdir()
        except FileExistsError as error:
            raise AuthoringError("busy", "Document is locked; stale lock removal requires human confirmation.") from error
        try:
            (lock / "owner.json").write_text(json.dumps({"pid": os.getpid(), "document": relative}), encoding="utf-8")
            yield metadata
        finally:
            (lock / "owner.json").unlink(missing_ok=True)
            lock.rmdir()

    def _backup(self, metadata: Path, relative: str, data: bytes, revision: str) -> Path:
        backup_root = metadata / "backups"
        if backup_root.is_symlink():
            raise AuthoringError("path", "Backup root is a symlink.")
        backup_root.mkdir(exist_ok=True)
        folder = backup_root / self._path_id(relative)
        if folder.is_symlink():
            raise AuthoringError("path", "Backup folder is a symlink.")
        folder.mkdir(exist_ok=True)
        backup = folder / (revision + ".bin")
        if backup.is_symlink():
            raise AuthoringError("path", "Backup is a symlink.")
        if backup.exists():
            if hashlib.sha256(backup.read_bytes()).hexdigest() != revision:
                raise AuthoringError("backup_corrupt", "Existing backup does not match its revision.")
        else:
            temporary = self._write_temporary(folder, data)
            try:
                publish_new(temporary, backup)
            finally:
                temporary.unlink(missing_ok=True)
        return backup

    @staticmethod
    def _write_temporary(parent: Path, data: bytes) -> Path:
        fd, name = tempfile.mkstemp(prefix=".eratw-next-", suffix=".tmp", dir=parent)
        path = Path(name)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            return path
        except BaseException:
            path.unlink(missing_ok=True)
            raise

    def propose(self, relative: str, revision: str, edits: list[Edit],
                encoding: str | None = None) -> Proposal:
        return self.read(relative, encoding).propose(revision, edits)

    def apply(self, relative: str, revision: str, edits: list[Edit],
              encoding: str | None = None) -> dict:
        path = self.path(relative)
        with self._lock(relative) as metadata:
            original = self.read(relative, encoding)
            data = original.edit(revision, edits)
            return self._commit(relative, path, metadata, original.data, data, original.encoding)

    def _commit(self, relative: str, path: Path, metadata: Path,
                original: bytes, data: bytes, encoding: str | None) -> dict:
        original_revision = hashlib.sha256(original).hexdigest()
        if data == original:
            return {"changed": False, "revision": original_revision, "backup": None}
        if not (stat.S_IMODE(path.stat().st_mode) & 0o222):
            raise AuthoringError("read_only", "The target document is marked read-only.")
        if path.stat().st_nlink > 1:
            raise AuthoringError("path", "Hard-linked documents cannot be mutated as workspace files.")
        backup = self._backup(metadata, relative, original, original_revision)
        temporary = self._write_temporary(path.parent, data)
        try:
            os.chmod(temporary, stat.S_IMODE(path.stat().st_mode))
            # Trusted local workspace, not a sandbox against a hostile local process.
            checked = self.path(relative)
            if hashlib.sha256(checked.read_bytes()).hexdigest() != original_revision:
                raise AuthoringError("conflict", "Document changed while preparing the write.")
            retained = recovery.commit_preserving(
                checked, temporary, document=relative, expected=original_revision,
                proposed=data, encoding=encoding)
        finally:
            temporary.unlink(missing_ok=True)
        durable = False
        warning = None
        if os.name == "posix":
            try:
                fd = os.open(path.parent, os.O_RDONLY)
                try:
                    os.fsync(fd)
                    durable = True
                finally:
                    os.close(fd)
            except OSError as error:
                warning = f"Rename completed, but directory fsync failed: {error}"
        else:
            warning = "Atomic replacement completed; directory durability is platform-dependent."
        return {"changed": True, "revision": hashlib.sha256(data).hexdigest(),
                "backup": backup.relative_to(self.root).as_posix(),
                "directory_fsynced": durable, "warning": warning, **retained}

    def restore(self, relative: str, expected_revision: str, backup_revision: str,
                encoding: str | None = None) -> dict:
        if not re.fullmatch(r"[0-9a-f]{64}", backup_revision):
            raise AuthoringError("revision", "Backup revision must be a SHA256 digest.")
        path = self.path(relative)
        with self._lock(relative) as metadata:
            original = self.read(relative, encoding)
            if original.revision != expected_revision:
                raise AuthoringError("conflict", "Current document changed before restore.")
            backup = metadata / "backups" / self._path_id(relative) / (backup_revision + ".bin")
            for ancestor in [backup.parent.parent, backup.parent, backup]:
                if ancestor.is_symlink():
                    raise AuthoringError("path", "Backup path contains a symlink.")
            if not backup.is_file():
                raise AuthoringError("missing", "Backup not found.")
            data = backup.read_bytes()
            if hashlib.sha256(data).hexdigest() != backup_revision:
                raise AuthoringError("backup_corrupt", "Backup digest mismatch.")
            SourceDocument.load(data, encoding)
            return self._commit(relative, path, metadata, original.data, data, original.encoding)

    def recoveries(self, relative: str) -> dict:
        return recovery.list_records(self.path(relative), relative)

    def read_recovery(self, relative: str, recovery_id: str, name: str,
                      revision: str, encoding: str | None = None) -> dict:
        import base64
        data = recovery.material(self.path(relative), relative, recovery_id, name, revision)
        result = {"revision": revision, "bytes": len(data),
                  "base64": base64.b64encode(data).decode("ascii")}
        try:
            doc = SourceDocument.load(data, encoding)
            result.update(text=doc.text, encoding=doc.encoding)
        except AuthoringError as error:
            result.update(text=None, encoding_error=str(error))
        return result

    def recover(self, relative: str, expected_revision: str, recovery_id: str,
                name: str, material_revision: str, encoding: str | None = None) -> dict:
        path = self.path(relative)
        with self._lock(relative) as metadata:
            data = recovery.material(path, relative, recovery_id, name, material_revision)
            # Recovery restores exact reviewed bytes, including an external
            # encoding the text editor cannot decode. It does not transcode.
            if expected_revision == "missing":
                temporary = self._write_temporary(path.parent, data)
                try:
                    publish_new(temporary, path)
                except FileExistsError as error:
                    raise AuthoringError("conflict", "Another writer recreated the document.") from error
                finally:
                    temporary.unlink(missing_ok=True)
                return {"changed": True, "revision": material_revision, "backup": None,
                        "recovered_from": recovery_id, "warning": "Recreated only an absent path; original recovery materials retained."}
            original = path.read_bytes()
            if hashlib.sha256(original).hexdigest() != expected_revision:
                raise AuthoringError("conflict", "Current document changed before recovery.")
            return self._commit(relative, path, metadata, original, data, encoding)

    def index(self, encoding: str | None = None) -> dict:
        files, errors = [], []
        for folder, dirs, names in os.walk(self.root, followlinks=False):
            dirs[:] = sorted(d for d in dirs if d.casefold() not in {".eratw-next", ".git"} and
                             not (Path(folder) / d).is_symlink())
            for name in sorted(names):
                if Path(name).suffix.lower() not in {".erb", ".erh"}:
                    continue
                relative = (Path(folder) / name).relative_to(self.root).as_posix()
                try:
                    document = self.read(relative, encoding)
                    files.append({"path": relative, "revision": document.revision,
                                  "encoding": document.encoding, "functions": document.functions()})
                except (OSError, AuthoringError) as error:
                    errors.append({"path": relative, "error": str(error)})
        return {"files": files, "errors": errors, "validation": "lexical-only"}

    def export(self, entries: dict[str, str], destination: Path, *, author: str,
               license_id: str, baseline: str) -> dict:
        if not entries or not all((author.strip(), license_id.strip(), baseline.strip())):
            raise AuthoringError("manifest", "Explicit files, author, license and baseline are required.")
        casefolded: set[str] = set()
        for relative, revision in sorted(entries.items()):
            if relative.casefold() == "manifest.json" or relative.casefold() in casefolded:
                raise AuthoringError("manifest", "Duplicate/case-colliding/reserved archive member.")
            casefolded.add(relative.casefold())
            self.path(relative)
            if not re.fullmatch(r"[0-9a-f]{64}", revision):
                raise AuthoringError("revision", "Export revisions must be SHA256 digests.")
        manifest = {"format": "eratw-next-authoring-draft", "author": author, "license": license_id,
                    "baseline": baseline, "files": entries}
        destination = destination.absolute()
        if destination.exists() or destination.is_symlink():
            raise AuthoringError("exists", "Export never overwrites existing files.")
        fd, name = tempfile.mkstemp(prefix=".eratw-export-", suffix=".tmp", dir=destination.parent)
        os.close(fd)
        temporary = Path(name)
        try:
            with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as archive:
                for relative, revision in sorted(entries.items()):
                    info = zipfile.ZipInfo(relative, date_time=(1980, 1, 1, 0, 0, 0))
                    info.compress_type = zipfile.ZIP_DEFLATED
                    info.external_attr = 0o100644 << 16
                    digest = hashlib.sha256()
                    with self.path(relative).open("rb") as source, archive.open(info, "w", force_zip64=True) as target:
                        while block := source.read(1024 * 1024):
                            digest.update(block)
                            target.write(block)
                    if digest.hexdigest() != revision:
                        raise AuthoringError("conflict", f"Export revision mismatch: {relative}")
                info = zipfile.ZipInfo("manifest.json", date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                archive.writestr(info, json.dumps(manifest, ensure_ascii=False, sort_keys=True).encode())
            # Windows _commit requires a writable descriptor. This is our own
            # complete temporary archive, not the read-only source document.
            with temporary.open("r+b") as stream:
                os.fsync(stream.fileno())
            try:
                publish_new(temporary, destination)
            except FileExistsError as error:
                raise AuthoringError("exists", "Export destination appeared during publication.") from error
        finally:
            temporary.unlink(missing_ok=True)
        with destination.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        return {"path": str(destination), "sha256": digest}
