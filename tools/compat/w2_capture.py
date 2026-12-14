#!/usr/bin/env python3
"""Read-only W2 checkpoint capture; no input, save, close or VM writes.

Examples (all input files and reports stay LOCAL):
  python tools/ci/w2_day.py local/assembled-gemuera > local/w2-original.raw
  python tools/compat/w2_capture.py bindings --original-fixture > bindings.json
  python tools/compat/w2_capture.py replay local/w2-original.raw --original-fixture \
      --candidate <actual-candidate-SHA>
  python tools/compat/w2_capture.py record --endpoint local/endpoint.json \
      --source local/independent-game --bindings bindings.json \
      --candidate <actual-candidate-SHA> --engine <actual-upstream-SHA> \
      --mutable save01.sav > local/redacted-capture.json

For record, operate the native menu yourself, then type a stage name on stdin.
Use `attach PATH` after exiting the first process and starting the second;
`done` ends capture; `forced` records a forced stop and immediately fails.
The recorder does not execute stdin as commands. It only calls observe/history.
Use --original-fixture for the repository's neutral fixture, NEVER a real game.
Otherwise supply reviewed field bindings; absent values/units stay unknown.
Bindings use existing NativeWatch Key/Variable/Indices plus a local Unit label.
The optional metadata/report is private QA output, NOT a public wire/save schema.

Replay consumes the existing raw LOCAL w2_day report, not this redacted summary.
Use the producer and collector from the same checked-out candidate. Older reports
without the actual second SHOW_SHOP refusal-confirm remain Partial; regenerate,
never insert a reconstructed wait. This summary is not a #164 comparator input.
Exit 0: checks on the supplied original/native evidence passed, not a game
compatibility certificate. Exit 1: first definite violation. Exit 2: incomplete
observations/prerequisites. Replay does not run a VM. Passive record cannot prove
OS exit/exit code: cold-process verification remains unknown without independent
lifecycle evidence. Never upload raw input reports, scripts, logs or endpoints.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tools.native_client import NativeClient

ENGINE = "ff3ce7e090f33c8f935878765e345e9cf1b8904c"
MAX_BYTES = 32 * 1024 * 1024
MAX_RECORDS = 4096
ROLES = tuple("day time master target area room balance inventory stock energy spirit "
              "affection1 trust1 affection2 trust2 pendingSpirit scheduleDay persistent".split())
REQUIRED = set("day time target balance inventory stock persistent".split())
UNITS = {"day", "minute", "count", "character-index", "location-index",
         "native-currency-unit", "native-state-unit", "unknown"}
VARIABLES = {"DAY", "TIME", "MASTER", "TARGET", "MONEY", "ITEM", "ITEMSTOCK", "FLAG",
             "CFLAG", "BASE", "MAXBASE", "PALAM", "ABL", "EXP", "TALENT", "MAIN_MAP"}
STAGES = (
    "new-title", "new-day", "choose-first-menu", "choose-first",
    "talk-before-settlement", "talk-settled", "purchase-confirm",
    "purchase-before-settlement", "purchase-settled", "refusal-confirm",
    "insufficient-funds-refusal",
    "refusal-returned", "native-save-slots", "saved-yesterday",
    "branch-a-gift-before-settlement", "branch-a-gift-settled", "branch-a-sleep-confirm",
    "branch-a-morning-before-settlement", "branch-a-morning-settled", "cold-title",
    "native-load-slots", "restored-yesterday", "choose-second-menu", "choose-second",
    "branch-b-gift-before-settlement", "branch-b-gift-settled", "branch-b-sleep-confirm",
    "branch-b-morning-before-settlement", "branch-b-morning-settled",
)
NEEDED = {"new-title", "new-day", "choose-first", "purchase-confirm", "purchase-settled",
          "refusal-confirm", "insufficient-funds-refusal", "refusal-returned", "native-save-slots",
          "saved-yesterday", "branch-a-morning-settled", "cold-title", "native-load-slots",
          "restored-yesterday", "choose-second", "branch-b-morning-settled"}
WAIT_TYPES = {"IntValue", "StrValue", "AnyKey", "EnterKey", "Void"}
PROGRESS = {"function-returned", "in-progress", "unconfirmed", "same-wait", "next-wait",
            "rejected-or-failed"}
OUTCOMES = {"handled", "handler-failed", "stale-before-consumption"}
SHA = re.compile(r"^[0-9a-fA-F]{40}$")
SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")


class CaptureError(Exception):
    """Only fixed diagnostics; never interpolate private payloads/paths."""


def require(condition, reason):
    if not condition:
        raise CaptureError(reason)


def integer(value):
    return value if type(value) is int else None


def hashed(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                                    separators=(",", ":")).encode()).hexdigest()


def read_json(path):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, "duplicate-json-key")
            result[key] = value
        return result
    require(path.is_file() and not path.is_symlink(), "regular-local-json-required")
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    require(len(data) <= MAX_BYTES, "input-size-limit")
    # w2_day stdout is one existing marker followed by its JSON report.
    if data.startswith(b"ERATW_W2:"):
        data = data.partition(b" ")[2]
    return json.loads(data, object_pairs_hook=pairs,
                      parse_constant=lambda _: (_ for _ in ()).throw(CaptureError("nonfinite-json")))


def original_bindings():
    from tools.ci import w2_day
    units = {"day": "day", "time": "minute", "target": "character-index",
             "master": "character-index", "area": "location-index", "room": "location-index",
             "balance": "native-currency-unit", "inventory": "count", "stock": "count"}
    return {("persistent" if w["Key"] == "giftRecipient" else w["Key"]):
            {**w, "Unit": units.get(w["Key"], "native-state-unit")}
            for w in w2_day.WATCHES}


def bindings_checked(value):
    require(isinstance(value, dict) and set(value) <= set(ROLES), "invalid-binding-roles")
    keys = set()
    for binding in value.values():
        require(isinstance(binding, dict) and set(binding) == {"Key", "Variable", "Indices", "Unit"},
                "binding-needs-native-watch-and-unit")
        key, variable, indices = (binding[x] for x in ("Key", "Variable", "Indices"))
        require(isinstance(key, str) and 0 < len(key) <= 128 and key not in keys,
                "duplicate-or-invalid-binding-key")
        require(isinstance(variable, str) and re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", variable),
                "binding-needs-variable-not-expression")
        require(isinstance(indices, list) and 1 <= len(indices) <= 3 and
                all(type(i) is int and i >= 0 for i in indices), "invalid-binding-indices")
        require(binding["Unit"] in UNITS, "invalid-binding-unit")
        keys.add(key)
    return value


def source_fingerprint(root, mutable=()):
    """Hash the complete caller-declared content tree, excluding explicit mutable paths.

    No automatic extension exclusions (a .dat file may be a resource). Only
    explicitly named .sav/.log output files may be excluded, never directories.
    Links and source-tree races fail closed; exclusions are included in scope.
    """
    require(root.is_dir() and not root.is_symlink(), "regular-source-directory-required")
    for name in mutable:
        p = Path(name)
        require(not p.is_absolute() and "\\" not in name and ":" not in name and
                all(s not in ("", ".", "..") for s in name.split("/")) and
                p.suffix.lower() in (".sav", ".log") and not (root / p).is_dir(), "invalid-mutable-path")
    rows = []
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        require(not path.is_symlink(), "source-link-refused")
        if relative in mutable:
            continue
        require(path.is_file() or path.is_dir(), "nonregular-content-refused")
        if path.is_file():
            before = path.stat()
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            after = path.stat()
            require((before.st_size, before.st_mtime_ns, before.st_ino) ==
                    (after.st_size, after.st_mtime_ns, after.st_ino), "source-changed-during-read")
            rows.append([relative, before.st_size, digest])
    require(rows, "empty-content-tree")
    return {"sha256": hashed(rows), "fileCount": len(rows), "scope": "tree-minus-explicit-mutable-files",
            "mutableScopeSha256": hashed(sorted(mutable)), "mutablePathCount": len(mutable)}


def values(frame, bindings):
    indexed = {}
    raw = (frame.get("World") or {}).get("Values")
    require(raw is None or isinstance(raw, list), "malformed-native-values")
    for item in raw or []:
        require(isinstance(item, dict) and isinstance(item.get("Key"), str), "malformed-native-watch")
        require(item["Key"] not in indexed, "duplicate-native-watch")
        indexed[item["Key"]] = item
    result = {}
    for role, binding in bindings.items():
        item = indexed.get(binding["Key"], {})
        known = (item.get("Variable") == binding["Variable"] and
                 isinstance(item.get("Indices"), list) and all(type(i) is int for i in item["Indices"]) and
                 item["Indices"] == binding["Indices"] and item.get("Available") is True and
                 not item.get("Error") and type(item.get("Value")) is int)
        result[role] = item["Value"] if known else None
    return result


def h04_binding(role, state, bindings):
    master = state.get("master")
    expected = {"day": ("DAY", [0]), "time": ("TIME", [0]), "area": ("MAIN_MAP", [0]),
                "room": ("CFLAG", [master, 300]), "energy": ("BASE", [master, 0]),
                "spirit": ("BASE", [master, 1])}
    variable, indices = expected[role]
    binding = bindings.get(role, {})
    return None not in indices and binding.get("Variable") == variable and binding.get("Indices") == indices


def safe_input(value):
    # Actual inputs are compared locally below, never copied into the summary.
    kind = ("continue" if value == "" else "integer" if isinstance(value, str) and
            re.fullmatch(r"-?\d{1,19}", value, flags=re.ASCII) else "redacted-or-unavailable")
    return {"kind": kind, "value": None}


class Projection:
    def __init__(self, bindings, withheld=()):
        self.bindings, self.sessions, self.withheld = bindings, {}, set(withheld)

    def session(self, value):
        if not isinstance(value, str) or not value:
            return None
        if value not in self.sessions:
            self.sessions[value] = "session-" + str(len(self.sessions) + 1)
        return self.sessions[value]

    def receipt(self, raw):
        if not isinstance(raw, dict):
            return None
        return {"SessionId": self.session(raw.get("SessionId")),
                "RequestId": integer(raw.get("RequestId")),
                "Revision": integer(raw.get("Revision")),
                "FollowingRequestId": integer(raw.get("FollowingRequestId")),
                "Outcome": raw.get("Outcome") if raw.get("Outcome") in OUTCOMES else None,
                "Progress": raw.get("Progress") if raw.get("Progress") in PROGRESS else None,
                "input": safe_input(raw.get("Value"))}

    def frame(self, raw):
        require(isinstance(raw, dict), "native-frame-required")
        state = values(raw, self.bindings)
        for role in self.withheld:
            state[role] = None
        action = (raw.get("Region") or {}).get("Action") or {}
        def sample(obj):
            if not isinstance(obj, dict):
                return None
            position = obj.get("Position") or {}
            return {"Position": {k: integer(position.get(k)) for k in ("Day", "Time", "Area", "Room")},
                    "Energy": integer(obj.get("Energy")), "Spirit": integer(obj.get("Spirit"))}
        # Do not recursively export: unknown fields may contain private text.
        return {"SessionId": self.session(raw.get("SessionId")),
                "RequestId": integer(raw.get("RequestId")), "Revision": integer(raw.get("Revision")),
                "DecisionId": hashed(raw["DecisionId"]) if isinstance(raw.get("DecisionId"), str) else None,
                "InputType": raw.get("InputType") if raw.get("InputType") in WAIT_TYPES else None,
                "SourceLine": integer(raw.get("SourceLine")),
                "sourceIdentitySha256": hashed([raw.get("SourceFile"), raw.get("FunctionName")]),
                "World": {"CharacterCount": integer((raw.get("World") or {}).get("CharacterCount")),
                          "Values": [{"Key": role, "Value": value, "Available": value is not None}
                                     for role, value in state.items()]},
                "Region": {"Action": {"RequestId": integer(action.get("RequestId")),
                    "Progress": action.get("Progress") if action.get("Progress") in PROGRESS else None,
                    "ReturnValue": integer(action.get("ReturnValue")),
                    "After": sample(action.get("After")),
                    "FollowingTrainWait": sample(action.get("FollowingTrainWait")),
                    "FollowingRequestId": integer(action.get("FollowingRequestId"))} if action else None,
                    "movementPresent": bool((raw.get("Region") or {}).get("Movement"))},
                "Receipt": self.receipt(raw.get("Receipt"))}


def input_chain(report, frames, result, gap, *, original):
    """Bind each semantic edge to its own wait, submission and following receipt.

    This checks the existing LOCAL report, not a new wire protocol. Missing or
    incompatible evidence is Partial; it must not erase valid world observations.
    Passive journal samples lack admission evidence and cannot impersonate submits.
    """
    items = report.get("inputs", [])
    require(isinstance(items, list) and len(items) <= MAX_RECORDS, "input-record-limit")
    complete = True

    def evidence(stage, condition, reason):
        nonlocal complete
        result["checks"].append({"stage": stage, "check": reason, "passed": bool(condition)})
        if not condition:
            complete = False
            gap(stage, reason)
        return bool(condition)

    def request_key(value):
        if (isinstance(value, dict) and isinstance(value.get("SessionId"), str) and
                value["SessionId"] and type(value.get("RequestId")) is int and value["RequestId"] >= 0):
            return value["SessionId"], value["RequestId"]
        return None

    def identity(value):
        key = request_key(value)
        if (key is not None and type(value.get("Revision")) is int and value["Revision"] >= 0 and
                isinstance(value.get("DecisionId"), str) and value["DecisionId"]):
            return (*key, value["Revision"], value["DecisionId"])
        return None

    submissions, negatives = {}, []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            evidence("inputs", False, "submission-object-missing")
            continue
        if "negative" in item:
            negatives.append((index, item))
            continue
        key = request_key(item)
        if key is not None:
            submissions.setdefault(key, []).append((index, item))
        else:
            evidence("inputs", False, "submission-identity-missing")

    positions, used, receipts, previous_index = {}, set(), set(), -1
    for offset, stage in enumerate(STAGES):
        if not evidence(stage, stage in frames, "input-wait-not-observed"):
            continue
        before = frames[stage]
        key = request_key(before)
        wait = identity(before)
        evidence(stage, wait is not None, "input-wait-identity-missing")
        if offset == len(STAGES) - 1:
            continue  # The final wait is observed, not submitted by this route.
        next_stage = STAGES[offset + 1]
        if next_stage not in frames:
            continue
        after = frames[next_stage]
        if next_stage == "cold-title":
            evidence(next_stage, key is not None and request_key(after) is not None and
                     key[0] != after["SessionId"] and after.get("Receipt") is None,
                     "cold-boundary-or-cleared-receipt-unproven")
            continue  # Process exit/restart is NOT an input into the old wait.
        choices = submissions.get(key, [])
        if not evidence(stage, len(choices) == 1, "unique-submission-not-observed"):
            continue
        index, submitted = choices[0]
        used.add(index)
        positions[stage] = index
        evidence(stage, index > previous_index, "submission-order-unproven")
        previous_index = index
        value = submitted.get("value")
        evidence(stage, submitted.get("queued") is True and isinstance(value, str),
                 "submission-admission-or-value-missing")
        # A matching receipt cannot supply missing fields on the submission itself.
        evidence(stage, wait is not None and identity(submitted) == wait, "submission-envelope-mismatch")
        expected_function = None
        if original:
            expected_function = (
                "SYSTEM_TITLE" if stage in ("new-title", "cold-title", "native-load-slots") else
                "TARGET_CHANGE" if stage.endswith("-menu") else
                "SHOW_SHOP" if stage in ("purchase-confirm", "refusal-confirm") else
                "EVENTSHOP" if stage == "native-save-slots" else
                "COM402" if stage.endswith("-sleep-confirm") else
                "EVENTCOMEND" if stage.endswith("-before-settlement") else
                "COM610" if stage == "insufficient-funds-refusal" else "SHOW_USERCOM")
        if before.get("InputType") in ("EnterKey", "AnyKey"):
            evidence(stage, value == "" and not before.get("Choices") and
                     isinstance(before.get("FunctionName"), str) and bool(before["FunctionName"]) and
                     (not original or before["FunctionName"] == expected_function),
                     "continue-wait-source-unproven")
        else:
            options = before.get("Choices")
            options = [c for c in options if isinstance(c, dict) and c.get("Value") == value] if isinstance(options, list) else []
            source = options[0].get("Source") if len(options) == 1 else None
            evidence(stage, before.get("InputType") in ("IntValue", "StrValue") and
                     isinstance(source, dict) and isinstance(source.get("File"), str) and bool(source["File"]) and
                     type(source.get("Line")) is int and source["Line"] > 0 and
                     isinstance(source.get("Function"), str) and bool(source["Function"]) and
                     (not original or source["Function"] == expected_function),
                     "unique-native-candidate-source-unproven")
            if stage in ("purchase-confirm", "refusal-confirm"):
                evidence(stage, before.get("FunctionName") == "SHOW_SHOP" if original else
                         isinstance(before.get("FunctionName"), str) and bool(before["FunctionName"]),
                         "shop-wait-source-unproven")
        receipt = after.get("Receipt")
        if not evidence(stage, isinstance(receipt, dict), "following-receipt-missing"):
            continue
        intent = receipt.get("IntentId")
        bound = (
            wait is not None and identity(receipt) == wait and request_key(after) is not None and
            wait[0] == after["SessionId"] and after["RequestId"] > wait[1] and
            receipt.get("Value") == value and receipt.get("Outcome") == "handled" and
            receipt.get("Progress") == "next-wait" and
            type(receipt.get("FollowingRequestId")) is int and receipt["FollowingRequestId"] == after["RequestId"] and
            type(receipt.get("ObservedRevision")) is int and type(after.get("Revision")) is int and
            before["Revision"] < receipt["ObservedRevision"] <= after["Revision"] and
            isinstance(intent, str) and bool(intent))
        evidence(stage, bound, "wait-submission-receipt-link-unproven")
        evidence(stage, isinstance(intent, str) and intent not in receipts, "receipt-reused-or-unidentified")
        if isinstance(intent, str):
            receipts.add(intent)
    for index, item in enumerate(items):
        if isinstance(item, dict) and "negative" not in item and index not in used:
            evidence("inputs", False, "submission-without-matching-wait")

    # These are deliberate unqueued attempts in the original driver, not steps
    # in the successful input chain. Bind them at the observed intervening wait.
    boundaries = {"purchase-settled": ("purchase-confirm", "1"),
                  "restored-yesterday": ("branch-a-morning-settled", "402")}
    assigned = set()
    for stage, (stale_stage, original_value) in boundaries.items():
        if stage not in positions:
            continue
        prior_stage = STAGES[STAGES.index(stage) - 1]
        lower = positions.get(prior_stage)
        selected = [(i, row) for i, row in negatives
                    if lower is not None and lower < i < positions[stage]]
        if original or selected:
            evidence(stage, len(selected) == 1, "unqueued-old-attempt-not-observed")
        for index, row in selected:
            assigned.add(index)
            stale = frames.get(stale_stage, {})
            old_wait = identity(stale)
            evidence(stage, old_wait is not None and identity(row) == old_wait and
                     request_key(row) != request_key(frames[stage]), "old-attempt-identity-mismatch")
            if original:
                evidence(stage, row.get("value") == original_value, "original-old-attempt-value-mismatch")
            options = stale.get("Choices")
            evidence(stage, row.get("negative") == "old-native-identity" and row.get("queued") is False and
                     isinstance(row.get("value"), str) and isinstance(options, list) and
                     any(isinstance(c, dict) and c.get("Value") == row["value"] for c in options),
                     "old-attempt-not-proven-unqueued")
    for index, _ in negatives:
        if index not in assigned:
            evidence("inputs", False, "old-attempt-boundary-unknown")
    result["inputCoverage"] = ("wait-submission-receipt-chain" if complete else "partial-input-chain")
    return complete


def evaluate(report, bindings, candidate, *, original=False, evidence="replay"):
    """Validate observed invariants, not expected game balances or fixture prices."""
    require(isinstance(report, dict), "report-object-required")
    require(candidate is None or isinstance(candidate, str) and SHA.fullmatch(candidate), "full-candidate-sha-required")
    fixture_stock = (not original and bindings.get("stock", {}).get("Variable") == "FLAG" and
                     bindings["stock"]["Indices"] == [83])
    projection = Projection(bindings, ("stock",) if fixture_stock else ())
    result = {"scope": "w2-read-only-checkpoints", "evidence": evidence,
              "realGameRoute": "not-verified", "stageLabels": "operator-or-input-record-annotations",
              "candidate": {"sha": candidate, "basis": "caller-declared"},
              "engine": {"sha": (report.get("environment") or {}).get("upstreamHead"),
                         "basis": "input-record-not-executable-attestation"},
              "ignoredLegacySourceBaseline": "sourceBaseline" in report,
              "originalFixture": original, "allowedRandom": ["opaque-session-and-decision-identities", "wall-clock"],
              "bindings": {}, "observations": [], "inputs": [], "checks": [], "gaps": []}
    if not isinstance(result["engine"]["sha"], str) or not SHA.fullmatch(result["engine"]["sha"]):
        result["engine"]["sha"] = None
    for role, binding in bindings.items():
        result["bindings"][role] = {"keySha256": hashed(binding["Key"]),
            "Variable": binding["Variable"] if binding["Variable"] in VARIABLES else None,
            "variableSha256": hashed(binding["Variable"]), "Indices": binding["Indices"],
            "Unit": binding["Unit"], "basis": "original-fixture-only" if original else "operator-reviewed-required"}
    def gap(stage, reason):
        item = {"stage": stage, "reason": reason}
        if item not in result["gaps"]:
            result["gaps"].append(item)
    def test(stage, condition, reason, before=None, after=None):
        result["checks"].append({"stage": stage, "check": reason, "passed": bool(condition)})
        if not condition:
            result["firstFailure"] = {"stage": stage, "reason": reason, "before": before, "after": after}
            raise CaptureError(reason)
    raw = report.get("observations")
    require(isinstance(raw, list) and len(raw) <= MAX_RECORDS, "observations-list-or-limit")
    frames, states, last_order, previous = {}, {}, -1, None
    try:
        test("provenance", result["engine"]["sha"] in (None, ENGINE), "fixed-engine")
        if result["engine"]["sha"] is None:
            gap("provenance", "engine-version-unknown")
        if not candidate:
            gap("provenance", "candidate-version-unknown-do-not-use-legacy-sourceBaseline")
        hashes = report.get("sourceHashes")
        content = report.get("content")
        if isinstance(hashes, dict) and hashes and all(isinstance(v, str) and SHA256.fullmatch(v) for v in hashes.values()):
            result["content"] = {"sha256": hashed(hashes), "fileCount": len(hashes), "scope": "recorded-file-set-only"}
        elif isinstance(content, dict) and isinstance(content.get("sha256"), str) and SHA256.fullmatch(content["sha256"]):
            result["content"] = {"sha256": content["sha256"], "scope": "captured-tree-minus-declared-mutable-files",
                                 "fileCount": integer(content.get("fileCount")),
                    "mutablePathCount": integer(content.get("mutablePathCount")),
                    "mutableScopeSha256": content.get("mutableScopeSha256") if
                    isinstance(content.get("mutableScopeSha256"), str) and SHA256.fullmatch(content["mutableScopeSha256"]) else None}
        else:
            result["content"] = None
            gap("provenance", "content-fingerprint-unknown")
        for item in raw:
            require(isinstance(item, dict) and item.get("stage") in STAGES, "unknown-stage")
            stage, frame = item["stage"], item.get("frame")
            require(isinstance(frame, dict), "native-frame-required")
            result["observations"].append({"stage": stage, "frame": projection.frame(frame)})
            order = STAGES.index(stage)
            test(stage, order > last_order, "stage-order-and-uniqueness")
            last_order = order
            test(stage, frame.get("Error") is None and (frame.get("Ended") is None or frame.get("Ended") is False), "no-native-error-or-ended-frame")
            session, request, revision = frame.get("SessionId"), frame.get("RequestId"), frame.get("Revision")
            if not isinstance(session, str) or not session or integer(request) is None or integer(revision) is None:
                gap(stage, "native-wait-identity-unknown")
            elif previous:
                old_session, old_request, old_revision = previous
                if session == old_session:
                    test(stage, request >= old_request and revision >= old_revision, "native-wait-order")
                else:
                    test(stage, stage == "cold-title" and len(projection.sessions) == 2, "cold-session-boundary")
            previous = (session, request, revision) if isinstance(session, str) and integer(request) is not None and integer(revision) is not None else None
            if original:
                test(stage, (frame.get("Region") or {}).get("ProfileId") == "original-neutral-01-W2",
                     "original-source-bound-profile-required")
            if not original:
                test(stage, (frame.get("Region") or {}).get("ProfileId") != "original-neutral-01-W2",
                     "original-fixture-cannot-be-real-game-evidence")
            state = values(frame, bindings)
            if fixture_stock:
                state["stock"] = None
                gap(stage, "fixture-FLAG83-is-not-real-stock-evidence")
            if (frame.get("Region") or {}).get("Status") != "observed":
                gap(stage, "region-observation-unavailable")
            frames[stage], states[stage] = frame, state
            if stage in NEEDED - {"new-title", "cold-title", "native-save-slots", "native-load-slots"}:
                for role in REQUIRED | set(bindings):
                    if state.get(role) is None or bindings.get(role, {}).get("Unit", "unknown") == "unknown":
                        gap(stage, "field-or-unit-unknown:" + role)
            action = (frame.get("Region") or {}).get("Action") or {}
            if stage.endswith("-before-settlement"):
                test(stage, action.get("FollowingTrainWait") is None and action.get("FollowingRequestId") is None,
                     "intermediate-is-not-final")
            if stage.endswith("-settled") or stage == "refusal-returned":
                following = action.get("FollowingTrainWait")
                if not isinstance(following, dict) or integer(action.get("FollowingRequestId")) is None or integer(action.get("FollowingRequestId")) != integer(request):
                    gap(stage, "current-FollowingTrainWait-missing-After-is-not-final")
                else:
                    test(stage, action.get("Progress") == "function-returned", "final-action-return-observed")
                    for raw_key, role in (("Energy", "energy"), ("Spirit", "spirit")):
                        if role in state and state[role] is not None:
                            if not h04_binding(role, state, bindings):
                                gap(stage, "H04-field-source-not-comparable:" + role)
                                continue
                            test(stage, integer(following.get(raw_key)) == state[role], "final-sample:" + role,
                                 state[role], integer(following.get(raw_key)))
                    for raw_key, role in (("Day", "day"), ("Time", "time"), ("Area", "area"), ("Room", "room")):
                        if state.get(role) is not None:
                            if not h04_binding(role, state, bindings):
                                gap(stage, "H04-field-source-not-comparable:" + role)
                                continue
                            test(stage, integer((following.get("Position") or {}).get(raw_key)) == state[role],
                                 "final-position:" + role, state[role], integer((following.get("Position") or {}).get(raw_key)))
                prior = stage.replace("-settled", "-before-settlement")
                if prior in frames:
                    old_action = (frames[prior].get("Region") or {}).get("Action") or {}
                    test(stage, action.get("RequestId") == old_action.get("RequestId") and
                         action.get("Function") == old_action.get("Function"), "same-action-through-settlement")
            if stage in ("insufficient-funds-refusal", "refusal-returned") and "purchase-settled" in states:
                for role, before in states["purchase-settled"].items():
                    after = state.get(role)
                    if before is not None and after is not None:
                        test(stage, before == after, "refusal-unchanged:" + role, before, after)
            if stage == "purchase-settled" and "purchase-confirm" in states:
                before = states["purchase-confirm"]
                if all(s.get(k) is not None for s in (before, state) for k in ("balance", "inventory")):
                    changed = state["inventory"] < before["inventory"] or (state["inventory"] > before["inventory"] and state["balance"] < before["balance"])
                    test(stage, changed, "observed-purchase-or-consumption", before["inventory"], state["inventory"])
            if stage == "refusal-returned" and original:
                test(stage, integer(action.get("ReturnValue")) == 0, "original-refusal-return-value")
            if stage == "restored-yesterday" and "saved-yesterday" in states:
                for role, before in states["saved-yesterday"].items():
                    after = state.get(role)
                    if before is not None and after is not None:
                        test(stage, before == after, "restored-yesterday:" + role, before, after)
                test(stage, frame.get("SessionId") != frames["saved-yesterday"].get("SessionId"), "new-session-after-cold-load")
                before_count = (frames["saved-yesterday"].get("World") or {}).get("CharacterCount")
                after_count = (frame.get("World") or {}).get("CharacterCount")
                if type(before_count) is int and type(after_count) is int:
                    test(stage, before_count == after_count, "restored-character-count", before_count, after_count)
                else:
                    gap(stage, "character-count-unknown")
                region = frame.get("Region")
                if not isinstance(region, dict) or "Action" not in region or "Movement" not in region:
                    gap(stage, "restored-action-movement-unknown")
                else:
                    test(stage, region["Action"] is None and region["Movement"] is None, "no-future-action-or-movement")
            if stage in ("branch-a-morning-settled", "branch-b-morning-settled") and "saved-yesterday" in states:
                day, yesterday = state.get("day"), states["saved-yesterday"].get("day")
                if day is not None and yesterday is not None:
                    test(stage, day > yesterday, "day-advanced", yesterday, day)
            if stage == "choose-second" and "choose-first" in states:
                first, second = states["choose-first"].get("target"), state.get("target")
                if first is not None and second is not None:
                    test(stage, first != second, "different-target", first, second)
            if stage == "branch-b-morning-settled" and "branch-a-morning-settled" in states:
                first, second = states["branch-a-morning-settled"].get("persistent"), state.get("persistent")
                if first is not None and second is not None:
                    test(stage, first != second, "different-persistent-future", first, second)
        test("provenance", report.get("sourceUnchanged") is not False, "source-unchanged")
        for stage in NEEDED - set(frames):
            gap(stage, "checkpoint-not-observed")
        native_inputs = report.get("inputs", [])
        require(isinstance(native_inputs, list) and len(native_inputs) <= MAX_RECORDS, "input-record-limit")
        for item in native_inputs:
            if not isinstance(item, dict):
                continue
            result["inputs"].append({"SessionId": projection.session(item.get("SessionId")),
                "RequestId": integer(item.get("RequestId")), "input": safe_input(item.get("value")),
                "queued": item.get("queued") if type(item.get("queued")) is bool else None,
                "Sequence": integer(item.get("Sequence")),
                "negative": "old-native-identity" if item.get("negative") == "old-native-identity" else None,
                "basis": "input-record-not-settlement"})
        input_chain(report, frames, result, gap, original=original)
        processes = report.get("processes", [])
        require(isinstance(processes, list) and len(processes) <= 2, "malformed-process-records")
        result["processes"] = []
        for p in processes:
            require(isinstance(p, dict), "malformed-process-record")
            test("processes", p.get("forced") is not True, "no-forced-stop")
            test("processes", p.get("exitCode") in (None, 0), "normal-exit")
            marks = p.get("shutdown") or []
            closed = (type(p.get("exitCode")) is int and p["exitCode"] == 0 and p.get("forced") is False and
                      type(p.get("errorLines")) is int and p["errorLines"] == 0 and len(marks) == 1 and isinstance(marks[0], dict) and
                      all(marks[0].get(k) is True for k in ("nativeStopped", "processingStopped", "readerReleased")))
            result["processes"].append({"number": integer(p.get("number")), "closedInInputRecord": closed})
            if not closed:
                gap("processes", "complete-exit-evidence-missing")
        if len(processes) != 2 or [integer(p.get("number")) for p in processes] != [1, 2]:
            gap("processes", "two-ordered-process-exits-not-observed")
        pids = [p.get("pid") for p in processes]
        if len(pids) != 2 or any(type(pid) is not int or pid <= 0 for pid in pids) or len(set(pids)) != 2:
            gap("processes", "two-distinct-process-identities-not-observed")
        if report.get("sourceUnchanged") is not True:
            gap("provenance", "unchanged-content-not-verified")
        if report.get("status") in ("failed", "blocked"):
            gap("input", "input-report-did-not-complete")
    except CaptureError as error:
        if "firstFailure" not in result:
            result["firstFailure"] = {"stage": "structure", "reason": str(error)}
        result["status"] = "failed"
        return result, 1
    result["gaps"].sort(key=lambda item: (STAGES.index(item["stage"]) if item["stage"] in STAGES
                                             else len(STAGES), item["stage"], item["reason"]))
    result["status"] = "partial" if result["gaps"] else "validated-checkpoints"
    return result, 2 if result["gaps"] else 0


def history_inputs(client, response, first, seen, inputs):
    """Consume only the observed journal prefix; discard all private prose immediately."""
    session = response["frame"].get("SessionId")
    total = response.get("journalCount")
    require(type(total) is int and first <= total and total - first <= MAX_RECORDS,
            "history-unavailable-reset-or-limit")
    while first < total:
        limit = min(256, total - first)
        page = client.request("history", first=first, limit=limit)
        records = page.get("records")
        require(page.get("ok") is True and page.get("session") == session and
                isinstance(records, list) and len(records) == limit, "history-prefix-incomplete")
        for index, entry in enumerate(records):
            require(isinstance(entry, dict) and entry.get("SessionId") == session and
                    entry.get("Sequence") == first + index + 1, "history-order-or-session-mismatch")
            receipt = (entry.get("State") or {}).get("Receipt")
            if isinstance(receipt, dict):
                key = (receipt.get("SessionId"), receipt.get("RequestId"), receipt.get("Revision"))
                if key not in seen:
                    require(len(seen) < MAX_RECORDS and receipt.get("SessionId") == session,
                            "receipt-session-or-limit")
                    seen.add(key)
                    inputs.append({"SessionId": session, "RequestId": receipt.get("RequestId"),
                                   "Sequence": entry["Sequence"], "value": receipt.get("Value")})
        first += len(records)
    return first


def record(args, bindings):
    """Operator-paced passive capture. It never owns the game process/lifecycle."""
    root = args.source
    content = source_fingerprint(root, args.mutable)
    report = {"observations": [], "inputs": [], "processes": [], "content": content,
              "environment": {"upstreamHead": args.engine}, "sourceUnchanged": True}
    client = NativeClient(args.endpoint)
    first, seen, failure = 0, set(), None
    def unchanged():
        current = source_fingerprint(root, args.mutable)
        if current != content:
            report["sourceUnchanged"] = False
            report["changedContentFingerprint"] = current["sha256"]
            raise CaptureError("source-changed-stop")
    print("Native menu stays in control. Type a stage, attach PATH, forced, or done.", file=sys.stderr)
    try:
        require(args.engine.lower() == ENGINE, "fixed-engine-required")
        for line in sys.stdin:
            command = line.strip()
            if command == "done":
                break
            if command == "forced":
                report["processes"].append({"number": 1, "forced": True})
                break
            unchanged()
            if command.startswith("attach "):
                client = NativeClient(Path(command[7:]))
                first = 0
                continue
            require(command in STAGES and len(report["observations"]) < len(STAGES), "unknown-or-too-many-checkpoints")
            response = client.observe()
            require(response.get("ok") is True and isinstance(response.get("frame"), dict), "observe-unavailable")
            unchanged()
            report["observations"].append({"stage": command, "frame": response["frame"]})
            _, code = evaluate(report, bindings, args.candidate, original=args.original_fixture,
                               evidence="live-read-only-observe")
            if code == 1:
                break
            first = history_inputs(client, response, first, seen, report["inputs"])
        unchanged()
    except CaptureError as error:
        failure = str(error)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        failure = "native-capture-interrupted-or-unavailable"
    except KeyboardInterrupt:
        failure = "capture-interrupted"
    output, code = evaluate(report, bindings, args.candidate, original=args.original_fixture,
                            evidence="live-read-only-observe")
    output["inputCoverage"] = "native-history-prefix-through-last-checkpoint-not-lifecycle"
    if "changedContentFingerprint" in report:
        output["changedContentFingerprint"] = report["changedContentFingerprint"]
    if failure:
        output.update(status="failed", firstFailure={"stage": "capture", "reason": failure})
        return output, 1
    return output, code


def self_test(path=None):
    """Reuse the existing original fixture decoder example; never label it VM execution."""
    spec = importlib.util.spec_from_file_location("w2_original_driver_checks", ROOT / "tests/fixtures/w2_day/test_driver.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    binding = bindings_checked(original_bindings())
    frame = module.synthetic_frame()
    require(values(frame, binding)["balance"] == 10, "self-test-positive-decode")
    changed = copy.deepcopy(frame)
    changed["World"]["Values"][0]["Available"] = False
    require(values(changed, binding)["day"] is None, "self-test-unavailable-is-not-zero")
    changed = copy.deepcopy(frame)
    changed["World"]["Values"][0]["Value"] = True
    require(values(changed, binding)["day"] is None, "self-test-bool-is-not-integer")
    projection = Projection(binding)
    changed["Lines"] = ["PRIVATE_SENTINEL"]
    changed["Error"] = "PRIVATE_SENTINEL"
    changed["SourceFile"] = "/PRIVATE_SENTINEL/secret.erb"
    changed["UnknownFutureField"] = "PRIVATE_SENTINEL"
    require("PRIVATE_SENTINEL" not in json.dumps(projection.frame(changed)), "self-test-redaction")
    count = 4
    if path:
        base = read_json(path)
        _, code = evaluate(base, binding, "379012bcb1cc0ef6c1db08232b30f41947584849", original=True)
        require(code == 0, "self-test-original-replay-must-pass")
        count += 1
        def mutate(stage, action, expected, reason):
            altered = copy.deepcopy(base)
            f = next(o["frame"] for o in altered["observations"] if o["stage"] == stage)
            action(f)
            result, status = evaluate(altered, binding, "379012bcb1cc0ef6c1db08232b30f41947584849", original=True)
            require(status == expected and reason in json.dumps(result), "self-test-boundary")
        def value(f, key, amount):
            next(v for v in f["World"]["Values"] if v["Key"] == key)["Value"] = amount
        mutate("insufficient-funds-refusal", lambda f: value(f, "balance", 2), 1, "refusal-unchanged:balance")
        mutate("refusal-returned", lambda f: value(f, "time", 436), 1, "final-position:time")
        mutate("talk-settled", lambda f: f["Region"]["Action"].update(FollowingTrainWait=None), 2, "After-is-not-final")
        mutate("restored-yesterday", lambda f: value(f, "giftRecipient", 1), 1, "restored-yesterday:persistent")
        mutate("purchase-settled", lambda f: f["World"]["Values"].pop(8), 2, "field-or-unit-unknown:stock")
        altered = copy.deepcopy(base)
        altered["processes"][0]["forced"] = True
        require(evaluate(altered, binding, None, original=True)[1] == 1, "self-test-forced-stop")
        altered = copy.deepcopy(base)
        altered["sourceUnchanged"] = False
        require(evaluate(altered, binding, None, original=True)[1] == 1, "self-test-source-change")
        require(evaluate(base, binding, None, original=False)[1] == 1, "self-test-original-not-real")
        altered = copy.deepcopy(base)
        altered["processes"][1]["pid"] = altered["processes"][0]["pid"]
        require(evaluate(altered, binding, None, original=True)[1] == 2, "self-test-session-is-not-process")
        # The fixture-only stock slot stays unknown even if a different profile
        # name is supplied. A copied example mapping is not real content evidence.
        altered = copy.deepcopy(base)
        for observation in altered["observations"]:
            observation["frame"]["Region"]["ProfileId"] = "different-profile"
        result, code = evaluate(altered, binding, None)
        stock = next(x for x in result["observations"][1]["frame"]["World"]["Values"] if x["Key"] == "stock")
        require(code == 2 and stock["Value"] is None and stock["Available"] is False, "self-test-fixture-stock-unknown")
        count += 10
        def chain_case(change, stage, reason):
            altered = copy.deepcopy(base)
            change(altered)
            checked, status = evaluate(altered, binding, "379012bcb1cc0ef6c1db08232b30f41947584849",
                                       original=True)
            require(status == 2 and any(g["stage"] == stage and reason in g["reason"]
                                       for g in checked["gaps"]) and
                    len(checked["observations"]) == len(altered["observations"]),
                    "self-test-input-chain-gap-preserves-observations")
        def frame_at(report, stage):
            return next(o["frame"] for o in report["observations"] if o["stage"] == stage)
        def remove_submission(report, stage):
            frame = frame_at(report, stage)
            index = next(i for i, row in enumerate(report["inputs"])
                         if not row.get("negative") and
                         (row.get("SessionId"), row.get("RequestId")) ==
                         (frame["SessionId"], frame["RequestId"]))
            report["inputs"].pop(index)
        def old_attempt(report, index):
            return [row for row in report["inputs"] if row.get("negative")][index]
        def float_revision(row):
            row["Revision"] = float(row["Revision"])
        for change, stage, reason in (
            (lambda r: r["inputs"][0].pop("Revision"), "new-title", "submission-envelope"),
            (lambda r: r["inputs"][0].pop("DecisionId"), "new-title", "submission-envelope"),
            (lambda r: float_revision(r["inputs"][0]), "new-title", "submission-envelope"),
            (lambda r: float_revision(old_attempt(r, 0)), "purchase-settled", "old-attempt-identity"),
            (lambda r: float_revision(old_attempt(r, 1)), "restored-yesterday", "old-attempt-identity"),
            (lambda r: old_attempt(r, 0).update(value="0"), "purchase-settled", "original-old-attempt-value"),
            (lambda r: old_attempt(r, 1).update(value="500"), "restored-yesterday", "original-old-attempt-value"),
            (lambda r: r.update(inputs=r["inputs"][:1]), "new-day", "unique-submission"),
            (lambda r: r.update(inputs=[{}]), "new-title", "unique-submission"),
            (lambda r: remove_submission(r, "refusal-confirm"), "refusal-confirm", "unique-submission"),
            (lambda r: r.update(observations=[o for o in r["observations"] if o["stage"] != "refusal-confirm"]),
             "refusal-confirm", "not-observed"),
            (lambda r: frame_at(r, "insufficient-funds-refusal").update(
                Receipt=copy.deepcopy(frame_at(r, "purchase-before-settlement")["Receipt"])),
             "refusal-confirm", "receipt-link"),
            (lambda r: frame_at(r, "refusal-confirm")["Choices"][0]["Source"].update(Function="TARGET_CHANGE"),
             "refusal-confirm", "candidate-source"),
            (lambda r: r["inputs"].insert(1, copy.deepcopy(r["inputs"][0])), "new-title", "unique-submission"),
            (lambda r: old_attempt(r, 0).update(queued=True), "purchase-settled", "not-proven-unqueued"),
            (lambda r: frame_at(r, "native-load-slots").update(
                Receipt=copy.deepcopy(frame_at(r, "new-day")["Receipt"])),
             "cold-title", "receipt-link"),
        ):
            chain_case(change, stage, reason)
            count += 1
        # Omitting ANY actual submission, not just one middle index, must fail.
        for index, row in enumerate(base["inputs"]):
            if row.get("negative"):
                continue
            altered = copy.deepcopy(base)
            altered["inputs"].pop(index)
            require(evaluate(altered, binding, ENGINE, original=True)[1] == 2,
                    "self-test-each-submission-required")
        count += 1
        require(all(x["input"]["value"] is None for x in
                    evaluate(base, binding, ENGINE, original=True)[0]["inputs"]),
                "self-test-actual-inputs-remain-local")
        count += 1
    with tempfile.TemporaryDirectory(prefix="pro01-capture-check-") as folder:
        source = Path(folder)
        (source / "input.erb").write_bytes(b"original")
        before = source_fingerprint(source, ["save01.sav"])
        (source / "save01.sav").write_bytes(b"not-a-real-save")
        require(source_fingerprint(source, ["save01.sav"]) == before, "self-test-explicit-mutable")
        (source / "input.erb").write_bytes(b"changed!")
        require(source_fingerprint(source, ["save01.sav"]) != before, "self-test-fingerprint-change")
    return {"status": "self-tests-passed", "checks": count + 2,
            "evidence": "synthetic-fixture-and-optional-original-record-replay", "newVmExecuted": False}, 0


def main(argv=None):
    class SafeParser(argparse.ArgumentParser):
        def error(self, message):
            raise CaptureError("invalid-cli-arguments")
    parser = SafeParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="mode", required=True)
    example = sub.add_parser("bindings", help="Print ONLY the original fixture bindings; not real game mappings")
    example.add_argument("--original-fixture", action="store_true", required=True)
    replay = sub.add_parser("replay", help="Check a local existing W2 report; never runs a VM")
    replay.add_argument("report", type=Path)
    capture = sub.add_parser("record", help="Read-only native checkpoint sampling, manual game operation")
    capture.add_argument("--endpoint", type=Path, required=True)
    capture.add_argument("--source", type=Path, required=True, help="Approved independent runtime content tree")
    capture.add_argument("--engine", required=True, help="Actual upstream commit; operator-declared, not guessed")
    capture.add_argument("--mutable", action="append", default=[], help="Explicit relative .sav/.log file only; never a source subtree")
    for command in (replay, capture):
        command.add_argument("--candidate", help="Actual candidate SHA; legacy sourceBaseline is never substituted")
        group = command.add_mutually_exclusive_group(required=True)
        group.add_argument("--original-fixture", action="store_true")
        group.add_argument("--bindings", type=Path, help="Local reviewed role -> NativeWatch + Unit mapping; no private text")
    tests = sub.add_parser("self-test", help="Offline grouped original-frame checks, not native acceptance")
    tests.add_argument("--original-report", type=Path)
    try:
        args = parser.parse_args(argv)
        if args.mode == "bindings":
            output, code = original_bindings(), 0
        elif args.mode == "self-test":
            output, code = self_test(args.original_report)
        else:
            require(args.candidate is None or SHA.fullmatch(args.candidate), "full-candidate-sha-required")
            binding = bindings_checked(original_bindings() if args.original_fixture else read_json(args.bindings))
            if args.mode == "record":
                require(SHA.fullmatch(args.engine), "full-engine-sha-required")
                output, code = record(args, binding)
            else:
                output, code = evaluate(read_json(args.report), binding, args.candidate, original=args.original_fixture)
    except CaptureError as error:
        output, code = {"status": "failed", "reason": str(error)}, 1
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError):
        # JSON, socket, filesystem and remote error messages may contain private
        # paths/text/tokens. Do not print them, even on failure.
        output, code = {"status": "partial", "reason": "local-input-or-native-observation-unavailable"}, 2
    except KeyboardInterrupt:
        output, code = {"status": "failed", "reason": "capture-interrupted"}, 1
    print(json.dumps(output, ensure_ascii=True, sort_keys=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
