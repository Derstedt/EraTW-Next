"""04-K06: inspect Workspace.export ZIPs; opt-in, disposable local experiments.

Not an installer, public manifest schema, ERB runner or save migrator. The draft's
baseline is an opaque declaration, not a verified game fingerprint. Default
inspection does not create locks, receipts or directories. Optional --context is
local experiment evidence, NOT an extension of the exported manifest. Its JSON
contains package_sha256, expected_revision (null for create), candidate and peers.
Each candidate/peer declares id, version, requires (id -> exact version label) and
conflicts (IDs); peers also give archive (relative to context) and package_sha256.
Empty requires/conflicts/peers must be explicit. No semantic version ordering or
installed-game facts are inferred. Preview returns context_sha256; writes require
--expected-context with that digest. Context-created labs cannot omit this check
on later upgrade/rollback. Legacy labs retain their original isolated-only path.
Mutation only targets
new tempfile-created labs and reuses the existing author publication/recovery
service. Use python -B to suppress the interpreter's own bytecode cache writes.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
import unicodedata
import uuid
import zipfile
import zlib

from .document import AuthoringError, Edit
from .file_lock import document_lock
from .publication import publish_new
from .workspace import Workspace
from tools.content.source import canonical

FORMAT = "eratw-next-authoring-draft"
FIELDS = {"format", "baseline", "author", "license", "files"}
# Deliberately a bounded small-work prototype, not a replacement for ZIP64 export.
MAX_BYTES = 64 * 1024 * 1024  # Each of archive bytes and total expanded bytes.
MAX_MANIFEST = 1024 * 1024
MAX_MEMBERS = 2049  # Up to 2048 payload files plus manifest.json.
PREFIX = "eratw-pro04-"
MARKER = ".pro04-lab.json"
PURPOSE = "04-K06-disposable-experiment"
SELECTION = "selection.json"
WORK_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,127}\Z")
MAX_PEERS = 16
HEX = re.compile(r"[0-9a-f]{64}\Z")
DEVICE = re.compile(r"(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\..*)?\Z", re.I)
UNKNOWN = {
    "dependencies": "unknown: not expressed by the current draft",
    "source_authorization": "unknown: author/license are declarations, not rights evidence",
    "save_compatibility": "unknown: no save contract or save test",
    "work_identity": "unknown: no stable work ID or semantic version in this draft",
    "runtime_compatibility": "unknown: no ERB or player execution",
}


def _error(code: str, message: str) -> None:
    raise AuthoringError(code, message)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _is_digest(value: object) -> bool:
    return isinstance(value, str) and HEX.fullmatch(value) is not None


def _no_links(path: Path) -> None:
    # The lab is trusted local storage, NOT isolation from a hostile local user.
    for item in (path.absolute(), *path.absolute().parents):
        mode = item.lstat()
        if stat.S_ISLNK(mode.st_mode) or getattr(mode, "st_file_attributes", 0) & 0x400:
            _error("path", "Symlinks and Windows reparse points are not accepted.")


def _read_file(path: Path, limit: int) -> bytes:
    _no_links(path)
    info = path.stat()
    if not stat.S_ISREG(info.st_mode):
        _error("path", "A regular file is required.")
    if info.st_size > limit:
        _error("budget", "Input exceeds the documented local prototype byte budget.")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        _error("budget", "Input grew beyond the local prototype byte budget.")
    return data


def _unique(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            _error("manifest", "Duplicate JSON keys are not accepted.")
        result[key] = value
    return result


def _json(data: bytes) -> object:
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, UnicodeError, RecursionError) as error:
        raise AuthoringError("manifest", "Expected a bounded UTF-8 JSON document.") from error


def _names(names: list[str]) -> None:
    seen: dict[str, str] = {}
    files = set(names)
    if len(files) != len(names):
        _error("conflict", "Duplicate ZIP members are not accepted.")
    for name in names:
        canonical(name)  # Existing bundle spelling rule; never normalize a name into acceptance.
        try:
            name.encode("utf-8", errors="strict")
        except UnicodeError as error:
            raise AuthoringError("path", "Archive paths must contain valid Unicode scalar values.") from error
        parts = name.split("/")
        for index, part in enumerate(parts, 1):
            if (part.casefold() in {".eratw-next", ".git"} or part.endswith((" ", "."))
                    or DEVICE.fullmatch(part) or any(ord(c) < 32 or c in '<>"|?*' for c in part)):
                _error("path", "Internal or nonportable archive path component.")
            prefix = "/".join(parts[:index])
            key = unicodedata.normalize("NFC", prefix).casefold()
            if key in seen and seen[key] != prefix:
                _error("conflict", "Case/Unicode aliases collide, including directory components.")
            seen[key] = prefix
            if index < len(parts) and prefix in files:
                _error("conflict", "A file is also used as a directory.")


@dataclass(frozen=True)
class Draft:
    archive: bytes
    sha256: str
    manifest: dict
    members: dict[str, bytes]  # Includes the original, unmodified manifest bytes.


def load_package(path: Path) -> Draft:
    """Read and verify every member; no extraction, script execution or writes."""
    raw = _read_file(Path(path), MAX_BYTES)
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            infos = archive.infolist()
            if not infos or len(infos) > MAX_MEMBERS:
                _error("budget", "Empty ZIP or too many members for this prototype.")
            _names([item.orig_filename for item in infos])
            for item in infos:
                kind = stat.S_IFMT(item.external_attr >> 16)
                if (item.orig_filename != item.filename or item.is_dir()
                        or kind not in (0, stat.S_IFREG) or item.external_attr & 0x10
                        or item.flag_bits & 1
                        or item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                    _error("archive", "Only unencrypted regular stored/deflated draft members are accepted.")
            if sum(item.file_size for item in infos) > MAX_BYTES:
                _error("budget", "Expanded package exceeds the local prototype byte budget.")
            by_name = {item.filename: item for item in infos}
            if "manifest.json" not in by_name:
                _error("manifest", "The root manifest.json is missing.")
            if by_name["manifest.json"].file_size > MAX_MANIFEST:
                _error("budget", "Manifest exceeds the local prototype byte budget.")
            manifest_raw = archive.read(by_name["manifest.json"])
            manifest = _json(manifest_raw)
            if not isinstance(manifest, dict) or set(manifest) != FIELDS or manifest.get("format") != FORMAT:
                _error("manifest", "Only the current Workspace.export draft fields/format are supported.")
            if not all(isinstance(manifest[k], str) and manifest[k].strip()
                       for k in ("author", "license", "baseline")):
                _error("manifest", "Explicit author, license and baseline strings are required.")
            files = manifest["files"]
            if not isinstance(files, dict) or not files or not all(_is_digest(v) for v in files.values()):
                _error("manifest", "files must be a nonempty path-to-SHA256 mapping.")
            _names(["manifest.json", *files])
            if set(by_name) != {"manifest.json", *files}:
                _error("incomplete", "ZIP membership differs from the entire declared file set.")
            members = {"manifest.json": manifest_raw}
            for name, revision in files.items():
                data = archive.read(by_name[name])  # ZIP CRC checked, with a prebounded total size.
                if len(data) != by_name[name].file_size or _sha(data) != revision:
                    _error("digest", "A declared file revision does not match the actual bytes.")
                members[name] = data
    except (zipfile.BadZipFile, EOFError, RuntimeError, NotImplementedError, UnicodeError, zlib.error) as error:
        raise AuthoringError("archive", "ZIP names or payload cannot be read completely with their encoding and CRC intact.") from error
    return Draft(raw, _sha(raw), manifest, members)


def _baseline(value: str) -> None:
    if not isinstance(value, str) or not value.strip():
        _error("baseline", "Supply an explicit expected baseline; it is never inferred from the pack.")


def _preview(pack: Draft, baseline: str, current: Draft | None = None) -> dict:
    _baseline(baseline)
    reasons = []
    if pack.manifest["baseline"] != baseline:
        reasons.append("candidate baseline declaration differs from the explicit expected baseline")
    if current is not None and current.manifest["baseline"] != baseline:
        reasons.append("current package baseline declaration differs from the explicit expected baseline")
    before = current.manifest["files"] if current else {}
    after = pack.manifest["files"]
    changes = {key: [] for key in ("added", "removed", "modified", "unchanged")}
    for name in sorted(set(before) | set(after)):
        category = ("added" if name not in before else "removed" if name not in after
                    else "unchanged" if before[name] == after[name] else "modified")
        changes[category].append({"path": name, "before": before.get(name), "after": after.get(name)})
    metadata = {key: {"before": current.manifest[key] if current else None, "after": pack.manifest[key]}
                for key in ("author", "license", "baseline")
                if current is None or current.manifest[key] != pack.manifest[key]}
    return {"scope": PURPOSE, "mode": "preview", "write_performed": False,
            "package_sha256": pack.sha256, "current_package_sha256": current.sha256 if current else None,
            "applicable_to_experiment": not reasons,
            "reasons": reasons or ["all members verified; exact baseline declaration match; isolated experiment only"],
            "declarations": {key: pack.manifest[key] for key in ("format", "author", "license", "baseline")},
            "changes": changes, "metadata_changes": metadata, "unknown": dict(UNKNOWN),
            "archive_bytes": len(pack.archive), "expanded_bytes": sum(map(len, pack.members.values())),
            "notice": "No work identity, rights, dependency resolution, gameplay or save compatibility is certified."}



def _lab_work(root: Path) -> str | None:
    return _json(_read_file(root / MARKER, 16384)).get("work_id")


def _context_review(pack: Draft, baseline: str, current: Draft | None, revision: str | None,
                    work_id: str | None, context: Path | None) -> dict:
    """Check explicit local claims against immutable archive snapshots; no writes.

    Even 'satisfied' means only this caller-supplied experiment. Author identity,
    rights and actual game dependencies remain unknown in the exported draft.
    """
    report = {"status": "unknown", "eligible": False, "context_sha256": None,
              "package_sha256": pack.sha256, "expected_revision": revision,
              "current_package_sha256": current.sha256 if current else None, "checked_packages": [],
              "candidate": None, "same_work_replacement": False, "diagnostics": [],
              "basis": "explicit local claims + verified archive bytes; not a real installation"}

    def note(code, **details):
        report["diagnostics"].append({"code": code, **details})

    if context is None:
        note("context_unknown", package_sha256=pack.sha256,
             message="Dependencies, work identity and other selected packages need explicit review.")
        return report
    context = Path(context)
    raw = _read_file(context, MAX_MANIFEST)
    report["context_sha256"] = _sha(raw)
    evidence = _json(raw)
    fields = {"package_sha256", "expected_revision", "candidate", "peers"}
    if not isinstance(evidence, dict) or set(evidence) - fields:
        _error("context", "Only local package/revision/candidate/peers context fields are accepted.")
    if set(evidence) != fields:
        note("facts_unknown", fields=sorted(fields - set(evidence)), package_sha256=pack.sha256)
        return report
    if evidence["package_sha256"] != pack.sha256:
        note("package_changed", package_sha256=pack.sha256, expected=evidence["package_sha256"])
    if evidence["expected_revision"] != revision:
        note("selection_changed", expected=evidence["expected_revision"], actual=revision)
    if current is not None and work_id is None:
        note("current_identity_unknown", package_sha256=current.sha256,
             message="Use a new context-created lab; old draft/--against carries no work identity.")

    def claim(value, digest):
        required = {"id", "version", "requires", "conflicts"}
        if not isinstance(value, dict):
            _error("context", "A package claim must be an object.")
        if set(value) != required:
            if set(value) - required:
                _error("context", "Unknown package claim fields are not accepted.")
            note("facts_unknown", package_sha256=digest, fields=sorted(required - set(value)))
            return None
        if (not isinstance(value["id"], str) or not WORK_ID.fullmatch(value["id"])
                or not isinstance(value["version"], str) or not value["version"].strip()
                or len(value["version"]) > 128
                or not isinstance(value["requires"], dict)
                or not all(isinstance(k, str) and WORK_ID.fullmatch(k) and isinstance(v, str)
                           and v.strip() and len(v) <= 128 for k, v in value["requires"].items())
                or not isinstance(value["conflicts"], list)
                or not all(isinstance(k, str) and WORK_ID.fullmatch(k) for k in value["conflicts"])
                or len(set(value["conflicts"])) != len(value["conflicts"])):
            _error("context", "Invalid explicit work ID, exact version, dependency or conflict claim.")
        return {**value, "package_sha256": digest}

    candidate = claim(evidence["candidate"], pack.sha256)
    report["candidate"] = candidate
    if candidate is not None and work_id is not None:
        report["same_work_replacement"] = candidate["id"] == work_id
        if candidate["id"] != work_id:
            note("different_work", package_sha256=pack.sha256, package_id=candidate["id"],
                 expected=work_id, message="This lab replaces versions of one explicitly named work only.")
    peers = evidence["peers"]
    if not isinstance(peers, list) or len(peers) > MAX_PEERS:
        _error("context", "Supply an explicit peers list of at most 16 local archives.")
    participants = [(candidate, pack)] if candidate is not None else []
    expanded = sum(map(len, pack.members.values()))
    for peer in peers:
        peer_fields = {"archive", "package_sha256", "id", "version", "requires", "conflicts"}
        if not isinstance(peer, dict) or set(peer) - peer_fields:
            _error("context", "A peer must be an object with only the six documented local fields.")
        if set(peer) != peer_fields:
            note("facts_unknown", package_id=peer.get("id"), package_sha256=peer.get("package_sha256"),
                 fields=sorted(peer_fields - set(peer)))
            continue
        if not isinstance(peer["archive"], str) or not peer["archive"] or not _is_digest(peer["package_sha256"]):
            _error("context", "A peer must name a local archive and its reviewed SHA256.")
        _names([peer["archive"]])  # Relative, portable local reference; no traversal, NUL or surrogate.
        metadata = claim({k: peer[k] for k in ("id", "version", "requires", "conflicts")}, peer["package_sha256"])
        try:
            other = load_package(context.parent / peer["archive"])
        except (OSError, AuthoringError) as error:
            note("peer_unavailable", package_id=peer["id"], package_sha256=peer["package_sha256"],
                 cause=getattr(error, "code", "io"))
            continue
        if other.sha256 != peer["package_sha256"]:
            note("peer_changed", package_id=peer["id"], package_sha256=peer["package_sha256"], actual=other.sha256)
            continue
        expanded += sum(map(len, other.members.values()))
        if expanded > MAX_BYTES:
            _error("budget", "Context's combined expanded archives exceed the 64 MiB experiment budget.")
        if other.manifest["baseline"] != baseline:
            note("peer_baseline", package_id=peer["id"], package_sha256=other.sha256,
                 expected=baseline, actual=other.manifest["baseline"])
        if metadata is not None:
            participants.append((metadata, other))
    report["checked_packages"] = [
        {"id": item["id"], "version": item["version"], "package_sha256": member.sha256,
         "files": member.manifest["files"]} for item, member in participants]
    by_id, seen_archives = {}, set()
    for metadata, _ in participants:
        identity = metadata["id"]
        if metadata["package_sha256"] in seen_archives:
            note("duplicate_archive", package_id=identity, package_sha256=metadata["package_sha256"])
        seen_archives.add(metadata["package_sha256"])
        if identity in by_id:
            note("duplicate_work", package_id=identity, package_sha256=metadata["package_sha256"],
                 other_package_sha256=by_id[identity]["package_sha256"])
        by_id[identity] = metadata
    for metadata, _ in participants:
        for required, version in metadata["requires"].items():
            other = by_id.get(required)
            if other is None or other["version"] != version or required == metadata["id"]:
                note("missing_dependency" if other is None else "dependency_version", package_id=metadata["id"],
                     package_sha256=metadata["package_sha256"], dependency=required, expected=version,
                     actual=other["version"] if other else None)
        for identity in metadata["conflicts"]:
            if identity in by_id:
                note("mutually_exclusive", package_id=metadata["id"], package_sha256=metadata["package_sha256"],
                     other_package_id=identity, other_package_sha256=by_id[identity]["package_sha256"])
    # Shared exact directories are fine; files, ancestor files and directory aliases are not.
    # Old content of the SAME work is replaced as a whole, not counted as a competing pack.
    occupied = {}
    for metadata, member_pack in participants:
        for name in sorted(member_pack.manifest["files"]):
            parts = name.split("/")
            for index in range(1, len(parts) + 1):
                prefix = "/".join(parts[:index])
                key = unicodedata.normalize("NFC", prefix).casefold()
                is_file = index == len(parts)
                prior = occupied.get(key)
                if prior is not None:
                    owner, spelling, owner_file, owner_path = prior
                    if owner["package_sha256"] != metadata["package_sha256"] and (is_file or owner_file or prefix != spelling):
                        note("path_conflict", package_id=metadata["id"], package_sha256=metadata["package_sha256"],
                             path=name, other_package_id=owner["id"], other_package_sha256=owner["package_sha256"],
                             other_path=owner_path, component=prefix,
                             kind="case_or_unicode_alias" if prefix != spelling else "occupied")
                else:
                    occupied[key] = (metadata, prefix, is_file, name)
    report["eligible"] = not report["diagnostics"]
    report["status"] = ("satisfied" if report["eligible"] else "unknown"
                        if any(d["code"].endswith("unknown") for d in report["diagnostics"]) else "rejected")
    return report


def _activation_review(pack, baseline, current, revision, work_id, context, expected_context):
    if context is None and work_id is None and expected_context is None:
        return None  # Retain #147's explicitly isolated legacy experiment; no dependency claim.
    if context is None or not _is_digest(expected_context):
        _error("context_required", "Context-based activation needs --context and reviewed --expected-context.")
    if current is not None and work_id is None:
        _error("context_required", "Do not adopt a legacy lab; create a new context-based experiment.")
    result = _context_review(pack, baseline, current, revision, work_id, context)
    if result["context_sha256"] != expected_context:
        _error("conflict", "Local context changed since preview; review again.")
    if not result["eligible"]:
        raise AuthoringError("preflight", "Explicit local experiment requirements are not satisfied.", details=result)
    return result

def preview(package: Path, baseline: str, *, against: Path | None = None, lab: Path | None = None,
            context: Path | None = None) -> dict:
    if against is not None and lab is not None:
        _error("arguments", "Choose either --against or --lab, not both.")
    current, revision, work_id = None, None, None
    if lab is not None:
        root, document, current = _current(Path(lab), baseline)
        revision = document.revision
        work_id = _lab_work(root)
    elif against is not None:
        current = load_package(against)
    pack = load_package(package)
    result = _preview(pack, baseline, current)
    result["preflight"] = _context_review(pack, baseline, current, revision, work_id, context)
    if context is not None or work_id is not None:
        result["applicable_to_experiment"] &= result["preflight"]["eligible"]
    if revision is not None:
        result["expected_revision"] = revision
    return result


def _root(path: Path, baseline: str) -> Path:
    _baseline(baseline)
    path = path.absolute()
    _no_links(path)
    if path.parent.resolve() != Path(tempfile.gettempdir()).resolve() or not path.name.startswith(PREFIX):
        _error("lab", "Only this prototype's direct-child temporary labs are accepted.")
    marker = _json(_read_file(path / MARKER, 16384))
    if (not isinstance(marker, dict) or set(marker) not in ({"purpose", "baseline"}, {"purpose", "baseline", "work_id"})
            or ("work_id" in marker and (not isinstance(marker["work_id"], str) or not WORK_ID.fullmatch(marker["work_id"])))
            or marker["purpose"] != PURPOSE or marker["baseline"] != baseline):
        _error("lab", "Lab marker or expected baseline does not match.")
    _no_links(path / "versions")
    if not (path / "versions").is_dir():
        _error("lab", "Lab has no versions directory.")
    return path


def _stored(root: Path, version: str) -> Draft:
    if not _is_digest(version):
        _error("revision", "Select a retained package by its exact lowercase SHA256.")
    folder = root / "versions" / version
    pack = load_package(folder / "package.zip")
    if pack.sha256 != version:
        _error("digest", "Retained archive no longer matches its directory identity.")
    expected = {"package.zip": pack.archive, **{"content/" + k: v for k, v in pack.members.items()}}
    directories = {"."}
    for name in expected:
        directories.update(p.as_posix() for p in Path(name).parents)
    found = set()
    def failed_walk(error: OSError) -> None:
        raise error  # Do not silently omit an unreadable directory.

    for parent, dirs, names in os.walk(folder, followlinks=False, onerror=failed_walk):
        for name in [*dirs, *names]:
            entry = Path(parent) / name
            _no_links(entry)
            relative = entry.relative_to(folder).as_posix()
            if name in dirs:
                if relative not in directories:
                    _error("conflict", "Retained tree contains an undeclared directory.")
            else:
                if relative not in expected or _read_file(entry, MAX_BYTES) != expected[relative]:
                    _error("digest", "Retained tree is incomplete, changed or contains undeclared files.")
                if entry.stat().st_nlink != 1:
                    _error("path", "Retained files must not be hard-linked to other paths.")
                found.add(relative)
    if found != set(expected):
        _error("incomplete", "Retained tree is missing declared files.")
    return pack


def _current(lab: Path, baseline: str):
    root = _root(lab, baseline)
    raw = _read_file(root / SELECTION, 16384)
    selection = _json(raw)
    if (not isinstance(selection, dict) or set(selection) != {"active", "generation"}
            or not _is_digest(selection["active"])
            or not isinstance(selection["generation"], str)
            or not re.fullmatch(r"[0-9a-f]{32}", selection["generation"])):
        _error("lab", "Selection receipt is invalid; inspect existing author recovery materials.")
    pack = _stored(root, selection["active"])
    if pack.manifest["baseline"] != baseline:
        _error("baseline", "Active package baseline does not match the lab.")
    # Preserve the exact bytes inspected, rather than rereading between checks.
    from .document import SourceDocument
    return root, SourceDocument.load(raw), pack


def status(lab: Path, baseline: str) -> dict:
    root, document, pack = _current(Path(lab), baseline)
    return {"scope": PURPOSE, "mode": "status", "write_performed": False, "lab": str(root),
            "work_id": _lab_work(root), "context_required": _lab_work(root) is not None,
            "active": pack.sha256, "expected_revision": document.revision,
            "content": str(root / "versions" / pack.sha256 / "content"),
            "retained_ids": sorted(p.name for p in (root / "versions").iterdir() if _is_digest(p.name)),
            "retained_validation": "active tree verified; other versions reverified before each selection",
            "unfinished_staging": sum(p.name.startswith(".staging-") for p in (root / "versions").iterdir()),
            "unknown": dict(UNKNOWN)}


def _write_gate(experimental_write: bool) -> None:
    if experimental_write is not True:
        _error("read_only", "Experimental writes are disabled; explicit --experimental-write is required.")
    if not (os.name == "nt" or sys.platform.startswith("linux")):
        _error("platform", "This experiment requires the existing Linux/Windows publication adapters.")


def _eligible(pack: Draft, baseline: str, expected_package: str) -> None:
    _baseline(baseline)
    if pack.manifest["baseline"] != baseline:
        _error("baseline", "Candidate baseline does not match the explicitly selected experiment.")
    if not _is_digest(expected_package) or pack.sha256 != expected_package:
        _error("conflict", "Package changed since review; preview again before opting in.")


def _write_bytes(path: Path, data: bytes) -> None:
    # Only new, not-yet-selectable staging paths; never a visible/current file.
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def _stage(root: Path, pack: Draft) -> None:
    target = root / "versions" / pack.sha256
    if target.exists() or target.is_symlink():
        _error("exists", "Version path already exists; revalidate and select it with rollback instead.")
    staging = Path(tempfile.mkdtemp(prefix=".staging-", dir=root / "versions"))
    try:
        _write_bytes(staging / "package.zip", pack.archive)
        for name, data in pack.members.items():
            dest = staging / "content" / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            _write_bytes(dest, data)
        publish_new(staging, target)  # Complete directory only; never exists()+replace().
        _stored(root, pack.sha256)
    finally:
        if staging.exists():
            shutil.rmtree(staging)  # Only our own unselected staging directory.


def _selection(version: str) -> bytes:
    return (json.dumps({"active": version, "generation": uuid.uuid4().hex}, sort_keys=True) + "\n").encode()


def create_lab(package: Path, baseline: str, expected_package: str, *, experimental_write: bool = False,
               context: Path | None = None, expected_context: str | None = None) -> dict:
    _write_gate(experimental_write)
    pack = load_package(package)
    _eligible(pack, baseline, expected_package)
    review = _activation_review(pack, baseline, None, None, None, context, expected_context)
    root = Path(tempfile.mkdtemp(prefix=PREFIX)).resolve()
    # No caller-supplied destination and no existing directory is ever adopted.
    try:
        (root / "versions").mkdir()
        marker = {"purpose": PURPOSE, "baseline": baseline}
        if review is not None:
            marker["work_id"] = review["candidate"]["id"]
        _write_bytes(root / MARKER, json.dumps(marker).encode())
        _stage(root, pack)
        if review is not None:
            _eligible(load_package(package), baseline, pack.sha256)
            _activation_review(pack, baseline, None, None, None, context, expected_context)
        temporary = Workspace._write_temporary(root, _selection(pack.sha256))
        try:
            publish_new(temporary, root / SELECTION)
        finally:
            temporary.unlink(missing_ok=True)
        result = status(root, baseline)
        return {**result, "mode": "create", "write_performed": True, "preflight": review}
    except (OSError, AuthoringError) as error:
        # Report our new root for inspection; never disguise a partial create as success.
        raise AuthoringError("create_failed", "New experimental lab was not fully created; source packages are unchanged.",
                             details={"lab": str(root), "cause": getattr(error, "code", "io")}) from error


def _switch(root: Path, version: str, baseline: str, expected_revision: str, *,
            context: Path | None = None, expected_context: str | None = None, package: Path | None = None) -> dict:
    _, document, previous = _current(root, baseline)
    if document.revision != expected_revision:
        _error("conflict", "Selection changed since review; preview again.")
    target = _stored(root, version)
    if target.manifest["baseline"] != baseline:
        _error("baseline", "Retained package baseline differs from the lab.")
    if package is not None and context is not None:
        _eligible(load_package(package), baseline, version)
    review = _activation_review(target, baseline, previous, document.revision, _lab_work(root), context, expected_context)
    data = _selection(version)
    # Reuse the original expected-revision, OS-lock, displaced-file recovery path.
    receipt = Workspace(root, writable=True).apply(
        SELECTION, expected_revision, [Edit(0, len(document.data), document.text, data.decode())])
    result = status(root, baseline)
    if result["active"] != version or result["expected_revision"] != _sha(data):
        _error("conflict_after_publish", "Selection changed after publication; inspect author recovery records.")
    return {**result, "write_performed": True, "previous": previous.sha256, "author_recovery": receipt,
            "preflight": review,
            "durability": "process-interruption checks only; not a multi-file power-loss transaction"}


def upgrade(lab: Path, package: Path, baseline: str, expected_revision: str,
            expected_package: str, *, experimental_write: bool = False,
            context: Path | None = None, expected_context: str | None = None) -> dict:
    _write_gate(experimental_write)
    pack = load_package(package)
    _eligible(pack, baseline, expected_package)
    root = _root(Path(lab), baseline)
    with document_lock(root / ".pro04-switch.lock"):
        _, document, current = _current(root, baseline)
        if document.revision != expected_revision:
            _error("conflict", "Selection changed since review; nothing was staged.")
        _activation_review(pack, baseline, current, document.revision, _lab_work(root), context, expected_context)
        _stage(root, pack)
        return {**_switch(root, pack.sha256, baseline, expected_revision, context=context,
                         expected_context=expected_context, package=package), "mode": "upgrade"}


def rollback(lab: Path, version: str, baseline: str, expected_revision: str,
             *, experimental_write: bool = False, context: Path | None = None,
             expected_context: str | None = None) -> dict:
    _write_gate(experimental_write)
    root = _root(Path(lab), baseline)
    with document_lock(root / ".pro04-switch.lock"):
        return {**_switch(root, version, baseline, expected_revision, context=context,
                         expected_context=expected_context), "mode": "rollback"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    for operation in ("preview", "create", "upgrade", "rollback", "status"):
        command = commands.add_parser(operation)
        if operation in ("upgrade", "rollback", "status"):
            command.add_argument("lab", type=Path)
        if operation in ("preview", "create", "upgrade"):
            command.add_argument("package", type=Path)
        command.add_argument("--baseline", required=True, help="Exact expected draft label; not a real-game compatibility proof")
        if operation != "status":
            command.add_argument("--context", type=Path, help="Explicit local experiment facts; not an exported manifest")
        if operation == "preview":
            compare = command.add_mutually_exclusive_group()
            compare.add_argument("--against", type=Path)
            compare.add_argument("--lab", type=Path)
        if operation in ("create", "upgrade", "rollback"):
            command.add_argument("--expected-context", help="SHA256 of the context reviewed by preview")
            command.add_argument("--experimental-write", action="store_true", help="Opt in to disposable local writes; NOT R2 approval")
        if operation in ("create", "upgrade"):
            command.add_argument("--expected-package", required=True, help="Package SHA256 from the reviewed preview")
        if operation in ("upgrade", "rollback"):
            command.add_argument("--expected-revision", required=True, help="Selection revision from preview/status")
        if operation == "rollback":
            command.add_argument("--to", required=True, help="Retained package SHA256; no version ordering is inferred")
    args = list(sys.argv[1:] if argv is None else argv)
    # A package path without an operation is always a read-only preview.
    if args and args[0] not in {"preview", "create", "upgrade", "rollback", "status", "-h", "--help"}:
        args.insert(0, "preview")
    options = vars(parser.parse_args(args))
    operation = options.pop("operation")
    try:
        if operation == "rollback":
            options["version"] = options.pop("to")
        result = {"preview": preview, "create": create_lab, "upgrade": upgrade,
                  "rollback": rollback, "status": status}[operation](**options)
        print(json.dumps({"ok": True, "result": result}, ensure_ascii=True, sort_keys=True))
        return 1 if result.get("applicable_to_experiment") is False else 0
    except AuthoringError as error:
        print(json.dumps({"ok": False, "error": {"code": error.code, "message": str(error),
                                                "details": error.details}}, ensure_ascii=True, sort_keys=True))
        return 1 if error.code == "baseline" else 2
    except OSError as error:
        print(json.dumps({"ok": False, "error": {"code": "io", "errno": error.errno,
                          "message": "Local file operation failed; inspect the lab before retrying. No automatic rollback."}}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
