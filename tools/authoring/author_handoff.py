"""Read-only K08 local rehearsal receipt check; no identity or rights attestation."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

from . import pack_preview as lab_tool
from .document import AuthoringError

STAGES = (
    ("submission", "author", "old"),
    ("revision-request", "reviewer", "old"),
    ("revision", "author", "new"),
    ("rights", "reviewer", "new"),
    ("positive-trigger", "reviewer", "new"),
    ("negative-trigger", "reviewer", "new"),
    ("upgrade", "maintainer", "new"),
    ("withdraw", "maintainer", "old"),
    ("save-restore", "maintainer", "old"),
)
ROLE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
PROOF_LIMIT = 1 << 20
SAVE_SAMPLE_LIMIT = 32 << 20


def _hash_sample(path: Path, limit: int) -> str:
    return hashlib.sha256(lab_tool._read_file(path, limit)).hexdigest()


def verify(record: dict, submitted: Path, revised: Path, lab: Path, proofs: Path,
           before: Path, after: Path) -> dict:
    if (type(record) is not dict or set(record) != {"version", "baseline", "authors", "stages", "save_sha256"}
            or type(record["version"]) is not int or record["version"] != 1):
        raise ValueError("Unsupported handoff receipt format.")
    people = record["authors"]
    if (type(people) is not dict or set(people) != {"author", "reviewer", "maintainer"}
            or not all(isinstance(x, str) and ROLE.fullmatch(x) for x in people.values())
            or len({x.casefold() for x in people.values()}) != len(people)):
        raise ValueError("Record separate author, reviewer and maintainer roles.")
    steps = record["stages"]
    if not isinstance(steps, list) or len(steps) != len(STAGES):
        raise ValueError("Record the complete ordered rehearsal, including rights and negative trigger evidence.")

    old, new = lab_tool.load_package(submitted), lab_tool.load_package(revised)
    baseline = record["baseline"]
    if (old.sha256 == new.sha256 or old.manifest["baseline"] != baseline or new.manifest["baseline"] != baseline
            or old.manifest["author"] != new.manifest["author"]):
        raise ValueError("Require two distinct revisions from the same declared author and baseline.")
    identifiers = {"old": old.sha256, "new": new.sha256}
    for entry, (step, role, version) in zip(steps, STAGES, strict=True):
        if (type(entry) is not dict or set(entry) != {"step", "role", "package", "evidence_sha256"}
                or (entry["step"], entry["role"], entry["package"]) != (step, role, identifiers[version])):
            raise ValueError(f"Wrong order, role or package for {step}.")
        if _hash_sample(proofs / (step + ".txt"), PROOF_LIMIT) != entry["evidence_sha256"]:
            raise ValueError(f"Evidence bytes differ for {step}.")

    # Use the existing lab verifier; never upgrade, roll back, or inspect a
    # game using these receipts. Status verifies current content; re-read the
    # retained candidate using the same K06 codec, not just its directory name.
    observed = lab_tool.status(lab, baseline)
    if observed["active"] != old.sha256 or new.sha256 not in observed["retained_ids"]:
        raise ValueError("Expected the original selection restored and the revised package retained.")
    lab_tool._stored(lab.resolve(strict=True), new.sha256)
    if before.samefile(after):
        raise ValueError("Use two independent save-evidence copies.")
    expected = record["save_sha256"]
    if _hash_sample(before, SAVE_SAMPLE_LIMIT) != expected or _hash_sample(after, SAVE_SAMPLE_LIMIT) != expected:
        raise ValueError("Save samples do not match the same recorded fingerprint.")
    return {"status": "consistent-local-rehearsal", "active": observed["active"],
            "revised": new.sha256, "steps_verified": len(STAGES), "release_authorized": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("record", "submitted", "revised", "lab", "proofs", "before", "after"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    try:
        report = verify(lab_tool._json(lab_tool._read_file(args.record, PROOF_LIMIT)), args.submitted,
                        args.revised, args.lab, args.proofs, args.before, args.after)
        print(json.dumps(report, ensure_ascii=True))
        return 0
    except (ValueError, AuthoringError, OSError, RecursionError):
        print(json.dumps({"status": "incomplete-or-invalid", "release_authorized": False}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
