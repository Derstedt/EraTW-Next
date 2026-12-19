"""Reproducible authoring workload; no game code, no machine-independent speed claims."""
from __future__ import annotations

import argparse
import json
import platform
from pathlib import Path
import statistics
import sys
import tempfile
import time
import tracemalloc

from .document import Edit, SourceDocument
from .workspace import Workspace


def source_at_least(size: int) -> bytes:
    lines = []
    total = 0
    index = 0
    while total < size:
        block = f"@EVENT_{index}\r\nIF FLAG:0\r\nPRINTFORM 例子{index}🙂\r\nENDIF\r\n".encode()
        lines.append(block)
        total += len(block)
        index += 1
    return b"\xef\xbb\xbf" + b"".join(lines)


def run() -> dict:
    samples = []
    for size in (128*1024, 1024*1024, 4*1024*1024):
        data = source_at_least(size)
        decode, index, proposal = [], [], []
        for repetition in range(5):
            start = time.perf_counter()
            document = SourceDocument.load(data)
            _ = document.revision
            decode.append((time.perf_counter() - start)*1000)
            start = time.perf_counter()
            functions = document.functions()
            index.append((time.perf_counter() - start)*1000)
            # Distributed, real edits to arbitrary source ranges, not a no-op benchmark.
            edits = []
            for item in functions[::max(1, len(functions)//20)][:20]:
                start_byte = item["start"] + 1
                name = item["name"]
                edits.append(Edit(start_byte, start_byte+len(name), name, name+"_EDIT"))
            start = time.perf_counter()
            result = document.propose(document.revision, edits)
            proposal.append((time.perf_counter() - start)*1000)
            assert result.changed and result.data.count(b"_EDIT") == len(edits)
        tracemalloc.start()
        document = SourceDocument.load(data)
        functions = document.functions()
        result = document.propose(document.revision, edits)
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        samples.append({
            "bytes": len(data), "functions": len(functions), "edits": len(edits),
            "repetitions": 5, "first_iteration_is_not_os_cold_cache": True,
            "decode_hash_ms": decode, "index_ms": index, "propose_diff_ms": proposal,
            "median_decode_hash_ms": statistics.median(decode),
            "median_index_ms": statistics.median(index),
            "median_propose_diff_ms": statistics.median(proposal),
            "separate_tracemalloc_peak_bytes": peak
        })
    writes = []
    with tempfile.TemporaryDirectory() as name:
        root = Path(name)
        data = source_at_least(128*1024)
        (root/"demo.erb").write_bytes(data)
        workspace = Workspace(root, writable=True)
        for _ in range(10):
            document = workspace.read("demo.erb")
            first = document.functions()[0]
            start = time.perf_counter()
            written = workspace.apply("demo.erb", document.revision,
                                      [Edit(first["start"], first["start"], "", "; edit\r\n")])
            workspace.restore("demo.erb", written["revision"], document.revision)
            writes.append((time.perf_counter()-start)*1000)
            assert (root/"demo.erb").read_bytes() == data
    return {
        "scope": "authoring only; no .NET bridge, Godot FPS or ERB interpreter measurements",
        "python": sys.version, "platform": platform.platform(), "samples": samples,
        "apply_backup_restore_128KiB_ms": writes,
        "median_apply_backup_restore_128KiB_ms": statistics.median(writes),
        "notes": ["Timing repetitions exclude tracemalloc; memory is measured in a separate pass.",
                  "Filesystem latency is this ephemeral environment, not a Windows desktop promise.",
                  "No regression percentage: this is the first measured implementation baseline."]
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    result = run()
    text = json.dumps(result, ensure_ascii=False, indent=2)+"\n"
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(text, encoding="utf-8")
    print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
