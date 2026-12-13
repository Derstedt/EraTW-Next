#!/usr/bin/env python3
"""Check six review specimens, not a Schema, installer or native event stream."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
EXPECTED = {
    f"{group}.{sign}.json"
    for group in ("host-events", "mod-manifest", "cinematic-sidecar")
    for sign in ("positive", "negative")
}


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate object key")
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError("non-JSON numeric constant")


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"),
                      object_pairs_hook=unique_object, parse_constant=reject_constant)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def check(samples: Path) -> None:
    require(samples.is_dir(), "sample directory missing")
    require({p.name for p in samples.glob("*.json")} == EXPECTED,
            "expected exactly six named JSON specimens")
    values = {}
    for name in sorted(EXPECTED):
        values[name] = load(samples / name)
        print("JSON_SYNTAX_OK " + name)

    # These are integrity checks for these six authored specimens, not a
    # generalized interpretation of public fields or an activation decision.
    note = (HERE / "fixtures/review-note.erb").read_bytes()
    branch = (HERE / "fixtures/review-branch.erb").read_bytes()
    for sign in ("positive", "negative"):
        manifest = values[f"mod-manifest.{sign}.json"]
        require(manifest["files"] == {
            "ERB/review-note.erb": hashlib.sha256(note).hexdigest()
        }, "review-note byte reference mismatch")
        sidecar = values[f"cinematic-sidecar.{sign}.json"]
        literal = sidecar["literal_text"].encode("utf-8")
        require(sidecar["literal_utf8_sha256"] == hashlib.sha256(literal).hexdigest(),
                "literal byte reference mismatch")
        candidates = sidecar["source_candidates"]
        require(len(candidates) == 2, "expected two illustrative candidates")
        for candidate in candidates:
            require(candidate["Revision"] == hashlib.sha256(branch).hexdigest(),
                    "branch byte reference mismatch")
            line = branch.splitlines()[candidate["Line"] - 1]
            require(line.strip() == b"PRINTL " + literal, "candidate text mismatch")
    print("SPECIMEN_REFERENCES_OK")
    print("Schema: NOT RUN. Activation/cue execution/native VM: NOT RUN.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=Path, default=HERE / "samples")
    args = parser.parse_args()
    try:
        check(args.samples)
    except (OSError, UnicodeError, ValueError, KeyError, TypeError,
            IndexError, RecursionError) as error:
        print("REVIEW_CHECK_FAILED " + type(error).__name__, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
