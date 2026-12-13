#!/usr/bin/env python3
"""Exercise existing Python producers/consumers using temporary neutral data.

The native transport and generator are existing test doubles, NOT a VM or model.
No network, ERB execution, installer, public Schema or cue executor is added.
"""
from __future__ import annotations

import copy
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from tools.authoring.document import AuthoringError
from tools.authoring.workspace import Workspace
from tools.ai.context import live_guard, Slot
from tools.ai.execution import ExecutionSelection, capture_execution
from tools.ai.library import approve
from tools.ai.runtime import HybridRuntime, Policy
from tools.content.catalog import build, Catalog
from tools.player_supplement import PreviewTicket, read_reviewed_supplement
from test_ai_execution import Journal, MAIN, SOURCE
from test_ai_hybrid import GeneratorStub
from verify import load, require


def expect_error(code, operation):
    try:
        operation()
    except AuthoringError as error:
        require(error.code == code, "unexpected rejection code")
    else:
        raise ValueError("expected rejection was not observed")


def exports(folder: Path) -> None:
    author = folder / "author"
    (author / "ERB").mkdir(parents=True)
    original = (HERE / "fixtures/review-note.erb").read_bytes()
    source = author / "ERB/review-note.erb"
    source.write_bytes(original)
    workspace = Workspace(author)  # Read-only source; export is an existing service.
    manifests = {}
    for sign in ("positive", "negative"):
        manifest = load(HERE / f"samples/mod-manifest.{sign}.json")
        output = folder / f"{sign}.zip"
        result = workspace.export(manifest["files"], output, author=manifest["author"],
                                  license_id=manifest["license"], baseline=manifest["baseline"])
        with zipfile.ZipFile(output) as archive:
            require(json.loads(archive.read("manifest.json")) == manifest, "export manifest changed")
            require(archive.read("ERB/review-note.erb") == original, "export bytes changed")
        expect_error("exists", lambda: workspace.export(
            manifest["files"], output, author=manifest["author"],
            license_id=manifest["license"], baseline=manifest["baseline"]))
        require(hashlib.sha256(output.read_bytes()).hexdigest() == result["sha256"],
                "existing export was changed")
        manifests[sign] = manifest
    require(manifests["positive"]["baseline"] == "review-only-B", "positive target changed")
    require(manifests["negative"]["baseline"] != "review-only-B", "negative target lost")
    bad = folder / "bad-revision.zip"
    expect_error("conflict", lambda: workspace.export(
        {"ERB/review-note.erb": "0" * 64}, bad, author="review",
        license_id="NOASSERTION", baseline="review-only-B"))
    require(not bad.exists() and source.read_bytes() == original, "failure changed source or published")
    print("EXPORT_ROUNDTRIP_OK two_labels=true stale_revision=conflict no_clobber=true")
    print("ACTIVATION_NOT_IMPLEMENTED exporter_accepts_both_nonempty_baselines=true")


def consumers(folder: Path) -> None:
    game = folder / "game"
    (game / "ERB").mkdir(parents=True)
    (game / "CSV").mkdir()
    (game / "ERB/KOJO.ERB").write_bytes(SOURCE.encode("utf-8"))
    (game / "ERB/MAIN.ERB").write_bytes(MAIN.encode("utf-8"))
    (game / "CSV/GameBase.csv").write_bytes("コード,1\n".encode("utf-8"))
    revision = hashlib.sha256(SOURCE.encode("utf-8")).hexdigest()
    database = folder / "catalog.sqlite"
    build(game, database, {})
    catalog = Catalog(database)
    try:
        native = Journal(revision)  # Existing transport double, never an interpreter.
        native.frame.update(Ended=False, Error=None, InputControl={"Pending": False})
        native.records[-1]["State"] = copy.deepcopy(native.frame)
        original_frame = copy.deepcopy(native.frame)
        original_records = copy.deepcopy(native.records)
        slot = Slot("ERB/KOJO.ERB", "KOJO_MESSAGE_SEND", revision, coverage="empty")
        selection = ExecutionSelection("s1", 2, 10, 7, 0)

        def capture():
            return capture_execution(native, catalog, native.frame, slot, selection,
                                     namespace="review-only")

        require(capture().execution["coverage"] == "supplementable", "positive context unavailable")
        action = native.frame["Region"]["Action"]
        action.update(After={"Spirit": 20}, FollowingTrainWait=None)
        native.frame["Receipt"] = {"Outcome": "handled", "Progress": "next-wait"}
        expect_error("unsettled", capture)
        native.frame = copy.deepcopy(original_frame)
        native.records[4]["KojoSpans"] = []
        unknown = capture()
        require(unknown.execution["coverage"] == "unknown", "missing provenance was guessed")
        require(native.records[4]["Text"] == original_records[4]["Text"], "literal changed")
        native.records = copy.deepcopy(original_records)
        print("EXECUTION_GATE_OK missing_train_wait=unsettled same_text_without_spans=unknown")

        # Seed an actual temporary approval library via the existing services.
        # Only the generator and native transport are doubles; no API is called.
        text = "An original reviewed supplement."
        generator = GeneratorStub({"text": text, "cues": []})
        library = folder / "reviewed"
        creator = HybridRuntime(native, catalog, Policy("manual", network=True), generator, library)
        generated = creator.step(slot, namespace="review-only", manual=True, execution=selection)
        require(generated["status"] == "generated", "fixture draft not created")
        approve(generated["draft"], generated["draft"]["draft_id"], library)
        reader = HybridRuntime(native, catalog,
                               Policy(mode="offline", max_calls=0, max_total_output_tokens=0),
                               library=library)
        generation = [1]
        ticket = PreviewTicket(selection, live_guard(native.frame), generation[0])

        def ask(operation, **fields):
            if operation == "status":
                require(not fields, "unexpected status fields")
                return {"status": "ready", "policy": asdict(reader.policy)}
            require(operation == "narrate" and fields == {"execution": asdict(selection)},
                    "unexpected operation")
            return reader.step(slot, namespace="review-only", execution=selection)

        adopted = read_reviewed_supplement(ask, native.observe, ticket, lambda: generation[0])
        require(adopted is not None and adopted.text == text, "approved literal unavailable")
        require(set(asdict(adopted)) == {"text", "identity", "ticket"}, "unexpected executable fields")

        def late(operation, **fields):
            response = ask(operation, **fields)
            if operation == "narrate":
                generation[0] += 1
            return response

        require(read_reviewed_supplement(late, native.observe, ticket,
                                        lambda: generation[0]) is None, "late text adopted")
        require(native.frame == original_frame and native.records == original_records,
                "read-only consumption mutated transport fixture")
        require(set(native.commands) == {"history"} and len(generator.calls) == 1,
                "unexpected action or repeated generation")
        print("OFFLINE_CONSUMER_OK approved_literal=true late_generation=rejected native_actions=0")
    finally:
        catalog.close()


def main() -> int:
    try:
        with tempfile.TemporaryDirectory(prefix="pro07-b06-") as temporary:
            folder = Path(temporary)
            exports(folder)
            consumers(folder)
    except (AuthoringError, OSError, ValueError, KeyError, TypeError) as error:
        print("REVIEW_EXERCISE_FAILED " + type(error).__name__, file=sys.stderr)
        return 1
    print("Python service checks passed; native/model are doubles; Schema/VM/cues: NOT RUN.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
