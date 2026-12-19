"""Offline, bounded author preview. Never execute code or change the game."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

from .document import AuthoringError
from .file_lock import document_lock

STATE_FILE = "render-preview.json"
MAX_JSON = 8192
FIELDS = {
    "paper": {"system", "warm", "night"},
    "portrait": {"center", "left", "right"},
    "motif": {"off", "static", "subtle"},
}
STOCK = {"paper": "system", "portrait": "center", "motif": "off"}


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise AuthoringError("duplicate", "Duplicate JSON property.")
        result[key] = value
    return result


def read_json(path: Path):
    with path.open("rb") as stream:
        raw = stream.read(MAX_JSON + 1)
    if len(raw) > MAX_JSON:
        raise AuthoringError("limit", "Preview input exceeds the byte limit.")
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_keys)
    except (ValueError, RecursionError) as error:
        raise AuthoringError("format", "Invalid preview JSON.") from error


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def digest(obj) -> str:
    return hashlib.sha256(canonical(obj)).hexdigest()


def profile(value, *, partial: bool = False) -> bool:
    return (type(value) is dict and bool(value)
            and (partial or set(value) == set(FIELDS))
            and all(key in FIELDS and type(item) is str and item in FIELDS[key]
                    for key, item in value.items()))


def read_state(path: Path) -> dict:
    if path.is_symlink():
        raise AuthoringError("state", "Preview state must not be a symlink.")
    try:
        value = read_json(path)
    except FileNotFoundError:
        return {"generation": 0, "profile": STOCK, "previous": None}
    if (type(value) is not dict or set(value) != {"generation", "profile", "previous"}
            or type(value["generation"]) is not int or value["generation"] < 1
            or not profile(value["profile"])
            or (value["previous"] is not None and not profile(value["previous"]))):
        raise AuthoringError("state", "Invalid preview state; preserve the file for repair.")
    return value


def status(state: dict) -> dict:
    current = {"generation": state["generation"], "profile": state["profile"]}
    return {**current, "revision": digest(current), "rollback_available": state["previous"] is not None}


def csharp(values: dict) -> str:
    # Values come exclusively from FIELDS after validation. No model text,
    # identifiers, statements, files, or resource paths enter the template.
    return ("// Generated render preview. Data only; not activated by the game.\n"
            "namespace EraTW.Next.AuthorPreview;\n\n"
            "internal static class ReviewedDialogueStyle\n{\n"
            + "".join(f'    public const string {key.title()} = "{values[key]}";\n' for key in FIELDS)
            + "}\n")


def preview(state: dict, proposal) -> dict:
    if (type(proposal) is not dict or set(proposal) != {"version", "base", "changes"}
            or type(proposal["version"]) is not int or proposal["version"] != 1
            or not profile(proposal["changes"], partial=True)):
        raise AuthoringError("scope", "Expected v1 with only supported dialogue rendering changes.")
    current = status(state)
    if proposal["base"] != current["revision"]:
        raise AuthoringError("conflict", "Preview baseline changed. Read status and prepare a new proposal.")
    old = current["profile"]
    new = old | proposal["changes"]
    diff = {key: {"from": old[key], "to": new[key]} for key in FIELDS if old[key] != new[key]}
    if not diff:
        raise AuthoringError("empty", "No actual render settings change.")
    source = csharp(new)
    return {"base": current["revision"], "diff": diff, "profile": new, "csharp": source,
            "approval": digest({"base": current["revision"], "csharp": source})}


def write_state(path: Path, state: dict) -> None:
    # One complete revision is published on the same volume; generated C# is
    # derived at export time. The OS lock protects cooperating author commands.
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".render-preview-")
    temporary = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(canonical(state) + b"\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def apply(state: dict, proposal, approval: str) -> dict:
    plan = preview(state, proposal)
    if approval != plan["approval"]:
        raise AuthoringError("approval", "Explicit confirmation of this exact preview is required.")
    return {"generation": state["generation"] + 1, "profile": plan["profile"], "previous": state["profile"]}


def rollback(state: dict, expected: str) -> dict:
    if expected != status(state)["revision"] or state["previous"] is None:
        raise AuthoringError("rollback", "Expected current revision and a recorded previous preview.")
    return {"generation": state["generation"] + 1, "profile": state["previous"], "previous": None}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True, help="Existing isolated author-preview directory.")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("status", "emit-csharp", "preview", "apply", "rollback"):
        command = sub.add_parser(name)
        if name in ("preview", "apply"):
            command.add_argument("proposal", type=Path)
        if name == "apply":
            command.add_argument("--approve", required=True)
        if name == "rollback":
            command.add_argument("--expect", required=True)
    args = parser.parse_args()
    try:
        workspace = args.workspace.resolve(strict=True)
        if not workspace.is_dir():
            raise AuthoringError("workspace", "Choose an existing isolated preview directory.")
        path = workspace / STATE_FILE
        proposal = read_json(args.proposal) if args.command in ("preview", "apply") else None
        if args.command in ("apply", "rollback"):
            # Validate before locking and revalidate the real baseline while
            # locked. No change to active preview can use a stale approval.
            change = (lambda state: apply(state, proposal, args.approve)) if args.command == "apply" \
                else (lambda state: rollback(state, args.expect))
            change(read_state(path))
            with document_lock(workspace / ".render-preview.lock"):
                next_state = change(read_state(path))
                write_state(path, next_state)
            result = status(next_state)
        else:
            state = read_state(path)
            if args.command == "emit-csharp":
                print(csharp(state["profile"]), end="")
                return 0
            result = preview(state, proposal) if args.command == "preview" else status(state)
        print(json.dumps(result, ensure_ascii=True))
        return 0
    except (AuthoringError, OSError) as error:
        code = getattr(error, "code", "io")
        message = str(error) if isinstance(error, AuthoringError) else "Could not read or publish the preview."
        print(json.dumps({"error": code, "message": message}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
