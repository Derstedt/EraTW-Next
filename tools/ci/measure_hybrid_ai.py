"""Reproducible local preparation/approved-reuse measurements; never calls a model."""
from __future__ import annotations
import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import platform
import statistics
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.ai.context import Context, Slot, canonical
from tools.ai.library import approve, lookup, make_draft
from tools.content.catalog import Catalog, build


def frame_for(slot, line):
    # Synthetic source-location observation, explicitly NOT actual runtime coverage.
    return {"SessionId": "measurement", "DecisionId": "measurement", "RequestId": 1,
            "Revision": 1, "InputType": "IntValue", "SourceFile": slot.path,
            "SourceLine": line, "FunctionName": slot.function, "Lines": ["Original neutral sentence."],
            "Choices": [], "World": {"Values": []}, "Ended": False, "Error": None, "Receipt": None}


def measure(call, rounds=5, iterations=100):
    call()
    samples = []
    for _ in range(rounds):
        start = time.perf_counter()
        for _ in range(iterations):
            call()
        samples.append((time.perf_counter()-start)*1000/iterations)
    return {"unit": "ms/operation", "iterationsPerRound": iterations,
            "samples": samples, "median": statistics.median(samples)}


def run(bundle: Path | None) -> dict:
    report = {"python": platform.python_version(), "platform": platform.platform(),
              "scope": "context preparation and approved lookup; no network, VM, GPU, tokenizer or LLM",
              "inputTokens": "not measured; UTF-8 bytes are not token counts"}
    with tempfile.TemporaryDirectory(prefix="hybrid-measure-") as temp:
        temp = Path(temp)
        game = temp / "neutral"
        (game / "ERB").mkdir(parents=True)
        (game / "CSV").mkdir()
        (game / "CSV/GameBase.csv").write_text("コード,1\n", encoding="utf-8")
        content = b"@MEASURE\nPRINTL Original neutral sentence.\nINPUT\nRETURN\n"
        (game / "ERB/MAIN.ERB").write_bytes(content)
        db = temp / "neutral.sqlite"
        build(game, db, {})
        catalog = Catalog(db)
        try:
            slot = Slot("ERB/MAIN.ERB", "MEASURE", hashlib.sha256(content).hexdigest(), bake=True)
            frame = frame_for(slot, 3)
            capture = lambda: Context.capture(catalog, frame, slot, namespace="neutral")
            report["neutralCapture"] = measure(capture)
            context = capture()
            draft = make_draft(context, {"text": "The courtyard is quiet.", "cues": []},
                               model="offline-original-fixture", wire="none", baked=True)
            approve(draft, draft["draft_id"], temp / "library")
            report["captureAndApprovedLookup"] = measure(lambda: lookup(capture(), temp / "library"))
            report["neutralPromptUtf8Bytes"] = [len(s.encode()) for s in context.prompt("narration")]
        finally:
            catalog.close()
        if bundle is not None:
            with bundle.open("rb") as stream:
                original = hashlib.file_digest(stream, "sha256").hexdigest()
            db = temp / "private.sqlite"
            summary = build(bundle, db, {})
            catalog = Catalog(db)
            try:
                # Entire real source containers are read by the existing catalog.
                # Only source-bound preparation is measured, never "triggered kojo".
                candidates = catalog.search(kind="kojo", event="300", limit=500)["items"]
                sizes, whole_function_bytes, failures = [], [], {}
                for row in candidates:
                    slot = Slot(row["path"], row["name"], row["revision"],
                                occurrence=row["data"]["occurrence"])
                    try:
                        ctx = Context.capture(catalog, frame_for(slot, row["line"]), slot, namespace="private-audit")
                        sizes.append(sum(len(s.encode()) for s in ctx.prompt("narration")))
                        document = catalog.document(row["path"], row["revision"])
                        whole_function_bytes.append(len(document.data[row["start"]:row["end"]].decode(document.encoding).encode()))
                    except (ValueError, OSError) as exc:
                        failures[type(exc).__name__] = failures.get(type(exc).__name__, 0)+1
                report["realSourcePreparation"] = {
                    "bundleSha256": original, "activeFiles": summary["file_count"],
                    "readErrorsRetained": summary["read_errors"], "buildSeconds": summary["elapsed_seconds"],
                    "candidateCount": len(candidates), "prepared": len(sizes), "failures": failures,
                    "promptBytesMedian": statistics.median(sizes) if sizes else None,
                    "promptBytesMax": max(sizes) if sizes else None,
                    "default32KiBOverBudget": sum(n > 32768 for n in sizes),
                    "unexecutedFunctionUtf8BytesMedian": statistics.median(whole_function_bytes),
                    "unexecutedFunctionUtf8BytesMax": max(whole_function_bytes),
                    "unexecutedFunctionOver32KiB": sum(n > 32768 for n in whole_function_bytes),
                    "selection": "first catalog page, up to 500 event-300 kojo lexical definitions",
                    "claims": "static source binding only; no actual branches, characters, cloud or game"}
            finally:
                catalog.close()
            with bundle.open("rb") as stream:
                report["realSourcePreparation"]["sourceUnchanged"] = hashlib.file_digest(stream, "sha256").hexdigest() == original
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, help="Private ERA ZIP; aggregate numbers only, no source text in output.")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    report = run(args.bundle)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
