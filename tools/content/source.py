"""Read an ERA active tree without extracting or executing its contents."""
from __future__ import annotations
import hashlib
import os
import stat
import zipfile
from pathlib import Path
from tools.authoring.document import AuthoringError
from tools.authoring.workspace import Workspace


def canonical(value: str) -> str:
    if (not isinstance(value, str) or not value or "\\" in value or ":" in value
            or "\x00" in value or value.startswith("/") or any(p in {"", ".", ".."} for p in value.split("/"))):
        raise AuthoringError("path", "Expected a canonical bundle-relative path.")
    return value


def active(path: str) -> bool:
    first = path.split("/", 1)[0].casefold()
    return first in {"erb", "csv", "resources", "lang"} or path.casefold() in {
        "emuera.config", "lazyloading.cfg"}


class Bundle:
    def __init__(self, location: Path):
        self.location = location.resolve(strict=True)
        self.archive = None
        self.workspace = None
        if self.location.is_dir():
            self.workspace = Workspace(self.location)
            members = []
            # Never publish an unreadable subtree as a set of deletions.
            def fail_scan(error):
                raise error

            for folder, dirs, files in os.walk(self.location, onerror=fail_scan, followlinks=False):
                dirs[:] = sorted(d for d in dirs if d not in {".git", ".eratw-next"}
                                 and (Path(folder) != self.location or d.casefold() in {"erb", "csv", "resources", "lang"}))
                for name in [*dirs, *files]:
                    if (Path(folder) / name).is_symlink():
                        raise AuthoringError("path", "Bundle contains a symlink.")
                members.extend((Path(folder) / f).relative_to(self.location).as_posix() for f in files)
            self.entries = {canonical(p): p for p in members if active(p)}
        else:
            self.archive = zipfile.ZipFile(self.location)
            try:
                members = {}
                for item in self.archive.infolist():
                    # Validate the archive spelling, before ZipInfo sanitizes NULs
                    # or Windows separators into a different apparent member.
                    name = canonical(item.orig_filename.rstrip("/"))
                    if stat.S_ISLNK(item.external_attr >> 16):
                        raise AuthoringError("path", "ZIP contains a symbolic link.")
                    if not item.is_dir():
                        if name in members:
                            raise AuthoringError("duplicate", "ZIP contains duplicate member names.")
                        members[name] = item
                roots = set()
                for name in members:
                    parts = name.split("/")
                    for pos, part in enumerate(parts[:-1]):
                        if part.casefold() == "erb":
                            roots.add("/".join(parts[:pos]) + ("/" if pos else ""))
                roots = [p for p in roots if any(n.casefold().startswith((p + "CSV/").casefold())
                                                   for n in members)]
                if not roots:
                    raise AuthoringError("layout", "No ERA root with ERB and CSV.")
                depth = min(p.count("/") for p in roots)
                roots = [p for p in roots if p.count("/") == depth]
                if len(roots) != 1:
                    raise AuthoringError("layout", "Multiple game roots; select an extracted game root.")
                prefix = roots[0]
                self.entries = {n[len(prefix):]: i for n, i in members.items()
                                if n.startswith(prefix) and active(n[len(prefix):])}
            except BaseException:
                self.archive.close()
                raise
        if not any(n.casefold().startswith("erb/") for n in self.entries) or not any(
                n.casefold().startswith("csv/") for n in self.entries):
            self.close()
            raise AuthoringError("layout", "Select the active game root, not a historical patch directory.")
        self.names = sorted(self.entries)
        self.folded: dict[str, list[str]] = {}
        for name in self.names:
            self.folded.setdefault(name.casefold(), []).append(name)

    def open(self, relative: str):
        canonical(relative)
        if relative not in self.entries:
            raise AuthoringError("missing", "File is not in this active bundle.")
        if self.archive:
            return self.archive.open(self.entries[relative])  # ZipFile checks the member CRC.
        return self.workspace.path(relative).open("rb")

    def read(self, relative: str) -> bytes:
        try:
            with self.open(relative) as stream:
                return stream.read()
        except (zipfile.BadZipFile, EOFError) as exc:
            raise AuthoringError("archive", "Member could not be read with its ZIP CRC intact.") from exc

    def resolve(self, relative: str) -> dict:
        try:
            canonical(relative)
        except AuthoringError:
            return {"status": "unsafe_path", "path": relative, "candidates": []}
        if relative in self.entries:
            if self.workspace and not self.workspace.path(relative).is_file():
                return {"status": "missing_now", "path": relative, "candidates": []}
            return {"status": "exact", "path": relative, "candidates": [relative]}
        candidates = self.folded.get(relative.casefold(), [])
        return {"status": ("case_mismatch" if len(candidates) == 1 else
                           "case_ambiguous" if candidates else "missing"),
                "path": relative, "candidates": candidates}

    def close(self):
        if self.archive:
            self.archive.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def source_hash(location: Path) -> str | None:
    if not location.is_file():
        return None
    with location.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()
