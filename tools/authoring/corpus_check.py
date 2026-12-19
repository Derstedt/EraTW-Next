"""Read-only private corpus audit. Never exports source text or function names."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import time
import zipfile

from .document import AuthoringError, Edit, SourceDocument


def inspect_archive(path: Path, encoding: str | None = None) -> dict:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    totals = Counter()
    errors: list[dict] = []
    codecs: Counter[str] = Counter()
    timings: list[float] = []
    began = time.perf_counter()
    with zipfile.ZipFile(path) as archive:
        members = [
            member for member in archive.infolist()
            if not member.is_dir()
            and len(member.filename.split("/")) >= 3
            and member.filename.split("/")[1].casefold() == "erb"
            and Path(member.filename).suffix.casefold() in {".erb", ".erh"}
        ]
        if not members:
            raise ValueError("No archive-root/ERB/ active script subtree found.")
        for ordinal, member in enumerate(members):
            started = time.perf_counter()
            try:
                data = archive.read(member)
                document = SourceDocument.load(data, encoding)
                empty = document.propose(document.revision, [])
                full = document.propose(document.revision, [
                    Edit(document.bom_length, len(data), document.text, document.text)
                ])
                if empty.data != data or full.data != data:
                    raise AssertionError("Byte-preserving round trip changed source.")
                symbols = document.functions()
                if any(not document.bom_length <= item["start"] <= item["end"] <= len(data)
                       for item in symbols):
                    raise AssertionError("Lexical index escaped the source byte range.")
                totals["files"] += 1
                totals["bytes"] += len(data)
                totals["lexical_functions"] += len(symbols)
                totals["no_op_roundtrips"] += 2
                codecs[document.encoding + ("+BOM" if document.bom_length else "")] += 1
            except (AuthoringError, UnicodeError, ValueError, AssertionError, zipfile.BadZipFile) as error:
                errors.append({"ordinal": ordinal, "type": type(error).__name__,
                               "code": getattr(error, "code", "audit")})
            timings.append(time.perf_counter() - started)
    ordered = sorted(timings)
    return {
        "scope": "read-only source bytes and lexical navigation; NOT ERB runtime/save compatibility",
        "archive_sha256": digest.hexdigest(), "archive_bytes": path.stat().st_size,
        "selected_files": len(members), "passed": not errors,
        "totals": dict(totals), "encodings": dict(codecs), "errors": errors,
        "elapsed_seconds": time.perf_counter() - began,
        "per_file_p50_ms": ordered[len(ordered)//2]*1000,
        "per_file_p95_ms": ordered[min(len(ordered)-1, int(len(ordered)*.95))]*1000,
        "per_file_max_ms": max(ordered)*1000,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--encoding")
    parser.add_argument("--report", type=Path, help="Write JSON to a file separate from the input archive.")
    args = parser.parse_args()
    result = inspect_archive(args.archive, args.encoding)
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.report is not None:
        # Comparing names alone misses symlinks and hard links. An absent
        # report is normal; other stat failures must not permit truncation.
        try:
            same_archive = args.archive.samefile(args.report)
        except FileNotFoundError:
            same_archive = False
        if same_archive:
            parser.error("--report must not refer to the input archive")
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(text, encoding="utf-8")
    print(text, end="")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
