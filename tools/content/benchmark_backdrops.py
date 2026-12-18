"""Audit private local inputs and measure explicit backdrop selections; never upload assets."""
from __future__ import annotations
import argparse
import hashlib
import json
import platform
import statistics
import time
import zipfile
from pathlib import Path
from .backdrops import export, load_json
from .pck import Pck
from .raster import RASTER, load_asset
from .source import Bundle
from tools.authoring.document import AuthoringError


def fingerprint(path: Path) -> dict:
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return {"bytes": path.stat().st_size, "sha256": digest}


def run(era: Path, sandbox: Path, output: Path, selection: Path | None = None, samples: int = 3) -> dict:
    """Write aggregate evidence plus private generated packages to a new directory."""
    if not 1 <= samples <= 20:
        raise ValueError("samples must be 1..20")
    import PIL
    inputs = {"era": era, "sandbox_exe": sandbox}
    initial = {label: fingerprint(path) for label, path in inputs.items()}
    output.mkdir(parents=True, exist_ok=False)
    result = {"python": platform.python_version(), "platform": platform.platform(), "pillow": PIL.__version__,
              "input": initial, "gpu_presentation": "not-run", "runtime_vm": "not-run"}
    started = time.perf_counter()
    with zipfile.ZipFile(era) as archive:
        if archive.testzip() is not None:
            raise AuthoringError("zip", "Source archive CRC verification failed.")
        result["zip"] = {"members": len(archive.infolist()), "crc": "pass", "seconds": time.perf_counter() - started}
    with Bundle(era) as era_source, Pck(sandbox) as sandbox_source:
        started = time.perf_counter()
        for name in sandbox_source.names:
            sandbox_source.read(name)
        result["pck"] = {"format": sandbox_source.version, "engine": sandbox_source.engine,
                         "members_md5_verified": len(sandbox_source.names), "seconds": time.perf_counter() - started}
        groups = (
            ("sandbox_backgrounds", sandbox_source, [n for n in sandbox_source.names
                if n.startswith("assets/backgrounds/") and n.endswith(".import")]),
            ("era_images", era_source, [n for n in era_source.names
                if n.startswith("resources/") and Path(n).suffix.lower() in RASTER]),
        )
        for label, source, names in groups:
            started = time.perf_counter()
            sizes, failures = [], []
            for name in names:
                try:
                    image, _ = load_asset(source, name)
                    try:
                        sizes.append(image.size)
                    finally:
                        image.close()
                except (AuthoringError, OSError, ValueError) as error:
                    # IDs permit finding the local file without publishing private paths/content.
                    failures.append({"path_sha256": hashlib.sha256(name.encode()).hexdigest(),
                                     "code": getattr(error, "code", type(error).__name__)})
            result[label] = {"candidates": len(names), "decoded": len(sizes), "failed": len(failures),
                             "failures": failures, "seconds": time.perf_counter() - started,
                             "max_width": max((s[0] for s in sizes), default=0),
                             "max_height": max((s[1] for s in sizes), default=0)}
        if selection is not None:
            plan = load_json(selection.read_text("utf-8"))
            runs = []
            for index in range(samples + 1):
                value = export({"era": era_source, "sandbox": sandbox_source}, plan, output / f"package-{index}")
                value.pop("profile")  # Never put the local absolute path in public evidence.
                runs.append(value)
            result["export"] = {"warmup": runs[0], "runs": runs[1:],
                                "median_seconds": statistics.median(v["elapsed_seconds"] for v in runs[1:]),
                                "scope": "read/decode/encode/fsync/publication, not rendering or VM; caller-supplied bindings"}
    result["input_hashes_unchanged"] = all(fingerprint(path) == initial[label] for label, path in inputs.items())
    result["code_sha256"] = {name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                             for name in ("pck.py", "raster.py", "backdrops.py", "benchmark_backdrops.py")}
    (output / "audit.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--era", type=Path, required=True, help="Read-only ERA ZIP, not a directory")
    parser.add_argument("--sandbox", type=Path, required=True, help="Read-only unpacked EXE/PCK")
    parser.add_argument("--output", type=Path, required=True, help="New private evidence directory")
    parser.add_argument("--selection", type=Path)
    parser.add_argument("--samples", type=int, default=3)
    args = parser.parse_args()
    result = run(args.era, args.sandbox, args.output, args.selection, args.samples)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if (not result["input_hashes_unchanged"] or
                 any(result[k]["failed"] for k in ("sandbox_backgrounds", "era_images"))) else 0


if __name__ == "__main__":
    raise SystemExit(main())
