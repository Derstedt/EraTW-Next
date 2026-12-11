"""Measure local content-tool latency against a real catalog without printing its content."""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import platform
import statistics
import time
from pathlib import Path
from .catalog import Catalog
from .agent import ContentTools


def measure(database: Path, samples: int = 30) -> dict:
    if not 5 <= samples <= 1000:
        raise ValueError("samples must be 5..1000")
    catalog = Catalog(database)
    try:
        workloads = []
        for kind in ("kojo", "map", "interaction", "resource"):
            row = catalog.db.execute(
                "SELECT e.*,f.revision FROM entries e JOIN files f ON e.path=f.path "
                "WHERE kind=? ORDER BY id LIMIT 1", (kind,)).fetchone()
            if row is not None:
                args = {"kind": kind, "limit": 20}
                if row["character"]:
                    args["character"] = row["character"]
                if row["event"]:
                    args["event"] = row["event"]
                workloads.append((kind + "_lookup", "search_content", args))
                workloads.append((kind + "_source", "read_source",
                                  {"id": row["id"], "revision": row["revision"], "byte_limit": 4096}))
        tools, result = ContentTools(catalog), {}
        for label, tool, args in workloads:
            for _ in range(3):
                tools.call(tool, args)
            durations = []
            response_size = 0
            for _ in range(samples):
                start = time.perf_counter()
                value = tools.call(tool, args)
                durations.append((time.perf_counter() - start) * 1000)
                response_size = len(json.dumps(value, ensure_ascii=False).encode())
            ordered = sorted(durations)
            result[label] = {"samples_ms": durations, "median_ms": statistics.median(durations),
                             "p95_ms": ordered[math.ceil(samples * .95) - 1], "max_ms": max(durations),
                             "json_bytes": response_size}
        return {"fingerprint": catalog.meta["fingerprint"], "archive_sha256": catalog.meta["archive_sha256"],
                "platform": platform.platform(), "python": platform.python_version(),
                "warmup": 3, "samples": samples, "workloads": result,
                "catalog_schema_sha256": hashlib.sha256("\\n".join(r[0] for r in catalog.db.execute(
                    "SELECT sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY name")).encode()).hexdigest(),
                "code_sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in Path(__file__).parent.glob("*.py")},
                "scope": "warm in-process tool calls; excludes startup/indexing, transport and model latency"}
    finally:
        catalog.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--samples", type=int, default=30)
    args = parser.parse_args()
    print(json.dumps(measure(args.database, args.samples), ensure_ascii=False, indent=2))
