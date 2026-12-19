"""Turn a reviewed reusable text artifact into a proposal for existing ERB.

Only complete literal PRINTL statements are replaced. Conditions, commands,
numeric assignments, formatting expressions and control flow remain untouched.
The existing Workspace owns previews, apply, conflicts and recovery.
"""
from __future__ import annotations

from dataclasses import asdict
import re

from tools.authoring.document import AuthoringError, Edit
from tools.authoring.workspace import Workspace
from .context import Slot
from .library import verify_draft


def propose_literal(workspace: Workspace, draft: dict, reviewed_id: str, *,
                    start: int, end: int, encoding: str | None = None) -> dict:
    verify_draft(draft)
    if reviewed_id != draft["draft_id"] or draft["kind"] != "baked":
        raise ValueError("Review an explicit reusable authoring draft before creating an ERB proposal.")
    slot = Slot(**draft["slot"])
    if not slot.bake:
        raise ValueError("This slot is not authorized for reusable authoring.")
    doc = workspace.read(slot.path, encoding)
    if doc.revision != slot.revision:
        raise AuthoringError("conflict", "The reviewed source revision has changed.")
    functions = [f for f in doc.functions() if f["name"].casefold() == slot.function.casefold()
                 and f["occurrence"] == slot.occurrence]
    if (len(functions) != 1 or type(start) is not int or type(end) is not int or
            not functions[0]["start"] < start < end <= functions[0]["end"]):
        raise AuthoringError("range", "Choose complete literal output statements in the bound function.")
    rows = [(a, b, line) for a, b, line in doc.lines() if start <= a < end]
    if not rows or rows[0][0] != start or rows[-1][1] != end:
        raise AuthoringError("range", "Byte selection must cover whole source lines.")
    matches = [re.fullmatch(r"([ \t]*)PRINTL(?:[ \t]+[^\r\n]*)?(?:\r\n|\r|\n)?", line,
                           re.IGNORECASE) for _, _, line in rows]
    if not all(matches):
        raise AuthoringError("scope", "Do not replace conditions, assignments, branches or formatted commands.")
    original = doc.data[start:end].decode(doc.encoding)
    newline = "\r\n" if rows[0][2].endswith("\r\n") else "\r" if rows[0][2].endswith("\r") else "\n"
    text = draft["output"]["text"]
    if "\x00" in text:
        raise ValueError("NUL is not a source text character.")
    # Every physical line gets the literal instruction; generated line breaks
    # can never introduce an assignment, label or command.
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    replacement = "".join(matches[0][1] + "PRINTL " + line + newline for line in lines)
    edit = Edit(start, end, original, replacement)
    proposed = workspace.propose(slot.path, slot.revision, [edit], encoding)
    return {"apply_request": {"operation": "apply", "path": slot.path,
                             "expected_revision": slot.revision, "encoding": encoding,
                             "edits": [asdict(edit)]},
            "diff": proposed.diff, "after_revision": proposed.after_revision,
            "syntax_validation": "not-performed; run the original interpreter in an isolated copy",
            "effects": "proposal-only", "cue_note": "Cue IDs remain in the optional presentation artifact."}
