"""Reproducible private sprite audit and complete-package timing; never publish its image directories."""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import platform
import statistics
import sys
import time
import zipfile
from tools.authoring.document import AuthoringError
from .backdrops import load_json
from .pck import Pck
from .source import Bundle, source_hash
from .sprite_assets import SpriteReader, definitions, digest, tables
from .sprites import export


def audit(sources: dict) -> dict:
    started = time.perf_counter()
    summary, errors = {}, []
    with SpriteReader(sources) as reader:
        for label, source in sources.items():
            counts = Counter()
            paths = []
            cursor = ""
            while True:
                result = tables(source, after=cursor, limit=500)
                paths.extend(result["paths"])
                cursor = result["next_after"]
                if cursor is None:
                    break
            counts["tables_total"] = len(paths)
            for path in paths:
                locator = digest(path.encode("utf-8"))
                try:
                    value = definitions(source, path)
                except (AuthoringError, OSError, ValueError) as exc:
                    counts["table_failures"] += 1
                    errors.append({"source": label, "descriptor_sha256": locator,
                                   "entry": None, "code": getattr(exc, "code", "io")})
                    continue
                counts["tables_parsed"] += 1
                counts["definitions"] += len(value["items"])
                counts["declared_frames"] += sum(len(i["frames"]) for i in value["items"])
                counts["optional_definitions"] += sum(i["optional"] for i in value["items"])
                counts["animations"] += sum(i["record"]["data"]["role"] == "animation" for i in value["items"])
                for item in value["items"]:
                    try:
                        info = reader.inspect(label, path, item["entry"])
                        counts["strict_decoded_definitions"] += 1
                        counts["strict_decoded_frames"] += len(info["frames"])
                    except (AuthoringError, OSError, ValueError) as exc:
                        counts["strict_failures"] += 1
                        code = getattr(exc, "code", "io")
                        counts["failure_" + code] += 1
                        errors.append({"source": label, "descriptor_sha256": locator,
                                       "entry": item["entry"], "optional": item["optional"], "code": code})
                        if code == "bounds":
                            try:
                                reader.inspect(label, path, item["entry"], bounds="transparent-pad")
                                counts["explicit_pad_decoded"] += 1
                            except (AuthoringError, OSError, ValueError):
                                counts["explicit_pad_failed"] += 1
            summary[label] = dict(counts)
        reader.verify()
    return {"sources": summary, "failures": errors, "elapsed_seconds": time.perf_counter()-started,
            "runtime_validation": "not-performed", "redistribution_authorized": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--era", type=Path)
    parser.add_argument("--sandbox", type=Path)
    parser.add_argument("--selection", type=Path)
    parser.add_argument("--output", type=Path, required=True, help="New private directory, including image packages")
    parser.add_argument("--samples", type=int, default=3)
    args = parser.parse_args(argv)
    try:
        if args.samples < 1:
            raise AuthoringError("request", "samples must be positive.")
        if not args.era and not args.sandbox:
            raise AuthoringError("request", "Provide a source.")
        # Check before creating anything; an audit must not add files to the game it scans.
        destination = args.output.absolute()
        for path in (args.era, args.sandbox):
            if path is not None and path.is_dir() and destination.resolve().is_relative_to(path.resolve()):
                raise AuthoringError("path", "Keep private evidence outside the original source.")
        destination.mkdir(parents=True, exist_ok=False)
        inputs = {name: path for name, path in (("era", args.era), ("sandbox", args.sandbox)) if path}
        before = {name: source_hash(path) for name, path in inputs.items()}
        with ExitStack() as stack:
            sources = {name: stack.enter_context(Pck(path) if name == "sandbox" else Bundle(path))
                       for name, path in inputs.items()}
            report = audit(sources)
            report["timings"] = []
            if args.selection:
                plan = load_json(args.selection.read_text("utf-8"))
                export(sources, plan, destination/"warmup")
                for number in range(args.samples):
                    result = export(sources, plan, destination/f"sample-{number}")
                    report["timings"].append({k: v for k, v in result.items() if k != "manifest"})
                report["median_export_seconds"] = statistics.median(t["elapsed_seconds"] for t in report["timings"])
        after = {name: source_hash(path) for name, path in inputs.items()}
        if before != after:
            raise AuthoringError("conflict", "Input archive changed during the audit.")
        report["input_sha256"] = before
        report["input_archives_unchanged"] = before == after
        report["environment"] = {"python": platform.python_version(), "system": platform.system(),
                                 "pillow": __import__("PIL").__version__}
        report["code_sha256"] = {p.name: digest(p.read_bytes()) for p in
                                 [Path(__file__), *[Path(__file__).with_name(n) for n in
                                 ("sprites.py", "sprite_assets.py", "readers.py", "raster.py", "pck.py")]]}
        (destination/"audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n",encoding="utf-8")
        print(json.dumps({"report": str(destination/"audit.json"), "sources": report["sources"]}))
        return 1 if report["failures"] else 0
    except (AuthoringError, OSError, ValueError, zipfile.BadZipFile) as exc:
        print(json.dumps({"ok": False, "error": getattr(exc, "code", "io"), "message": str(exc)}))
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
