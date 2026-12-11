#!/usr/bin/env python3
"""Read-only ZIP inventory / 7z fixed-header check. Never extract or run files."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import struct
import sys
import zipfile
import zlib

SIGNATURE_7Z = b"7z\xbc\xaf\x27\x1c"
CRC_BUDGET = 512 * 1024 * 1024


def digest(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def unsafe_member(name: str) -> bool:
    normalized = name.replace("\\", "/")
    return (normalized.startswith("/") or
            bool(re.match(r"^[A-Za-z]:", normalized)) or
            ".." in PurePosixPath(normalized).parts)


def inspect_7z(path: Path) -> dict:
    with path.open("rb") as handle:
        header = handle.read(32)
    if len(header) != 32 or header[:6] != SIGNATURE_7Z:
        raise ValueError("invalid or incomplete 7z fixed header")
    expected_crc = struct.unpack_from("<I", header, 8)[0]
    if zlib.crc32(header[12:32]) & 0xFFFFFFFF != expected_crc:
        raise ValueError("7z start-header CRC mismatch")
    offset, length, _ = struct.unpack_from("<QQI", header, 12)
    minimum = 32 + offset + length
    return {
        "format": "7z", "start_header_crc": "passed",
        "next_header_offset": offset, "next_header_size": length,
        "required_bytes_for_next_header": minimum,
        "status": "truncated_or_incomplete_volume" if minimum > path.stat().st_size else "header_only",
        "limitation": "No decompression, member listing, next-header CRC or payload validation",
    }


def inspect_zip(path: Path, crc: bool = False) -> dict:
    with zipfile.ZipFile(path) as archive:
        members = [item for item in archive.infolist() if not item.is_dir()]
        if len(members) > 100000:
            raise ValueError("inventory exceeds 100000 files")
        names = [m.filename.replace("\\", "/") for m in members]
        unsafe = [n for n in names if unsafe_member(n)]
        tops = {n.split("/")[0] for n in names}
        prefix = ""
        if (len(tops) == 1 and names and all("/" in n for n in names)
                and next(iter(tops)).lower() not in {"erb", "csv", "resources"}):
            prefix = next(iter(tops)) + "/"
        relative = [n[len(prefix):] for n in names]
        counts = Counter(PurePosixPath(n).suffix.lower() for n in names)
        active = Counter(PurePosixPath(n).suffix.lower() for n in relative if n.startswith("ERB/"))
        uncompressed = sum(m.file_size for m in members)
        crc_result = "not_requested"
        if crc:
            if uncompressed > CRC_BUDGET:
                raise ValueError("CRC scan exceeds the 512 MiB uncompressed budget")
            broken = archive.testzip()
            if broken is not None:
                raise ValueError(f"ZIP CRC failed: {broken}")
            crc_result = "passed"
        return {
            "format": "zip", "status": "unsafe_member_paths" if unsafe else "inventory_only",
            "files": len(members), "entries": len(archive.infolist()),
            "uncompressed_bytes": uncompressed, "root_prefix": prefix,
            "extensions": dict(sorted(counts.items())),
            "active_ERB_tree": {k: active[k] for k in (".erb", ".erh")},
            "unsafe_member_paths": unsafe[:20], "zip_crc": crc_result,
            "limitation": "Inventory is not a statement about executed scripts or compatibility",
        }


def inspect(path: Path, crc: bool = False) -> dict:
    if not path.is_file():
        raise ValueError("input must be an existing regular file")
    with path.open("rb") as handle:
        signature = handle.read(6)
    if signature == SIGNATURE_7Z:
        result = inspect_7z(path)
    elif zipfile.is_zipfile(path):
        result = inspect_zip(path, crc)
    else:
        raise ValueError("only ZIP or 7z fixed-header inspection is supported")
    return {"name": path.name, "bytes": path.stat().st_size, "sha256": digest(path), **result}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--crc", action="store_true",
                        help="ZIP only: read members to check CRC, capped at 512 MiB")
    args = parser.parse_args()
    try:
        result = inspect(args.archive, args.crc)
    except (OSError, ValueError, RuntimeError, NotImplementedError, zipfile.BadZipFile) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if result["status"] in {"truncated_or_incomplete_volume", "unsafe_member_paths"} else 0


if __name__ == "__main__":
    raise SystemExit(main())
