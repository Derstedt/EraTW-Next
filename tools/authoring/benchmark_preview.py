"""Reproducible full-preview comparison; synthetic data, not game/frame performance."""
from __future__ import annotations

import difflib
import gc
import hashlib
import json
import platform
from pathlib import Path
import subprocess
import statistics
import time
import tracemalloc

from .document import Edit, SourceDocument


def legacy_preview(doc: SourceDocument, edits: list[Edit]) -> tuple[bytes, str]:
    """The previous preview algorithm (393cb400), sharing unchanged edit validation."""
    data = doc.edit(doc.revision, edits)
    after = SourceDocument.load(data, doc.encoding)
    return data, "".join(difflib.unified_diff(doc.text.splitlines(keepends=True),
                         after.text.splitlines(keepends=True), fromfile="before", tofile="after"))


def measure(action, expected: bytes) -> dict:
    data, text = action()
    if data != expected:
        raise AssertionError("Measured implementations disagree on source bytes.")
    times = []
    for _ in range(5):
        gc.collect()
        start = time.perf_counter_ns()
        data, text = action()
        times.append((time.perf_counter_ns() - start) / 1_000_000)
        if data != expected: raise AssertionError("Measured output changed.")
    gc.collect()
    tracemalloc.start()
    data, text = action()
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return {"medianMs": statistics.median(times), "samplesMs": times,
            "tracedPeakBytes": peak, "previewCharacters": len(text),
            "sourceSha256": hashlib.sha256(data).hexdigest()}


def run() -> dict:
    records = []
    for style in ("repeated", "unique"):
        for codec in ("utf-8", "utf-16-le"):
            rows = 190_000
            text = "".join((f"PRINTL original {i:06d}\n" if style == "unique" else
                            "PRINTL original neutral text\n") for i in range(rows))
            bom = b"\xff\xfe" if codec == "utf-16-le" else b""
            # All samples are exactly 4 MiB, including the UTF-16 BOM.
            payload_size = (4 << 20) - len(bom)
            data = bom + text.encode(codec)[:payload_size]
            doc = SourceDocument.load(data, codec)
            doc.revision
            token = "original".encode(codec)
            edits = []
            for index in range(20):
                start = data.find(token, len(bom) + len(data) * (index + 1) // 21)
                edits.append(Edit(start, start + len(token), "original", f"edited{index:02d}"))
            expected = doc.edit(doc.revision, edits)
            def current():
                proposal = doc.propose(doc.revision, edits)
                return proposal.data, proposal.diff
            records.append({"style": style, "codec": codec, "inputBytes": len(data), "edits": len(edits),
                            "legacy": measure(lambda: legacy_preview(doc, edits), expected),
                            "current": measure(current, expected)})
    root = Path(__file__).resolve().parents[2]
    hashes = {name: hashlib.sha256((Path(__file__).parent / name).read_bytes()).hexdigest()
              for name in ("document.py", "preview_diff.py", "benchmark_preview.py")}
    checkout = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True)
    return {"sourceHashes": hashes, "checkoutSha": checkout.stdout.strip() or None,
            "python": platform.python_version(), "platform": platform.platform(), "records": records,
            "scope": "entire preview generation after document load; 5 warmed sequential trials; memory sampled separately; no disk/UI/game performance claim"}


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
