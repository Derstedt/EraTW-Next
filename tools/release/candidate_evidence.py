"""Local Q05 evidence preflight. Never freezes, approves, or releases a build."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

from .pro05.stage import no_links, unique_object

CHECKS = tuple(f"V{i}" for i in range(9))
IDENTITY = {"commit", "tree", "matrix_sha256", "lock_sha256"}
LIMIT = 16 << 20
PLAN_LIMIT = 1 << 20


def _hex(value, size) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{" + str(size) + r"}", value) is not None


def _bytes(path: Path, limit: int) -> bytes:
    no_links(path.absolute())
    if not path.is_file():
        raise ValueError("Expected a regular evidence file.")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if not data or len(data) > limit:
        raise ValueError("Missing, empty or oversized evidence.")
    return data


def _hash(path: Path) -> str:
    return hashlib.sha256(_bytes(path, LIMIT)).hexdigest()


def _v8_valid(mode: str, proof) -> bool:
    if type(proof) is not dict or not all(proof.get(flag) is True for flag in ("revocation", "save_restore")):
        return False
    if mode == "OFF":
        return (set(proof) == {"classic_requests", "offline_requests", "revocation", "save_restore"}
                and all(type(proof[k]) is int and proof[k] == 0
                        for k in ("classic_requests", "offline_requests")))
    return (set(proof) == {"authorized_model_requests", "target_b", "revocation", "save_restore"}
            and type(proof["authorized_model_requests"]) is int and proof["authorized_model_requests"] > 0
            and proof["target_b"] is True)


def verify(plan: dict, expected_commit: str, expected_tree: str, matrix: Path,
           dependency_lock: Path, evidence: Path) -> dict:
    if (type(plan) is not dict or set(plan) != IDENTITY | {"version", "mode", "checks"}
            or type(plan["version"]) is not int or plan["version"] != 1
            or plan["mode"] not in ("OFF", "FULL") or type(plan["checks"]) is not dict
            or plan["checks"].keys() - set(CHECKS)):
        raise ValueError("Expected an internal OFF/FULL candidate plan with only V0–V8.")
    if not _hex(expected_commit, 40) or not _hex(expected_tree, 40):
        raise ValueError("Supply reviewed exact SHA-1 commit and tree identities.")
    identity = {"commit": expected_commit, "tree": expected_tree,
                "matrix_sha256": _hash(matrix), "lock_sha256": _hash(dependency_lock)}
    if any(plan[key] != value for key, value in identity.items()):
        raise ValueError("Plan does not bind the reviewed commit, tree, matrix and dependency lock.")

    issues = []
    for check in CHECKS:
        entry = plan["checks"].get(check)
        issue = None
        if entry is None:
            issue = "missing-evidence"
        elif type(entry) is not dict or set(entry) != IDENTITY | {"conclusion", "sha256"}:
            issue = "invalid-evidence"
        elif any(entry[key] != value for key, value in identity.items()):
            issue = "candidate-mismatch"
        elif entry["conclusion"] != "success":
            issue = "not-success"
        elif not _hex(entry["sha256"], 64):
            issue = "invalid-digest"
        else:
            try:
                raw = _bytes(evidence / (check + ".evidence"), LIMIT)
                if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
                    issue = "digest-mismatch"
                elif check == "V8":
                    try:
                        proof = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
                        if (type(proof) is not dict or set(proof) != {"mode", "summary"}
                                or proof["mode"] != plan["mode"]
                                or not _v8_valid(plan["mode"], proof["summary"])):
                            issue = "mode-evidence"
                    except (ValueError, RecursionError):
                        issue = "mode-evidence"
            except (OSError, ValueError):
                issue = "evidence-unreadable"
        if issue is not None:
            issues.append({"check": check, "code": issue})
    # The plan binds the supplied bytes, not the checkout that produced them.
    return {"status": "incomplete" if issues else "ready-for-human-review",
            "mode": plan["mode"], **identity, "issues": issues,
            "producer_provenance": "unverified", "release_authorized": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("plan", "matrix", "dependency_lock", "evidence"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--expected-commit", required=True)
    parser.add_argument("--expected-tree", required=True)
    args = parser.parse_args()
    try:
        plan = json.loads(_bytes(args.plan, PLAN_LIMIT).decode("utf-8"), object_pairs_hook=unique_object)
        report = verify(plan, args.expected_commit, args.expected_tree, args.matrix, args.dependency_lock,
                        args.evidence)
        print(json.dumps(report, ensure_ascii=True))
        return 0 if not report["issues"] else 3
    except (ValueError, OSError, RecursionError) as error:
        message = str(error) if isinstance(error, ValueError) else "Candidate evidence could not be read."
        print(json.dumps({"status": "invalid", "error": message,
                          "producer_provenance": "unverified", "release_authorized": False}, ensure_ascii=True),
              file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
