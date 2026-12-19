"""Single-file recovery receipts. Retain actual displaced files, never auto-rollback.

This protects versions displaced by our replacement, not against an arbitrary
process modifying directories or continually rewriting open files. It is not a
content CAS or a cross-file/power-loss transaction system.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import uuid

from .document import AuthoringError
from .publication import publish_new, replace_preserving

MATERIALS = ("candidate.bin", "previous.bin", "proposal.bin")


def digest_file(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _root(target: Path, *, create: bool = False) -> Path:
    path = target.parent
    for part in (".eratw-next", "recoveries"):
        path /= part
        if path.is_symlink():
            raise AuthoringError("path", "Recovery directory is a symlink.")
        if create:
            path.mkdir(exist_ok=True)
    return path


def _write(path: Path, data: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def _json(path: Path, data: dict) -> None:
    _write(path, json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8"))


def commit_preserving(target: Path, temporary: Path, *, document: str,
                      expected: str, proposed: bytes, encoding: str | None) -> dict:
    """The caller holds the document lock and has rechecked its revision.

    Once replacement is attempted, every staging file is retained, even on an
    exception. A Windows API failure can mean the target has already been moved.
    """
    recovery_id = uuid.uuid4().hex
    folder = _root(target, create=True) / recovery_id
    folder.mkdir(mode=0o700)
    revision = hashlib.sha256(proposed).hexdigest()
    details = {"recovery_id": recovery_id, "expected_revision": expected,
               "proposed_revision": revision, "publication": "unknown"}
    attempted = False
    try:
        # Independent copy: a later external rename must not erase our proposal.
        _write(folder / "proposal.bin", proposed)
        publish_new(temporary, folder / "candidate.bin")
        _json(folder / "intent.json", {"format": 1, "document": document,
              "expected_revision": expected, "proposed_revision": revision, "encoding": encoding})
        attempted = True
        previous = replace_preserving(folder / "candidate.bin", target, folder / "previous.bin")
        details["publication"] = "performed"
        displaced_revision = digest_file(previous)
        current_revision = digest_file(target)
        status = "committed" if (displaced_revision == expected and current_revision == revision) else "conflict_after_publish"
        result = {"status": status, "displaced": previous.name,
                  "observed_displaced_revision": displaced_revision,
                  "observed_current_revision": current_revision}
        _json(folder / "result.json", result)
    except (OSError, ValueError) as error:
        if attempted:
            raise AuthoringError("write_uncertain", "Inspect the recovery record before retrying; replacement may have occurred.",
                                 details=details) from error
        raise
    finally:
        if not attempted:
            shutil.rmtree(folder)
    if status != "committed":
        raise AuthoringError("conflict_after_publish", "A concurrent version was displaced or followed our write; both saved materials remain available.",
                             details={**details, **result})
    return {"recovery_id": recovery_id, "displaced_revision": displaced_revision}


def _record(target: Path, document: str, recovery_id: str) -> tuple[Path, dict]:
    if not isinstance(recovery_id, str) or not re.fullmatch(r"[0-9a-f]{32}", recovery_id):
        raise AuthoringError("recovery", "Recovery ID must be 32 lowercase hexadecimal characters.")
    folder = _root(target) / recovery_id
    if folder.is_symlink() or (folder / "intent.json").is_symlink():
        raise AuthoringError("path", "Recovery record is a symlink.")
    intent = json.loads((folder / "intent.json").read_text(encoding="utf-8"))
    if not isinstance(intent, dict) or not isinstance(intent.get("document"), str):
        raise AuthoringError("recovery_corrupt", "Recovery intent must identify a document.")
    stored = intent["document"]
    if os.name == "nt":
        stored, document = stored.casefold(), document.casefold()
    if intent.get("format") != 1:
        raise AuthoringError("recovery_corrupt", "Unknown recovery record format.")
    if stored != document:
        raise AuthoringError("recovery_document", "Recovery record belongs to another document.")
    return folder, intent


def material(target: Path, document: str, recovery_id: str, name: str,
             expected_revision: str) -> bytes:
    folder, _ = _record(target, document, recovery_id)
    if name not in MATERIALS:
        raise AuthoringError("recovery", "Select a named material from the recovery record.")
    path = folder / name
    if path.is_symlink():
        raise AuthoringError("path", "Recovery material is a symlink.")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected_revision:
        raise AuthoringError("conflict", "Recovery material changed; inspect its current revision again.")
    return data


def inspect_record(target: Path, document: str, recovery_id: str) -> dict:
    folder, intent = _record(target, document, recovery_id)
    result = {"status": "uncertain", "displaced": None}
    outcome = folder / "result.json"
    if outcome.is_symlink():
        raise AuthoringError("path", "Recovery result is a symlink.")
    if outcome.exists():
        try:
            result = json.loads(outcome.read_text(encoding="utf-8"))
            if not isinstance(result, dict):
                raise ValueError("Recovery result must be an object.")
        except (ValueError, UnicodeError) as error:
            result = {"status": "uncertain", "receipt_error": str(error), "displaced": None}
    materials = []
    for name in MATERIALS:
        path = folder / name
        if path.is_symlink():
            raise AuthoringError("path", "Recovery material is a symlink.")
        if path.is_file():
            materials.append({"name": name, "revision": digest_file(path), "bytes": path.stat().st_size})
    observed = result.get("observed_displaced_revision")
    current = next((item["revision"] for item in materials if item["name"] == result.get("displaced")), None)
    return {"recovery_id": recovery_id, **intent, **result, "materials": materials,
            "displaced_changed_since_receipt": observed is not None and observed != current}


def list_records(target: Path, document: str) -> dict:
    root = _root(target)
    records, errors = [], []
    if root.exists():
        for folder in sorted(root.iterdir()):
            try:
                record = inspect_record(target, document, folder.name)
                records.append(record)
            except AuthoringError as error:
                # Other documents can share this sibling directory. Do not hide
                # malformed/unsafe records or pretend the directory is empty.
                if error.code != "recovery_document":
                    errors.append({"recovery_id": folder.name, "error": str(error)})
            except (OSError, ValueError, UnicodeError) as error:
                errors.append({"recovery_id": folder.name, "error": str(error)})
    return {"records": records, "errors": errors, "retention": "explicit; no automatic deletion"}
