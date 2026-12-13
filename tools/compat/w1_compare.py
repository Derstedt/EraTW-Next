#!/usr/bin/env python3
"""Read-only H04/W1 snapshot comparison, not a Skia or full H06 certificate.

Consume the existing h04-original-samples.json report. An example may also be
wrapped in NativeClient.observe()'s {"frame": ...} response. No VM changes,
recorder, public schema, network, or game execution are involved.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any

STAGES = ("map", "journey", "settled", "restored")
WAIT_FIELDS = ("InputType", "EngineState", "FunctionName", "TimeoutMs", "Ended", "Error")
MAX_BYTES = 8 * 1024 * 1024
SCOPE = "h04-four-region-snapshots-only"
LIMITS = [
    "Self-comparison proves only the comparator, not an independent old engine.",
    "The four named examples are checkpoints, not a complete chronological log.",
    "Original inputs, complete semantic waits/output history, H07 authors/voices, "
    "inventory, save identity and a trusted old-engine/configuration baseline are not certified.",
    "Only opaque identity randomness is normalized; game RNG is not guessed or relaxed.",
]
MISSING = object()
# Only program-known vocabulary may appear verbatim in a diagnostic value.
PUBLIC_WORDS = frozenset((
    "observed", "unavailable", "in-progress", "arrived", "interrupted-or-diverted",
    "function-returned", "not-evaluated", "advertised", "exit", "target", "command",
    "BASE", "CFLAG", "native-base-unit", "native-affection-unit", "native-trust-unit",
    "SKIP_MOVE", "COM300", "COM400", "CAN_MOVE", "MAP_CAN_MOVE", "COM_ABLE300",
    "present", "object", "int", "str", "bool", "list", "SHA256",
))


class EvidenceError(Exception):
    """A safe diagnostic; never embed a file path or input in the message."""

    def __init__(self, path: str, reason: str, expected: Any, actual: Any = MISSING):
        super().__init__(reason)
        self.path, self.reason = path, reason
        self.expected, self.actual = expected, actual


def safe(value: Any) -> Any:
    """Describe sensitive values without printing text, source names or endpoints."""
    if value is MISSING:
        return {"missing": True}
    if value is None or type(value) in (int, bool):
        return value
    if isinstance(value, str):
        if value in PUBLIC_WORDS:
            return value
        return {"redacted": "string", "length": len(value),
                "sha256": hashlib.sha256(value.encode("utf-8", errors="surrogatepass")).hexdigest()[:16]}
    if isinstance(value, (dict, list)):
        return {"type": type(value).__name__, "length": len(value)}
    return {"type": type(value).__name__}


def record(value: Any, keys: str, path: str) -> dict:
    if not isinstance(value, dict):
        raise EvidenceError(path, "object-required", "object", value)
    names = keys.split()
    for key in names:
        if key not in value:
            raise EvidenceError(f"{path}.{key}", "required-field-missing", "present")
    # Unknown Region fields might change the meaning: do not silently declare
    # a new producer compatible. Top-level report/frame metadata is separate.
    if set(value) != set(names):
        raise EvidenceError(path, "unsupported-fields", "documented H04 fields", value)
    return value


def scalar(value: Any, kind: type, path: str, *, nullable: bool = False) -> Any:
    if nullable and value is None:
        return None
    if type(value) is not kind:
        raise EvidenceError(path, "value-type-or-evidence-missing", kind.__name__, value)
    return value


def text(value: Any, path: str, *, nullable: bool = False) -> Any:
    value = scalar(value, str, path, nullable=nullable)
    if value is not None:
        try:
            value.encode("utf-8")
        except UnicodeError:
            raise EvidenceError(path, "invalid-unicode", "UTF-8 text") from None
    return value


def nonempty(value: Any, path: str) -> str:
    value = text(value, path)
    if not value.strip():
        raise EvidenceError(path, "empty-evidence", "nonempty string", value)
    return value


def number(value: Any, path: str, *, nullable: bool = False) -> Any:
    return scalar(value, int, path, nullable=nullable)


def array(value: Any, path: str) -> list:
    return scalar(value, list, path)


def position(value: Any, path: str) -> dict:
    obj = record(value, "Area Room Name Day Time", path)
    return {k: text(obj[k], f"{path}.{k}", nullable=True) if k == "Name"
            else number(obj[k], f"{path}.{k}") for k in ("Area", "Room", "Day", "Time", "Name")}


def sample(value: Any, path: str) -> dict:
    obj = record(value, "Position Energy Spirit", path)
    return {"Position": position(obj["Position"], path + ".Position"),
            "Energy": number(obj["Energy"], path + ".Energy"),
            "Spirit": number(obj["Spirit"], path + ".Spirit")}


class Projection:
    """An in-process view of existing DTOs, never a persisted protocol."""

    def __init__(self) -> None:
        self.sources: dict[str, tuple[str, str]] = {}
        self.sessions: dict[str, int] = {}
        self.requests: dict[tuple[str, int], int] = {}
        self.profiles: set[str] = set()
        self.return_gaps: list[str] = []

    def request(self, session: str, value: Any, path: str) -> int:
        n = number(value, path)
        if n < 0:
            raise EvidenceError(path, "waiting-request-required", "nonnegative request", n)
        return self.requests.setdefault((session, n), len(self.requests))

    def source(self, value: Any, path: str) -> dict:
        obj = record(value, "File Line Function Revision", path)
        file = nonempty(obj["File"], path + ".File").replace("\\", "/")
        if file.startswith("/") or ":" in file or any(p in ("", ".", "..") for p in file.split("/")):
            raise EvidenceError(path + ".File", "relative-source-required", "relative source", file)
        revision = text(obj["Revision"], path + ".Revision")
        if re.fullmatch(r"[0-9a-fA-F]{64}", revision) is None:
            raise EvidenceError(path + ".Revision", "source-revision-required", "SHA256", revision)
        revision = revision.lower()
        previous = self.sources.setdefault(file, (revision, path + ".Revision"))
        if previous[0] != revision:
            raise EvidenceError(path + ".Revision", "mixed-source-baseline", previous[0], revision)
        line = number(obj["Line"], path + ".Line")
        if line < 1:
            raise EvidenceError(path + ".Line", "source-location-required", "positive line", line)
        return {"File": file, "Revision": revision, "Line": line,
                "Function": nonempty(obj["Function"], path + ".Function")}

    def field(self, value: Any, path: str) -> dict:
        obj = record(value, "Variable Indices Value Unit Source Unknown", path)
        indices = [number(n, f"{path}.Indices[{i}]")
                   for i, n in enumerate(array(obj["Indices"], path + ".Indices"))]
        if not indices or obj["Unknown"] is not None:
            raise EvidenceError(path, "field-evidence-unavailable", "observed indexed field", obj["Unknown"])
        return {"Variable": nonempty(obj["Variable"], path + ".Variable"), "Indices": indices,
                "Value": number(obj["Value"], path + ".Value"),
                "Unit": nonempty(obj["Unit"], path + ".Unit"),
                "Source": self.source(obj["Source"], path + ".Source"), "Unknown": None}

    def action(self, value: Any, path: str, session: str, frame_request: int) -> Any:
        if value is None:
            return None
        obj = record(value, "Function RequestId Destination Before After ReturnValue Progress "
                     "Source FollowingTrainWait FollowingRequestId", path)
        request = self.request(session, obj["RequestId"], path + ".RequestId")
        following = obj["FollowingRequestId"]
        if (following is None) != (obj["FollowingTrainWait"] is None):
            raise EvidenceError(path + ".FollowingRequestId", "unpaired-settlement-evidence", "paired wait and request", following)
        if obj["RequestId"] > frame_request:
            raise EvidenceError(path + ".RequestId", "future-request", "request not after observation", obj["RequestId"])
        if following is not None:
            self.request(session, following, path + ".FollowingRequestId")
            if not obj["RequestId"] < following <= frame_request:
                raise EvidenceError(path + ".FollowingRequestId", "invalid-settlement-link", "later observed request", following)
        progress = text(obj["Progress"], path + ".Progress")
        if progress not in {"in-progress", "function-returned", "arrived", "interrupted-or-diverted"}:
            raise EvidenceError(path + ".Progress", "unsupported-progress", "known H04 progress", progress)
        if progress != "in-progress" and obj["After"] is None:
            self.return_gaps.append(path + ".After")
        # Progress comes before After so an arrival mislabel is located at the
        # stage itself, rather than hidden by the absent completion sample.
        return {"Function": nonempty(obj["Function"], path + ".Function"),
                "Destination": number(obj["Destination"], path + ".Destination", nullable=True),
                "Progress": progress, "Before": sample(obj["Before"], path + ".Before"),
                "After": None if obj["After"] is None else sample(obj["After"], path + ".After"),
                "ReturnValue": number(obj["ReturnValue"], path + ".ReturnValue", nullable=True),
                "FollowingTrainWait": None if following is None else sample(obj["FollowingTrainWait"], path + ".FollowingTrainWait"),
                "Source": self.source(obj["Source"], path + ".Source"),
                "RequestId": request, "FollowingRequestId": None if following is None else self.requests[(session, following)]}

    def frame(self, value: Any, stage: str) -> dict:
        path = "$.examples." + stage
        if isinstance(value, dict) and "frame" in value:
            # NativeClient.observe response, not a new recording format.
            if "Region" in value or value.get("ok", True) is not True:
                raise EvidenceError(path, "ambiguous-or-failed-observation", "one successful frame", value)
            value = value["frame"]
        if not isinstance(value, dict):
            raise EvidenceError(path, "frame-required", "frame", value)
        for key in ("SessionId", "RequestId", "Revision", "DecisionId", "Region"):
            if key not in value:
                raise EvidenceError(path + "." + key, "required-field-missing", "present")
        session = nonempty(value["SessionId"], path + ".SessionId")
        epoch = self.sessions.setdefault(session, len(self.sessions))
        request = self.request(session, value["RequestId"], path + ".RequestId")
        number(value["Revision"], path + ".Revision")
        nonempty(value["DecisionId"], path + ".DecisionId")
        path += ".Region"
        r = record(value["Region"], "Status ProfileId Error Current Layout Tiles Gates Candidates "
                   "People Presentation Movement Action MapPage MapTitle MapMode", path)
        if r["Status"] != "observed" or r["Error"] is not None:
            raise EvidenceError(path + ".Status", "region-not-observed", "observed", r["Status"])
        self.profiles.add(nonempty(r["ProfileId"], path + ".ProfileId"))
        # Resolve opaque person IDs through the actual visible roster, never
        # through a displayed name, NO alone, or a guessed GUID suffix.
        people, identities, slots = [], {}, set()
        for i, person in enumerate(array(r["People"], path + ".People")):
            p = f"{path}.People[{i}]"
            person = record(person, "Id Index Number Name IsTarget Fields", p)
            identity = nonempty(person["Id"], p + ".Id")
            slot = number(person["Index"], p + ".Index")
            no = number(person["Number"], p + ".Number")
            if slot < 0 or identity in identities or slot in slots:
                raise EvidenceError(p, "ambiguous-character-identity", "unique visible slot/id", slot)
            identities[identity] = [slot, no]
            slots.add(slot)
            fields = [self.field(f, f"{p}.Fields[{j}]") for j, f in enumerate(array(person["Fields"], p + ".Fields"))]
            field_keys = [(f["Variable"], tuple(f["Indices"])) for f in fields]
            if len(set(field_keys)) != len(field_keys):
                raise EvidenceError(p + ".Fields", "duplicate-field", "unique variable and indices")
            # Attribute enumeration is not narrative/menu order.
            fields.sort(key=lambda f: (f["Variable"], f["Indices"]))
            people.append({"Index": slot, "Number": no,
                           "IsTarget": scalar(person["IsTarget"], bool, p + ".IsTarget"),
                           "Name": text(person["Name"], p + ".Name", nullable=True), "Fields": fields})
        if not people or not any(p["Fields"] for p in people):
            raise EvidenceError(path + ".People", "visible-state-evidence-missing", "visible people and fields", people)
        movement = self.action(r["Movement"], path + ".Movement", session, value["RequestId"])
        action = self.action(r["Action"], path + ".Action", session, value["RequestId"])
        if stage == "journey" and (movement is None or action is None):
            raise EvidenceError(path + ".Movement", "journey-evidence-missing", "movement and action", movement)
        if stage == "settled":
            if action is not None and action["After"] is None:
                raise EvidenceError(path + ".Action.After", "return-evidence-missing", "observed return sample", None)
            if action is None or action["FollowingTrainWait"] is None:
                raise EvidenceError(path + ".Action.FollowingTrainWait", "settlement-evidence-missing", "actual training wait", None)
            if action["FollowingRequestId"] != request:
                raise EvidenceError(path + ".Action.FollowingRequestId", "not-first-training-wait", request, action["FollowingRequestId"])
        candidates = []
        seen_choices = set()
        for i, c in enumerate(array(r["Candidates"], path + ".Candidates")):
            p = f"{path}.Candidates[{i}]"
            c = record(c, "Id ChoiceIndex Value Label Kind Area Room Character Unambiguous Availability Source Unknown", p)
            nonempty(c["Id"], p + ".Id")
            item = {k: number(c[k], p + "." + k, nullable=k != "ChoiceIndex") for k in ("ChoiceIndex", "Area", "Room", "Character")}
            if item["ChoiceIndex"] < 0 or item["ChoiceIndex"] in seen_choices:
                raise EvidenceError(p + ".ChoiceIndex", "duplicate-or-invalid-choice", "unique menu ordinal", item["ChoiceIndex"])
            seen_choices.add(item["ChoiceIndex"])
            item.update({k: text(c[k], p + "." + k, nullable=k == "Unknown") for k in ("Value", "Label", "Kind", "Availability", "Unknown")})
            item["Unambiguous"] = scalar(c["Unambiguous"], bool, p + ".Unambiguous")
            item["Source"] = self.source(c["Source"], p + ".Source")
            candidates.append(item)
        presentation = []
        for i, row in enumerate(array(r["Presentation"], path + ".Presentation")):
            p = f"{path}.Presentation[{i}]"
            row = record(row, "Kind PersonId Lines Source", p)
            identity = text(row["PersonId"], p + ".PersonId", nullable=True)
            if identity is not None and identity not in identities:
                raise EvidenceError(p + ".PersonId", "unresolved-visible-person", "visible roster identity", identity)
            presentation.append({"Kind": nonempty(row["Kind"], p + ".Kind"),
                                 "PersonId": None if identity is None else identities[identity],
                                 "Lines": [text(s, f"{p}.Lines[{j}]") for j, s in enumerate(array(row["Lines"], p + ".Lines"))],
                                 "Source": self.source(row["Source"], p + ".Source")})
        tiles, gates = [], []
        for kind, keys, destination in (("Tiles", "Area Room Name Row Column Value Source", tiles),
                                        ("Gates", "Area From To Actor Kind Result Source", gates)):
            for i, entry in enumerate(array(r[kind], path + "." + kind)):
                p = f"{path}.{kind}[{i}]"
                entry = record(entry, keys, p)
                out = {}
                for key in keys.split():
                    v = entry[key]
                    if key == "Source":
                        out[key] = self.source(v, p + ".Source")
                    elif key in ("Name", "Value", "Kind"):
                        out[key] = text(v, p + "." + key, nullable=key == "Name")
                    else:
                        out[key] = number(v, p + "." + key, nullable=key in ("Actor", "Result"))
                destination.append(out)
        if stage == "map" and (not candidates or not tiles):
            raise EvidenceError(path, "map-route-evidence-missing", "map candidates and tiles")
        region = {"Movement": movement, "Action": action,
                  "Current": position(r["Current"], path + ".Current"),
                  "People": people, "Candidates": candidates, "Gates": gates,
                  "Presentation": presentation, "Tiles": tiles,
                  "Layout": [text(s, f"{path}.Layout[{i}]") for i, s in enumerate(array(r["Layout"], path + ".Layout"))],
                  "MapPage": number(r["MapPage"], path + ".MapPage", nullable=True),
                  "MapTitle": text(r["MapTitle"], path + ".MapTitle", nullable=True),
                  "MapMode": text(r["MapMode"], path + ".MapMode", nullable=True)}
        wait = dict.fromkeys(WAIT_FIELDS)
        if any(k in value for k in WAIT_FIELDS):
            for key in WAIT_FIELDS:
                if key not in value:
                    raise EvidenceError(f"$.examples.{stage}.{key}", "required-wait-field-missing", "present")
                kind = int if key == "TimeoutMs" else bool if key == "Ended" else str
                wait[key] = scalar(value[key], kind, f"$.examples.{stage}.{key}", nullable=key == "Error")
            if wait["Ended"] or wait["Error"] is not None or not wait["InputType"] or not wait["EngineState"]:
                raise EvidenceError(f"$.examples.{stage}", "not-a-live-wait", "live native waiting evidence")
        return {"Region": region, **wait, "SessionId": epoch, "RequestId": request}

    def document(self, doc: Any) -> dict:
        if not isinstance(doc, dict):
            raise EvidenceError("$", "report-required", "H04 report", doc)
        for key in ("scope", "base_commit", "producer", "examples"):
            if key not in doc:
                raise EvidenceError("$." + key, "required-field-missing", "present")
        nonempty(doc["scope"], "$.scope")
        nonempty(doc["producer"], "$.producer")
        base = text(doc["base_commit"], "$.base_commit")
        if re.fullmatch(r"[0-9a-fA-F]{40}", base) is None:
            raise EvidenceError("$.base_commit", "exact-baseline-required", "full commit SHA", base)
        examples = record(doc["examples"], " ".join(STAGES), "$.examples")
        result = {stage: self.frame(examples[stage], stage) for stage in STAGES}
        if len(self.profiles) != 1:
            raise EvidenceError("$.examples", "mixed-profiles", "one version-bound profile")
        return {"base_commit": base.lower(), "examples": result}


def first_difference(a: Any, b: Any, path: str) -> tuple | None:
    if type(a) is not type(b):
        return path, a, b
    if isinstance(a, dict):
        for key in a:
            found = first_difference(a[key], b[key], path + "." + key)
            if found:
                return found
    elif isinstance(a, list):
        for i, (left, right) in enumerate(zip(a, b)):
            found = first_difference(left, right, f"{path}[{i}]")
            if found:
                return found
        if len(a) != len(b):
            return path + ".length", len(a), len(b)
    elif a != b:
        return path, a, b
    return None


def result(code: int, reason: str, path: str = "$", expected: Any = MISSING,
           actual: Any = MISSING, *, side: str | None = None) -> dict:
    stage = next((s for s in STAGES if path.startswith("$.examples." + s + ".")), None)
    return {"exit_code": code, "status": ("consistent", "different", "incomparable")[code],
            "scope": SCOPE, "reason": reason,
            "first_difference": None if code == 0 else {"path": path, "expected": safe(expected), "actual": safe(actual)},
            "context": {"stage": stage, "input": side, "path_space": "normalized existing H04 fields",
                        "identity_policy": "session/request association; person slot+NO; no GUID equality"},
            "limitations": LIMITS}


def compare_documents(reference: Any, candidate: Any) -> dict:
    projections, documents = [], []
    for side, doc in (("reference", reference), ("candidate", candidate)):
        projection = Projection()
        try:
            normalized = projection.document(doc)
        except EvidenceError as error:
            return result(2, error.reason, error.path, error.expected, error.actual, side=side)
        projections.append(projection)
        documents.append(normalized)
    left, right = projections
    a, b = documents
    if a["base_commit"] != b["base_commit"]:
        return result(2, "incompatible-baseline", "$.base_commit", a["base_commit"], b["base_commit"])
    if left.profiles != right.profiles:
        return result(2, "incompatible-profile", "$.examples.map.Region.ProfileId",
                      next(iter(left.profiles)), next(iter(right.profiles)))
    if left.sources.keys() != right.sources.keys():
        return result(2, "incompatible-source-coverage", "$.examples",
                      json.dumps(sorted(left.sources)), json.dumps(sorted(right.sources)))
    for file, (revision, path) in left.sources.items():
        if revision != right.sources[file][0]:
            return result(2, "incompatible-source-revision", path, revision, right.sources[file][0])
    for stage in STAGES:
        x, y = (d["examples"][stage]["InputType"] for d in documents)
        if (x is None) != (y is None):
            return result(2, "incompatible-wait-coverage", f"$.examples.{stage}.InputType", x, y)
    # Different chosen routes/command preconditions are not a same-input test.
    # These are already-observed entry facts; never infer them from button text.
    for stage, kind in (("journey", "Movement"), ("settled", "Action")):
        x, y = (d["examples"][stage]["Region"][kind] for d in documents)
        for key in ("Function", "Destination", "Before"):
            entry = [x[key], y[key]]
            if key == "Before":
                # Names are presentation, not location identity or preconditions.
                entry = [dict(v, Position={k: n for k, n in v["Position"].items() if k != "Name"}) for v in entry]
            found = first_difference(*entry, f"$.examples.{stage}.Region.{kind}.{key}")
            if found:
                return result(2, "different-route-action-or-start", *found)
    found = first_difference(a["examples"], b["examples"], "$.examples")
    if found:
        outcome = result(1, "observed-value-differs", *found)
        stage = outcome["context"]["stage"]
        if stage:
            for side, doc in zip(("reference", "candidate"), documents):
                region = doc["examples"][stage]["Region"]
                outcome["context"][side] = {
                    "position": {k: v for k, v in region["Current"].items() if k != "Name"},
                    "movement": None if region["Movement"] is None else safe(region["Movement"]["Progress"]),
                    "action": None if region["Action"] is None else safe(region["Action"]["Function"])}
        return outcome
    # A progress-label mismatch is definite even if it falsely claims arrival
    # without After. Two identically incomplete reports must never go green.
    for side, projection in zip(("reference", "candidate"), projections):
        if projection.return_gaps:
            return result(2, "return-evidence-missing", projection.return_gaps[0],
                          "observed return sample", None, side=side)
    return result(0, "declared-snapshot-subset-equal")


def load_report(path: Path) -> Any:
    def pairs(items: list) -> dict:
        obj = {}
        for key, value in items:
            if key in obj:
                raise ValueError("duplicate key")
            obj[key] = value
        return obj

    def constant(_: str) -> None:
        raise ValueError("nonfinite JSON")

    try:
        with path.open("rb") as stream:
            data = stream.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise EvidenceError("$", "input-size-limit", MAX_BYTES, len(data))
        return json.loads(data.decode("utf-8-sig"), object_pairs_hook=pairs, parse_constant=constant)
    except (OSError, UnicodeError, ValueError, RecursionError):
        # Exception strings can contain local paths, raw text and endpoints.
        raise EvidenceError("$", "unreadable-or-invalid-json", "readable UTF-8 JSON") from None


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise EvidenceError("$.arguments", "invalid-arguments", "reference candidate")


def main(argv: list[str] | None = None) -> int:
    parser = Parser(prog="w1_compare.py", description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    side = None
    try:
        args = parser.parse_args(argv)
        side = "reference"
        reference = load_report(args.reference)
        side = "candidate"
        candidate = load_report(args.candidate)
        outcome = compare_documents(reference, candidate)
    except EvidenceError as error:
        outcome = result(2, error.reason, error.path, error.expected, error.actual, side=side)
    except (RecursionError, UnicodeError):
        outcome = result(2, "unsupported-input-encoding-or-depth", side=side)
    print(json.dumps(outcome, ensure_ascii=True, allow_nan=False))
    return outcome["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
