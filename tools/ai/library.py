"""Human-approved, immutable narration artifacts. Never stores executable actions."""
from __future__ import annotations

from dataclasses import asdict
import os
from pathlib import Path
import tempfile

from tools.authoring.publication import publish_new
from .context import Context, Slot, canonical, digest, parse_json, validate_output

FORMAT = "eratw-approved-narration/1-experimental"


def make_draft(context: Context, output: dict, *, model: str, wire: str, baked: bool = False) -> dict:
    validate_output(output, "narration", context)
    key = context.reuse_key if baked else context.key
    if key is None:
        raise ValueError("This slot has not been authorized for reusable authoring.")
    record = {"format": FORMAT, "key": key, "kind": "baked" if baked else "live",
              "namespace": context.namespace,
              "slot": asdict(context.slot), "output": output,
              "provenance": {"model": model, "wire": wire, "source_revision": context.slot.revision},
              "effects": "none"}
    return {**record, "draft_id": digest(record)}


def verify_draft(draft: dict) -> None:
    fields = {"format", "key", "namespace", "slot", "output", "provenance", "effects", "draft_id", "kind"}
    if not isinstance(draft, dict) or set(draft) != fields:
        raise ValueError("Unknown draft format or fields.")
    if (draft["format"] != FORMAT or draft["effects"] != "none" or
            draft["kind"] not in {"live", "baked"}):
        raise ValueError("Only narration artifacts may be approved here.")
    if any(not isinstance(draft[k], str) or len(draft[k]) != 64 or
           any(c not in "0123456789abcdef" for c in draft[k]) for k in ("key", "draft_id")):
        raise ValueError("Invalid artifact identity.")
    if digest({k: v for k, v in draft.items() if k != "draft_id"}) != draft["draft_id"]:
        raise ValueError("Draft changed after review.")
    slot = Slot(**draft["slot"])
    output = draft["output"]
    if (not isinstance(output, dict) or set(output) != {"text", "cues"} or
            not isinstance(output["text"], str) or not isinstance(output["cues"], list) or
            any(not isinstance(c, str) or c not in slot.cues for c in output["cues"])):
        raise ValueError("An approved narration cannot contain executable effects.")


def approve(draft: dict, reviewed_id: str, directory: Path) -> Path:
    """Explicit local user action, intentionally absent from model tool schemas."""
    verify_draft(draft)
    if reviewed_id != draft["draft_id"]:
        raise ValueError("Approve the exact draft hash that was reviewed.")
    directory = directory.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / (draft["key"] + ".json")
    if destination.exists():
        existing = parse_json(destination.read_text(encoding="utf-8"))
        if canonical(existing) == canonical(draft):
            return destination
        raise FileExistsError("A different approved artifact already occupies this binding.")
    descriptor, name = tempfile.mkstemp(prefix=".narration-", dir=directory)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(canonical(draft) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        publish_new(temporary, destination)
        return destination
    finally:
        temporary.unlink(missing_ok=True)


def lookup(context: Context, directory: Path) -> dict | None:
    for key, kind in ((context.reuse_key, "baked"), (context.key, "live")):
        if key is None:
            continue
        path = directory / (key + ".json")
        try:
            draft = parse_json(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue
        verify_draft(draft)
        if draft["key"] != key or draft["namespace"] != context.namespace or draft["kind"] != kind:
            raise ValueError("Artifact scope differs from this binding.")
        if canonical(draft["slot"]) != canonical(asdict(context.slot)):
            raise ValueError("Artifact source/permission binding differs.")
        return validate_output(draft["output"], "narration", context)
    return None
