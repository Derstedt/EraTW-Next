#!/usr/bin/env python3
"""Read-only H04/W1 snapshot comparison, not a Skia or full H06 certificate.

Consume the existing h04-original-samples.json report. An example may also be
wrapped in NativeClient.observe()'s {"frame": ...} response. No VM changes,
recorder, public schema, network, or game execution are involved.

W2 also accepts the existing ERATW_W2 report, with local caller audit context
(`comparison`, see W2Projection) outside the native frames. Unannotated reports
return 2. Synthetic audit context never claims native acceptance. Runtime
records additionally require --reference-sha256 and --candidate-sha256, the
canonical document_digest of each separately reviewed capture; computing hashes
of unreviewed inputs is NOT trust. Only the reviewed original W2 mapping is supported; A/B stay blocked.
Older 28-observation reports omit the second SHOW_SHOP confirmation. Current
reports must include that independently captured `refusal-confirm` frame and
all four input identity fields, including rejected stale attempts. Missing older
evidence returns 2; no fields are filled from waits or receipts. Identity values
are bound within each recording, never compared directly between engines.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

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

    def __init__(self, path: str, reason: str, expected: Any, actual: Any = MISSING, *, stage: str | None = None):
        super().__init__(reason)
        self.path, self.reason = path, reason
        self.expected, self.actual = expected, actual
        self.stage = stage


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


# This is a local QA adapter over the existing W2 report, NOT a VM/schema change.
# `comparison` is caller-supplied audit context, never synthesized from `producer`
# or PASS. Runtime trust comes from externally reviewed digests of both records.
W2_STAGES = (
    "new-title", "new-day", "choose-first-menu", "choose-first",
    "talk-before-settlement", "talk-settled", "purchase-confirm",
    "purchase-before-settlement", "purchase-settled", "refusal-confirm", "insufficient-funds-refusal",
    "refusal-returned", "native-save-slots", "saved-yesterday",
    "branch-a-gift-before-settlement", "branch-a-gift-settled", "branch-a-sleep-confirm",
    "branch-a-morning-before-settlement", "branch-a-morning-settled", "cold-title",
    "native-load-slots", "restored-yesterday", "choose-second-menu", "choose-second",
    "branch-b-gift-before-settlement", "branch-b-gift-settled", "branch-b-sleep-confirm",
    "branch-b-morning-before-settlement", "branch-b-morning-settled",
)
# The reviewed original driver's submissions, keyed by observed semantic wait.
# Negative trials occur BEFORE the next submission from these current waits;
# neither their position in an array nor their label alone proves rejection.
W2_SUBMISSIONS = dict((
    ("new-title", "710"), ("new-day", "500"), ("choose-first-menu", "1"),
    ("choose-first", "300"), ("talk-before-settlement", ""), ("talk-settled", "610"),
    ("purchase-confirm", "1"), ("purchase-before-settlement", ""),
    ("purchase-settled", "610"), ("refusal-confirm", "1"),
    ("insufficient-funds-refusal", ""), ("refusal-returned", "600"),
    ("native-save-slots", "1"), ("saved-yesterday", "611"),
    ("branch-a-gift-before-settlement", ""), ("branch-a-gift-settled", "402"),
    ("branch-a-sleep-confirm", "1"), ("branch-a-morning-before-settlement", ""),
    ("cold-title", "711"), ("native-load-slots", "1"), ("restored-yesterday", "500"),
    ("choose-second-menu", "2"), ("choose-second", "611"),
    ("branch-b-gift-before-settlement", ""), ("branch-b-gift-settled", "402"),
    ("branch-b-sleep-confirm", "1"), ("branch-b-morning-before-settlement", ""),
))
W2_REJECTIONS = {
    "purchase-settled": ("purchase-confirm", "1"),
    "restored-yesterday": ("branch-a-morning-settled", "402"),
}
# NativeRegion captures the outer menu request at COM entry. Nested confirmations
# and EVENTCOMEND waits never replace it, even between two calls to COM610.
W2_ACTION_ROOTS = {
    "talk": "choose-first",
    "purchase": "talk-settled",
    "refusal": "purchase-settled",
    "branch-a-gift": "saved-yesterday",
    "branch-a-morning": "branch-a-gift-settled",
    "branch-b-gift": "choose-second",
    "branch-b-morning": "branch-b-gift-settled",
}


def w2_choice_source(source: Any, function: str) -> bool:
    # public_frame preserves relative original paths (or strips to basename).
    # This checks the scoped original attribution, not authenticity of a trace.
    return (isinstance(source, dict) and source.get("Function") == function and
            source.get("File", "").replace("\\", "/").upper() in ("MAIN.ERB", "ERB/MAIN.ERB") and
            type(source.get("Line")) is int and source["Line"] > 0)


W2_UNITS = dict(day="day-index", time="minute-of-day", master="character-index",
    target="character-index", area="area-index", room="room-index",
    balance="fixture-currency-unit", inventory="item-count", stock="item-count",
    energy="fixture-base-unit", spirit="fixture-base-unit",
    affection1="fixture-relation-unit", trust1="fixture-relation-unit",
    affection2="fixture-relation-unit", trust2="fixture-relation-unit",
    pendingSpirit="fixture-base-unit", scheduleDay="day-index", giftRecipient="character-index")
W2_LIMITS = [
    "Only the existing original W2 watch/wait/input subset is compared; not full H06, H05 or A/B acceptance.",
    "Synthetic frames exercise the tool only; no VM execution or independent legacy recording is implied.",
    "Both runtime recordings require externally reviewed canonical document SHA256 values; self-declared trust is insufficient.",
    "No game RNG tolerance, narrative/author equivalence, save-byte equality or physical-platform acceptance is inferred.",
]


def members(value: Any, keys: str, path: str) -> dict:
    """Read an explicitly scoped DTO subset; never add missing values."""
    if not isinstance(value, dict):
        raise EvidenceError(path, "object-required", "object", value)
    for key in keys.split():
        if key not in value:
            raise EvidenceError(path + "." + key, "required-field-missing", "present")
    return value


def fingerprint(value: Any, path: str, length: int = 64) -> str:
    value = text(value, path)
    if re.fullmatch(r"[0-9a-fA-F]{" + str(length) + "}", value) is None or set(value) == {"0"}:
        raise EvidenceError(path, "fingerprint-required", "nonzero exact fingerprint", value)
    return value.lower()


def document_digest(document: Any) -> str:
    """Canonical JSON digest for a LOCAL reviewed input, not an authenticity claim."""
    try:
        raw = json.dumps(document, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=True, allow_nan=False).encode("ascii")
    except (TypeError, ValueError, RecursionError):
        raise EvidenceError("$", "invalid-json-document", "JSON object") from None
    return hashlib.sha256(raw).hexdigest()


def w2_capture_digest(doc: dict) -> str:
    return document_digest({k: doc[k] for k in ("observations", "inputs", "processes")})


def w2_fixture_sources() -> dict:
    # The only currently reviewed field/unit and no-game-RNG mapping is this
    # existing ORIGINAL fixture. Never infer A/B units from these indices.
    root = Path(__file__).resolve().parents[2]
    paths = {
        "CSV/GAMEBASE.CSV": "integrations/gemuera/fixture/CSV/GAMEBASE.CSV",
        "ERB/DIM.ERH": "tests/fixtures/region_native/DIM.ERH",
        "CSV/Chara0.csv": "tests/fixtures/region_native/Chara0.csv",
        "CSV/Chara1.csv": "tests/fixtures/region_native/Chara1.csv",
        "CSV/Chara2.csv": "tests/fixtures/w2_day/Chara2.csv",
        "CSV/Train.csv": "tests/fixtures/w2_day/Train.csv",
        "ERB/MAIN.ERB": "tests/fixtures/w2_day/MAIN.ERB",
    }
    try:
        return {key: hashlib.sha256((root / path).read_bytes().decode("utf-8-sig")
                .replace("\r\n", "\n").encode("utf-8-sig")).hexdigest()
                for key, path in paths.items()}
    except (OSError, UnicodeError):
        raise EvidenceError("$.sourceHashes", "original-mapping-unavailable", "reviewed original sources") from None


class W2Projection:
    def __init__(self, doc: Any, side: str):
        self.doc = members(doc, "sourceBaseline sourceHashes observations inputs processes actualVm status comparison", "$")
        self.base = fingerprint(doc["sourceBaseline"], "$.sourceBaseline", 40)
        self.audit = record(doc["comparison"], "kind role producer recording family configuration random units", "$.comparison")
        audit = self.audit
        if audit["kind"] not in ("original-synthetic", "runtime") or audit["role"] != side:
            raise EvidenceError("$.comparison", "capture-kind-or-role-unverified", "explicit capture kind and role")
        if type(doc["actualVm"]) is not bool or doc["actualVm"] != (audit["kind"] == "runtime"):
            raise EvidenceError("$.actualVm", "synthetic-runtime-mismatch", audit["kind"] == "runtime", doc["actualVm"])
        if doc["status"] not in ("passed", "failed"):
            raise EvidenceError("$.status", "recording-incomplete", "completed recording", doc["status"])
        producer = record(audit["producer"], "name version fingerprint", "$.comparison.producer")
        nonempty(producer["name"], "$.comparison.producer.name")
        fingerprint(producer["version"], "$.comparison.producer.version", 40)
        self.producer = fingerprint(producer["fingerprint"], "$.comparison.producer.fingerprint")
        self.capture = fingerprint(audit["recording"], "$.comparison.recording")
        if self.capture != w2_capture_digest(doc):
            raise EvidenceError("$.comparison.recording", "recording-binding-mismatch", "digest of these observations/inputs/processes")
        if audit["family"] != "original-w2" or audit["random"] != "no-game-rng":
            raise EvidenceError("$.comparison", "unreviewed-content-or-random-mapping", "original W2 no-game-RNG mapping")
        self.config = fingerprint(audit["configuration"], "$.comparison.configuration")
        units = record(audit["units"], " ".join(W2_UNITS), "$.comparison.units")
        for key, unit in W2_UNITS.items():
            if units[key] != unit:
                raise EvidenceError("$.comparison.units." + key, "unit-unverified", unit, units[key])
        if doc["sourceHashes"] != w2_fixture_sources():
            raise EvidenceError("$.sourceHashes", "content-fingerprint-mismatch", "reviewed original W2 byte fingerprints")
        self.sessions: list[str] = []
        self.requests: dict[str, set[int]] = {}
        self.frames, self.inputs = [], []
        self._read()

    def identity(self, session: Any, request: Any, path: str) -> tuple[str, int]:
        session = nonempty(session, path + ".SessionId")
        request = number(request, path + ".RequestId")
        if session not in self.sessions or request < 0:
            raise EvidenceError(path, "unbound-wait-identity", "observed session and request")
        self.requests.setdefault(session, set()).add(request)
        return session, request

    def world(self, frame: dict, path: str) -> dict:
        # Reuse the producer's existing original watch dictionary, not its
        # runtime/assertion functions. Importing it never starts a VM.
        from tools.ci.w2_day import WATCHES
        world = members(frame["World"], "CharacterCount Values", path + ".World")
        count = number(world["CharacterCount"], path + ".World.CharacterCount")
        if count != 3:
            raise EvidenceError(path + ".World.CharacterCount", "character-mapping-unavailable", 3, count)
        values = array(world["Values"], path + ".World.Values")
        indexed = {}
        for i, item in enumerate(values):
            p = f"{path}.World.Values[{i}]"
            item = members(item, "Key Variable Indices Available Value Error", p)
            key = text(item["Key"], p + ".Key")
            if key not in W2_UNITS or key in indexed:
                raise EvidenceError(p, "duplicate-or-unknown-watch", "unique reviewed watch")
            indexed[key] = item
        result = {}
        for watch in WATCHES:
            key = watch["Key"]
            p = path + ".World." + key
            item = indexed.get(key)
            if item is None:
                raise EvidenceError(p, "required-watch-missing", "observed integer")
            indices = [number(n, p + ".Indices") for n in array(item["Indices"], p + ".Indices")]
            if item["Variable"] != watch["Variable"] or indices != watch["Indices"]:
                raise EvidenceError(p, "watch-mapping-mismatch", "reviewed variable/indices")
            if item["Available"] is not True or item["Error"] is not None:
                raise EvidenceError(p, "watch-unavailable", "observed integer")
            result[key] = number(item["Value"], p + ".Value")
        region = members(frame["Region"], "Status ProfileId Current Action Movement", path + ".Region")
        if region["Status"] != "observed" or region["ProfileId"] != "original-neutral-01-W2":
            raise EvidenceError(path + ".Region", "region-mapping-unavailable", "original source-bound region")
        current = members(region["Current"], "Area Room Day Time", path + ".Region.Current")
        for raw, key in (("Area", "area"), ("Room", "room"), ("Day", "day"), ("Time", "time")):
            value = number(current[raw], path + ".Region.Current." + raw)
            if value != result[key]:
                raise EvidenceError(path + ".Region.Current." + raw, "contradictory-observation", result[key], value)
        return result

    def action(self, frame: dict, stage: str, path: str) -> Any:
        raw = frame["Region"]["Action"]
        relevant = stage.endswith(("-before-settlement", "-settled")) or stage == "refusal-returned"
        if not relevant and stage != "restored-yesterday":
            return None  # Previous action caches do not identify the new input.
        if raw is None:
            if relevant:
                raise EvidenceError(path + ".Action", "settlement-evidence-missing", "observed action")
            return None
        p = path + ".Action"
        raw = members(raw, "Function RequestId Before After Progress ReturnValue FollowingTrainWait FollowingRequestId", p)
        request = self.identity(frame["SessionId"], raw["RequestId"], p)
        if raw["RequestId"] >= frame["RequestId"]:
            raise EvidenceError(p + ".RequestId", "invalid-action-order", "earlier submitted request")
        if raw["Progress"] != "function-returned":
            raise EvidenceError(p + ".Progress", "command-return-evidence-missing", "function-returned", raw["Progress"])
        before, after = sample(raw["Before"], p + ".Before"), sample(raw["After"], p + ".After")
        following, link = raw["FollowingTrainWait"], raw["FollowingRequestId"]
        if stage.endswith("-before-settlement"):
            if following is not None or link is not None:
                raise EvidenceError(p, "intermediate-wait-mislabeled-settled", "no final wait at EVENTCOMEND")
        elif relevant:
            if following is None or type(link) is not int or link != frame["RequestId"]:
                raise EvidenceError(p + ".FollowingTrainWait", "critical-wait-missing-or-unbound", "current actual training wait")
        if (following is None) != (link is None):
            raise EvidenceError(p, "unpaired-settlement-evidence", "paired final sample and request")
        if following is not None:
            following = sample(following, p + ".FollowingTrainWait")
            self.identity(frame["SessionId"], link, p + ".FollowingTrainWait")
            if not raw["RequestId"] < link <= frame["RequestId"]:
                raise EvidenceError(p + ".FollowingRequestId", "invalid-settlement-link", "later observed wait")
        return {"Function": nonempty(raw["Function"], p + ".Function"),
                "Progress": nonempty(raw["Progress"], p + ".Progress"),
                "Before": before, "After": after, "ReturnValue": number(raw["ReturnValue"], p + ".ReturnValue"),
                "FollowingTrainWait": following, "RequestId": request,
                "FollowingRequestId": None if link is None else (frame["SessionId"], link)}

    def _read(self) -> None:
        observations = array(self.doc["observations"], "$.observations")
        if len(observations) != len(W2_STAGES):
            raise EvidenceError("$.observations", "required-stage-coverage-missing", len(W2_STAGES), len(observations))
        previous = None
        bound_frames = {}
        stage_frames = {}
        for i, (row, stage) in enumerate(zip(observations, W2_STAGES)):
            p = f"$.observations[{i}]"
            row = members(row, "stage frame", p)
            if row["stage"] != stage:
                raise EvidenceError(p + ".stage", "semantic-stage-order-or-coverage", stage, row["stage"])
            frame = members(row["frame"], "SessionId RequestId Revision DecisionId InputType EngineState FunctionName Choices World Region", p + ".frame")
            session = nonempty(frame["SessionId"], p + ".frame.SessionId")
            if stage in ("new-title", "cold-title"):
                if session in self.sessions:
                    raise EvidenceError(p, "cold-session-reused", "new independent process session")
                self.sessions.append(session)
            elif session != self.sessions[-1]:
                raise EvidenceError(p, "session-order-invalid", "contiguous process session")
            identity = self.identity(session, frame["RequestId"], p + ".frame")
            if previous and previous[0] == session and identity[1] <= previous[1]:
                raise EvidenceError(p, "wait-order-invalid", "later semantic wait")
            previous = identity
            bound_frames[identity] = frame
            stage_frames[stage] = frame
            number(frame["Revision"], p + ".frame.Revision")
            nonempty(frame["DecisionId"], p + ".frame.DecisionId")
            wait = {k: nonempty(frame[k], p + ".frame." + k) for k in ("InputType", "EngineState")}
            wait["FunctionName"] = text(frame["FunctionName"], p + ".frame.FunctionName")
            if stage.endswith("-before-settlement") and (wait["InputType"] not in ("EnterKey", "AnyKey") or wait["FunctionName"] != "EVENTCOMEND"):
                raise EvidenceError(p + ".frame", "intermediate-wait-unverified", "actual EVENTCOMEND WAIT")
            if stage in ("new-title", "cold-title") and (wait["InputType"] != "IntValue" or wait["FunctionName"] != "SYSTEM_TITLE"):
                raise EvidenceError(p + ".frame", "title-wait-unverified", "original title input")
            choices = []
            for j, choice in enumerate(array(frame["Choices"], p + ".frame.Choices")):
                q = f"{p}.frame.Choices[{j}]"
                choice = members(choice, "Value Source", q)
                source = choice["Source"]
                if source is not None:
                    source = members(source, "File Line Function", q + ".Source")
                    source = {"File": text(source["File"], q + ".Source.File").replace("\\", "/"),
                              "Line": number(source["Line"], q + ".Source.Line"),
                              "Function": text(source["Function"], q + ".Source.Function")}
                choices.append({"Value": text(choice["Value"], q + ".Value"), "Source": source})
            if stage in ("purchase-confirm", "refusal-confirm"):
                if (wait["InputType"] != "IntValue" or wait["FunctionName"] != "SHOW_SHOP" or
                    any(sum(c["Value"] == v and w2_choice_source(c["Source"], "SHOW_SHOP")
                            for c in choices) != 1 for v in ("1", "0"))):
                    raise EvidenceError(p + ".frame", "shop-confirmation-unverified",
                                        "actual SHOW_SHOP input and source-bound buy/cancel choices")
                if stage == "refusal-confirm" and frame["DecisionId"] == stage_frames["purchase-confirm"]["DecisionId"]:
                    raise EvidenceError(p + ".frame.DecisionId", "purchase-decision-reused",
                                        "independent second purchase decision")
            if stage == "insufficient-funds-refusal" and (
                    wait["InputType"] not in ("EnterKey", "AnyKey") or wait["FunctionName"] != "COM610"):
                raise EvidenceError(p + ".frame", "refusal-wait-unverified", "actual COM610 refusal WAIT")
            if stage.endswith("-settled") or stage == "refusal-returned":
                commands = {c["Value"] for c in choices if c["Source"] is not None and c["Source"]["Function"] == "SHOW_USERCOM"}
                if wait["InputType"] != "IntValue" or not {"500", "300", "402", "600", "610", "611"} <= commands:
                    raise EvidenceError(p + ".frame", "final-menu-evidence-missing", "actual original training menu")
            if stage in ("native-save-slots", "native-load-slots") and (wait["InputType"] != "IntValue" or not {"0", "1", "19", "100"} <= {c["Value"] for c in choices}):
                raise EvidenceError(p + ".frame", "native-slot-wait-unverified", "actual native slot choices")
            world, action = None, None
            if stage not in ("new-title", "cold-title"):
                world = self.world(frame, p + ".frame")
                action = self.action(frame, stage, p + ".frame.Region")
                if action is not None and action["FollowingTrainWait"] is not None:
                    following = action["FollowingTrainWait"]
                    expected = {"Energy": world["energy"], "Spirit": world["spirit"]}
                    expected_position = {key: world[key.lower()] for key in ("Day", "Time", "Area", "Room")}
                    if any(following[key] != value for key, value in expected.items()) or any(following["Position"][key] != value for key, value in expected_position.items()):
                        raise EvidenceError(p + ".frame.Region.Action.FollowingTrainWait", "contradictory-final-wait", "same-frame observed state, not After")
                if stage == "restored-yesterday" and frame["Region"]["Movement"] is not None and not isinstance(frame["Region"]["Movement"], dict):
                    raise EvidenceError(p + ".frame.Region.Movement", "invalid-movement-observation", "object or null")
            self.frames.append({"stage": stage, "frame": {"Wait": wait, "World": world,
                "Action": action, "Choices": choices, "RequestId": identity,
                "MovementPresent": frame["Region"]["Movement"] is not None if stage == "restored-yesterday" else False}})
        self._read_inputs(stage_frames, bound_frames)
        # Keys are still local (SessionId, RequestId) pairs, before normalization.
        submitted = {item["RequestId"]: item for item in self.inputs if item["RequestId"] is not None}
        for i, row in enumerate(self.frames):
            action = row["frame"]["Action"]
            if action is None:
                continue
            p = f"$.observations[{i}].frame.Region.Action"
            command = submitted.get(action["RequestId"])
            if command is None:
                raise EvidenceError(p + ".RequestId", "action-input-link-missing", "observed submission")
            if row["stage"] == "restored-yesterday":
                continue  # A restored cache is not a settlement.
            prefix = row["stage"].removesuffix("-before-settlement").removesuffix("-settled").removesuffix("-returned")
            root = W2_ACTION_ROOTS[prefix]
            if command["stage"] != root:
                raise EvidenceError(p + ".RequestId", "action-command-root-mismatch", root, command["stage"])
            function = "COM" + command["value"]
            if action["Function"] != function:
                raise EvidenceError(p + ".Function", "action-command-function-mismatch", function, action["Function"])
        processes = array(self.doc["processes"], "$.processes")
        if len(processes) != 2:
            raise EvidenceError("$.processes", "cold-process-evidence-missing", 2, len(processes))
        for i, process in enumerate(processes):
            p = f"$.processes[{i}]"
            process = members(process, "number exitCode forced shutdown errorLines verifiedClosed", p)
            if (number(process["number"], p + ".number") != i + 1 or
                number(process["exitCode"], p + ".exitCode") != 0 or
                process["forced"] is not False or process["verifiedClosed"] is not True or
                number(process["errorLines"], p + ".errorLines") != 0):
                raise EvidenceError(p, "process-completion-unverified", "ordered clean process shutdown")
            shutdown = array(process["shutdown"], p + ".shutdown")
            if len(shutdown) != 1:
                raise EvidenceError(p, "shutdown-evidence-missing", "one shutdown record")
            marker = members(shutdown[0], "nativeStopped processingStopped readerReleased", p + ".shutdown[0]")
            if any(marker[key] is not True for key in ("nativeStopped", "processingStopped", "readerReleased")):
                raise EvidenceError(p, "shutdown-incomplete", "all three shutdown facts")
        ranks = {(s, n): [e, j] for e, s in enumerate(self.sessions)
                 for j, n in enumerate(sorted(self.requests[s]))}
        for row in self.frames:
            frame = row["frame"]
            frame["RequestId"] = ranks[frame["RequestId"]]
            if frame["Action"] is not None:
                for key in ("RequestId", "FollowingRequestId"):
                    if frame["Action"][key] is not None:
                        frame["Action"][key] = ranks[frame["Action"][key]]
        for item in self.inputs:
            if item["RequestId"] is not None:
                item["RequestId"] = ranks[item["RequestId"]]


    def _bound_input(self, item: dict, frame: dict, path: str, reason: str) -> tuple[str, int]:
        # Presence, type and equality are distinct checks: True/1.0 must not
        # impersonate an integer revision. A valid digest does not prove binding.
        members(item, "SessionId RequestId Revision DecisionId", path)
        identity = self.identity(item["SessionId"], item["RequestId"], path)
        if identity != (frame["SessionId"], frame["RequestId"]):
            raise EvidenceError(path, reason, "the captured semantic wait")
        revision = number(item["Revision"], path + ".Revision")
        decision = nonempty(item["DecisionId"], path + ".DecisionId")
        for key, actual in (("Revision", revision), ("DecisionId", decision)):
            if actual != frame[key]:
                raise EvidenceError(path + "." + key, reason, frame[key], actual)
        return identity  # Only the existing session-local rank enters comparison.

    def _read_inputs(self, stages: dict, bound_frames: dict) -> None:
        # Match the complete original route by the observed wait's identity.
        # A queued flag is transport evidence only, never a settled outcome.
        route = []
        for stage in W2_STAGES:
            if stage in W2_REJECTIONS:
                old_stage, value = W2_REJECTIONS[stage]
                route.append((stage, value, old_stage))
            if stage in W2_SUBMISSIONS:
                route.append((stage, W2_SUBMISSIONS[stage], None))
        inputs = array(self.doc["inputs"], "$.inputs")
        if len(inputs) != len(route):
            raise EvidenceError("$.inputs", "required-input-coverage-missing", len(route), len(inputs))
        for i, (item, (stage, expected_value, old_stage)) in enumerate(zip(inputs, route)):
            p = f"$.inputs[{i}]"
            try:
                item = members(item, "value queued", p)
                value = text(item["value"], p + ".value")
                queued = scalar(item["queued"], bool, p + ".queued")
                if value != expected_value:
                    raise EvidenceError(p + ".value", "input-route-unverified", expected_value, value)
                if old_stage is not None:
                    if item.get("negative") != "old-native-identity":
                        raise EvidenceError(p, "stale-input-evidence-missing", "explicit old-identity trial")
                    if queued:
                        raise EvidenceError(p + ".queued", "stale-input-was-accepted", False, queued)
                    # Current producer records the attempted old envelope, not
                    # the current wait. Older omissions remain missing evidence.
                    self._bound_input(item, stages[old_stage], p, "stale-trial-identity-mismatch")
                    self.inputs.append({"stage": stage, "value": value, "queued": False,
                                        "negative": True, "RequestId": None})
                    continue
                if "negative" in item:
                    raise EvidenceError(p, "submission-replaced-by-negative-trial", "actual current submission")
                frame = stages[stage]
                identity = self._bound_input(item, frame, p, "submission-not-bound-to-semantic-wait")
                if identity not in bound_frames:
                    raise EvidenceError(p, "submission-not-bound-to-semantic-wait", "current stage's captured wait")
                if not queued:
                    raise EvidenceError(p + ".queued", "submission-not-accepted", True, queued)
                if frame["InputType"] in ("EnterKey", "AnyKey"):
                    offered = value == ""
                else:
                    choices = [c for c in frame["Choices"] if c["Value"] == value]
                    offered = frame["InputType"] == "IntValue" and len(choices) == 1
                    if offered and stage not in ("native-save-slots", "native-load-slots"):
                        function = ("SYSTEM_TITLE" if stage.endswith("-title") else
                                    "TARGET_CHANGE" if stage.endswith("-menu") else
                                    "SHOW_SHOP" if stage in ("purchase-confirm", "refusal-confirm") else
                                    "COM402" if stage.endswith("-sleep-confirm") else "SHOW_USERCOM")
                        if not w2_choice_source(choices[0]["Source"], function):
                            raise EvidenceError(p, "submitted-choice-source-unverified", "original stage-bound choice source")
                if not offered:
                    raise EvidenceError(p + ".value", "input-choice-not-observed", "one original offered choice")
                self.inputs.append({"stage": stage, "value": value, "queued": True,
                                    "negative": False, "RequestId": identity})
            except EvidenceError as error:
                error.stage = stage
                raise


def w2_result(code: int, reason: str, path: str = "$", expected: Any = MISSING,
              actual: Any = MISSING, *, side: str | None = None) -> dict:
    out = result(code, reason, path, expected, actual, side=side)
    out["scope"] = "w2-original-watch-wait-input-subset-only"
    out["limitations"] = W2_LIMITS
    match = re.match(r"\$\.observations\[(\d+)\]", path)
    index = int(match[1]) if match else -1
    out["context"].update(stage=W2_STAGES[index] if 0 <= index < len(W2_STAGES) else None,
                          path_space="normalized existing W2 stages/frames/watches", evidence="tool-only")
    return out


def compare_w2_documents(reference: Any, candidate: Any, trusted_reference_sha256: str | None,
                         trusted_candidate_sha256: str | None) -> dict:
    projections, errors = [], []
    for side, doc in (("reference", reference), ("candidate", candidate)):
        try:
            projections.append(W2Projection(doc, side))
        except EvidenceError as error:
            failure = w2_result(2, error.reason, error.path, error.expected, error.actual, side=side)
            if error.stage is not None:
                failure["context"]["stage"] = error.stage
            errors.append(failure)
    if errors:
        # A common violation is not evidence that one engine differs from the
        # other. Report each invalid input separately; no pairwise comparison.
        outcome = dict(errors[0])
        outcome["first_difference"] = None
        outcome["context"] = {**outcome["context"], "comparison_performed": False}
        outcome["evidence_errors"] = [
            {"input": e["context"]["input"], "stage": e["context"]["stage"],
             "reason": e["reason"], **e["first_difference"]} for e in errors]
        return outcome
    a, b = projections
    for key, left, right in (("sourceBaseline", a.base, b.base),
            ("comparison.kind", a.audit["kind"], b.audit["kind"]),
            ("comparison.configuration", a.config, b.config)):
        if left != right:
            return w2_result(2, "incompatible-baseline-or-capture-kind", "$." + key, left, right)
    if a.capture == b.capture or a.producer == b.producer or set(a.sessions) & set(b.sessions):
        return w2_result(2, "independent-recordings-required", "$.comparison", "independent producers and capture/session identities")
    if a.audit["kind"] == "runtime":
        for side, doc, pin in (("reference", reference, trusted_reference_sha256),
                               ("candidate", candidate, trusted_candidate_sha256)):
            if pin != document_digest(doc):
                return w2_result(2, "externally-reviewed-recording-required", "$.comparison",
                                 "caller-pinned canonical recording SHA256", side=side)
    # Same actions/start before comparing outcomes; queued is only transport.
    route_a = [{k: v for k, v in item.items() if k != "queued"} for item in a.inputs]
    route_b = [{k: v for k, v in item.items() if k != "queued"} for item in b.inputs]
    for left, right, path in ((a.frames[1]["frame"]["World"], b.frames[1]["frame"]["World"], "$.observations[1].frame.World"),
                              (route_a, route_b, "$.inputs")):
        found = first_difference(left, right, path)
        if found:
            return w2_result(2, "different-start-or-input-route", *found)
    found = first_difference(a.frames, b.frames, "$.observations") or first_difference(a.inputs, b.inputs, "$.inputs")
    if found is None and any(p.doc["status"] != "passed" for p in projections):
        return w2_result(2, "failed-recording-without-comparable-difference", "$.status", "completed comparable evidence")
    outcome = w2_result(1, "observed-value-differs", *found) if found else w2_result(0, "declared-w2-subset-equal")
    outcome["context"]["evidence"] = "original-synthetic" if a.audit["kind"] == "original-synthetic" else "externally-pinned-recordings"
    return outcome


def compare_documents(reference: Any, candidate: Any, *, trusted_reference_sha256: str | None = None,
                      trusted_candidate_sha256: str | None = None) -> dict:
    if any(isinstance(doc, dict) and any(k in doc for k in ("observations", "inputs", "processes", "sourceBaseline"))
           for doc in (reference, candidate)):
        try:
            return compare_w2_documents(reference, candidate, trusted_reference_sha256, trusted_candidate_sha256)
        except (RecursionError, UnicodeError, TypeError, ValueError):
            return w2_result(2, "unsupported-input-encoding-type-or-depth")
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
        decoded = data.decode("utf-8-sig").strip()
        marker = None
        if decoded.startswith("ERATW_W2:"):
            prefix, separator, decoded = decoded.partition(" ")
            marker = {"ERATW_W2:PASS": "passed", "ERATW_W2:FAIL": "failed", "ERATW_W2:BLOCKED": "blocked"}.get(prefix)
            if not separator or marker is None:
                raise ValueError("invalid W2 marker")
        doc = json.loads(decoded, object_pairs_hook=pairs, parse_constant=constant)
        if marker is not None and (not isinstance(doc, dict) or doc.get("status") != marker):
            raise ValueError("W2 marker and report disagree")
        return doc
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
    parser.add_argument("--reference-sha256", help="Canonical document_digest of an externally reviewed runtime reference; never self-authorizes trust")
    parser.add_argument("--candidate-sha256", help="Canonical document_digest of the separately reviewed candidate capture; not a producer assertion")
    side = None
    try:
        args = parser.parse_args(argv)
        side = "reference"
        reference = load_report(args.reference)
        side = "candidate"
        candidate = load_report(args.candidate)
        outcome = compare_documents(reference, candidate, trusted_reference_sha256=args.reference_sha256,
                                    trusted_candidate_sha256=args.candidate_sha256)
    except EvidenceError as error:
        outcome = result(2, error.reason, error.path, error.expected, error.actual, side=side)
    except (RecursionError, UnicodeError):
        outcome = result(2, "unsupported-input-encoding-or-depth", side=side)
    print(json.dumps(outcome, ensure_ascii=True, allow_nan=False))
    return outcome["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
