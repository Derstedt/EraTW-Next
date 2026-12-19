"""Read-only D02 identity and per-volume space check, not an installation."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys

from .pro05.stage import no_links, unique_object, volume_allocation

PHASES = {
    "download": {"download"},
    "stage": {"staging"},
    "activate": {"install", "backup"},
    "rollback": {"install", "backup"},
}
REQUIRED_ROLES = {"download", "staging", "install", "backup"}
OPTIONAL_ROLES = {"cache"}
_LIMIT = 1 << 20


def integer(value) -> bool:
    return type(value) is int and 0 <= value <= 2**63 - 1


def matches(value, length: int) -> bool:
    return isinstance(value, str) and bool(re.fullmatch(r"[0-9a-f]{" + str(length) + r"}", value))


def measure_volume(root: Path) -> tuple[str, int, int]:
    volume, unit = volume_allocation(root)
    return volume, shutil.disk_usage(root).free, unit


def artifact_identity(artifact: Path) -> tuple[str, int]:
    no_links(artifact.absolute())
    if not artifact.is_file():
        raise ValueError("Select one already-written regular artifact.")
    with artifact.open("rb") as stream:
        before = os.fstat(stream.fileno())
        fingerprint = hashlib.file_digest(stream, "sha256").hexdigest()
        after = os.fstat(stream.fileno())
    current = artifact.stat()

    def identity(stat):
        return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns

    if identity(before) != identity(after) or identity(after) != identity(current):
        raise ValueError("Artifact changed during hashing; use the frozen candidate.")
    return fingerprint, after.st_size


def check(plan: dict, expected_tree: str, artifact: Path, roots: dict[str, Path],
          *, measure=measure_volume) -> dict:
    """Compute peak from an explicit footprint; does not infer omitted files."""
    if (type(plan) is not dict or set(plan) != {
        "version", "source_tree", "artifact_sha256", "reserve_bytes", "phases"}
            or type(plan["version"]) is not int or plan["version"] != 1
            or not matches(expected_tree, 40) or plan["source_tree"] != expected_tree
            or not matches(plan["artifact_sha256"], 64)
            or not integer(plan["reserve_bytes"]) or plan["reserve_bytes"] == 0):
        raise ValueError("Require exact reviewed tree, artifact digest, and an explicit positive reserve.")
    if not REQUIRED_ROLES <= roots.keys() <= REQUIRED_ROLES | OPTIONAL_ROLES:
        raise ValueError("Require download, staging, install, and backup roots; cache is optional.")
    phases = plan["phases"]
    if type(phases) is not dict or set(phases) != set(PHASES):
        raise ValueError("Require every download, stage, activate and rollback phase.")
    for phase, required in PHASES.items():
        row = phases[phase]
        if (type(row) is not dict or not required <= row.keys() <= roots.keys()
                or any(type(files) is not list or not all(integer(n) for n in files) for files in row.values())):
            raise ValueError(f"Unknown or invalid file footprint in {phase}.")
    if {role for row in phases.values() for role in row} != roots.keys():
        raise ValueError("Every declared root needs an explicit footprint.")

    fingerprint, size = artifact_identity(artifact)
    if fingerprint != plan["artifact_sha256"] or sum(phases["download"]["download"]) < size:
        raise ValueError("Artifact does not match the plan digest or download footprint.")

    volumes = {}
    for role, root in sorted(roots.items()):
        no_links(root.absolute())
        if not root.is_dir():
            raise ValueError(f"Unknown volume for {role}: choose an existing directory.")
        key, free, unit = measure(root.resolve(strict=True))
        if not isinstance(key, str) or not key or not integer(free) or not integer(unit) or unit == 0:
            raise ValueError(f"Unknown volume capacity or block size for {role}.")
        volume = volumes.setdefault(key, {"roles": [], "free": free, "unit": unit,
                                           "totals": dict.fromkeys(PHASES, 0)})
        if volume["unit"] != unit:
            raise ValueError("Inconsistent allocation unit for the same volume.")
        volume["roles"].append(role)
        volume["free"] = min(volume["free"], free)
        for phase, row in phases.items():
            volume["totals"][phase] += sum(-(-n // unit) * unit for n in row.get(role, []))

    result = []
    for volume in volumes.values():
        totals = volume["totals"]
        peak = max(totals.values())
        required = peak + plan["reserve_bytes"]
        result.append({"roles": sorted(volume["roles"]), "phase_bytes": totals,
                       "peak_phases": [phase for phase, amount in totals.items() if amount == peak],
                       "peak_bytes": peak, "required_bytes": required, "available_bytes": volume["free"],
                       "missing_bytes": max(0, required - volume["free"])})
    return {"source_tree": expected_tree, "artifact_sha256": fingerprint,
            "sufficient": all(not v["missing_bytes"] for v in result), "volumes": result,
            "scope": "read-only explicit footprint; not a build, installation, or release approval"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("artifact", type=Path)
    parser.add_argument("--expected-tree", required=True)
    for role in sorted(REQUIRED_ROLES | OPTIONAL_ROLES):
        parser.add_argument("--" + role, type=Path, required=role in REQUIRED_ROLES)
    args = parser.parse_args()
    try:
        with args.plan.open("rb") as stream:
            payload = stream.read(_LIMIT + 1)
        if len(payload) > _LIMIT:
            raise ValueError("Footprint plan exceeds the evidence limit.")
        plan = json.loads(payload.decode("utf-8"), object_pairs_hook=unique_object)
        roots = {role: getattr(args, role) for role in REQUIRED_ROLES | OPTIONAL_ROLES
                 if getattr(args, role) is not None}
        report = check(plan, args.expected_tree, args.artifact, roots)
        print(json.dumps(report, ensure_ascii=True))
        return 0 if report["sufficient"] else 3
    except (OSError, ValueError, RecursionError) as error:
        message = str(error) if isinstance(error, ValueError) else "Could not read or measure the plan."
        print(json.dumps({"error": message}, ensure_ascii=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
