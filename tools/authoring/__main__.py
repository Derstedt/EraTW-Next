"""One JSON request on stdin, one JSON response on stdout; errors are nonzero."""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path

from .document import AuthoringError, Edit
from .workspace import Workspace


def dispatch(workspace: Workspace, request: dict) -> dict:
    operation = request["operation"]
    path = request.get("path", "")
    encoding = request.get("encoding")
    if not isinstance(operation, str) or not isinstance(path, str) or (
            encoding is not None and not isinstance(encoding, str)):
        raise AuthoringError("request", "operation/path/encoding must be strings.")
    if operation in {"propose", "apply", "restore", "recover"} and not isinstance(request["expected_revision"], str):
        raise AuthoringError("request", "expected_revision must be a string.")
    if operation == "read":
        doc = workspace.read(path, encoding)
        return {"revision": doc.revision, "encoding": doc.encoding, "bom_length": doc.bom_length,
                "text": doc.text, "offset_unit": "byte", "functions": doc.functions(),
                "syntax_validation": "not-performed"}
    if operation == "index":
        return workspace.index(encoding)
    if operation in {"propose", "apply"}:
        if not isinstance(request["edits"], list) or not all(isinstance(edit, dict) for edit in request["edits"]):
            raise AuthoringError("request", "edits must be an array of source-range edit objects.")
        edits = [Edit(**edit) for edit in request["edits"]]
        if operation == "apply":
            return workspace.apply(path, request["expected_revision"], edits, encoding)
        proposal = workspace.propose(path, request["expected_revision"], edits, encoding)
        return {"changed": proposal.changed, "revision": proposal.after_revision,
                "diff": proposal.diff, "syntax_validation": "not-performed"}
    if operation == "restore":
        if not isinstance(request["backup_revision"], str):
            raise AuthoringError("request", "backup_revision must be a string.")
        return workspace.restore(path, request["expected_revision"], request["backup_revision"], encoding)
    if operation == "recoveries":
        return workspace.recoveries(path)
    if operation in {"read_recovery", "recover"}:
        if not all(isinstance(request[k], str) for k in ("recovery_id", "material", "material_revision")):
            raise AuthoringError("request", "Recovery identity, material and revision must be strings.")
        if operation == "read_recovery":
            return workspace.read_recovery(path, request["recovery_id"], request["material"],
                                           request["material_revision"], encoding)
        return workspace.recover(path, request["expected_revision"], request["recovery_id"],
                                 request["material"], request["material_revision"], encoding)
    if operation == "export":
        if (not all(isinstance(request[k], str) for k in ("output", "author", "license", "baseline")) or
                not isinstance(request["files"], dict) or
                not all(isinstance(k, str) and isinstance(v, str) for k, v in request["files"].items())):
            raise AuthoringError("request", "Invalid export metadata.")
        return workspace.export(request["files"], Path(request["output"]), author=request["author"],
                                license_id=request["license"], baseline=request["baseline"])
    raise AuthoringError("operation", "Unknown operation.")


def main() -> int:
    # The protocol is UTF-8 even when a Windows process inherits a legacy locale.
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--allow-write", action="store_true",
                        help="Authorize writes to this separate author workspace, NOT the player game directory.")
    args = parser.parse_args()
    try:
        workspace = Workspace(args.workspace, writable=args.allow_write)
        request = json.load(sys.stdin)
        if not isinstance(request, dict):
            raise AuthoringError("request", "Request must be an object.")
        result = dispatch(workspace, request)
        print(json.dumps({"ok": True, "result": result}, ensure_ascii=False))
        return 0
    except AuthoringError as error:
        detail = {"code": error.code, "message": str(error)}
        if error.details is not None:
            detail["details"] = error.details
        print(json.dumps({"ok": False, "error": detail}, ensure_ascii=False))
        return 2
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(json.dumps({"ok": False, "error": {"code": "request_or_io", "message": str(error)}},
                         ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
