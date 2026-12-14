"""S06 offline review of in-memory #32/#41 exports. Not a runtime or a licence grant."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import json


@dataclass(frozen=True)
class SetReview:
    pack: str
    source: str
    style: str
    reviewer: str
    framing: str  # reviewed anchor, composition and crop policy
    # Ordered (role, export alias, reviewed entry fingerprint), never partial overlays.
    layers: tuple[tuple[str, str, str], ...]


@dataclass(frozen=True)
class Target:
    slot: str
    state: str
    style: str
    roles: tuple[str, ...]
    preferred: SetReview
    alternatives: tuple[SetReview, ...]
    default: SetReview | None
    observation: str = ""  # #32 background only; state is the exact observed value


def fingerprint(entry: dict) -> str:
    """Pin the entire reviewed entry, not just the upstream source revision."""
    return sha256(json.dumps(entry, sort_keys=True, ensure_ascii=False,
                             separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _sha(value):
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def _outside(rect, size):
    x, y, w, h = rect
    width, height = size
    return (any(type(n) is not int for n in (*rect, *size)) or min(x, y) < 0
            or min(w, h) <= 0 or x + w > width or y + h > height)


def _image(files, name, info, decoded, expected_size):
    # Only look up supplied bytes. No package path is ever opened here.
    data = files[name]
    digest = sha256(data).hexdigest()
    if digest != info["png_sha256"] or len(data) != info["png_bytes"]:
        return "image"
    if digest not in decoded:
        return "decode-not-run"
    size = decoded[digest]  # independently decoded dimensions, or None on failure
    if not size:
        return "image"
    w, h = size
    if type(w) is not int or type(h) is not int or min(w, h) <= 0:
        return "image"
    if expected_size and list(size) != expected_size:
        return "image"
    return None


def _check_entry(target, review, alias, pin, files, decoded):
    if target.observation:
        manifest = json.loads(files["provenance.json"])
        raw = files["background-map.json"]
        profile = json.loads(raw)
        if (manifest["format"] != "eratw-local-backdrops-experimental-1"
                or manifest["profile_sha256"] != sha256(raw).hexdigest()
                or manifest["observation"] != target.observation
                or profile["observation"] != target.observation or alias != target.state):
            return ["binding"]
        entry = manifest["scenes"][alias]
    else:
        manifest = json.loads(files["sprites.json"])
        if manifest["format"] != "eratw-local-sprites-experimental-1":
            return ["format"]
        entry = manifest["sprites"][alias]

    errors = []
    if (entry["source"] != review.source or not _sha(entry["revision"])
            or not isinstance(entry["dependencies"], dict) or not entry["dependencies"]
            or not all(_sha(value) for value in entry["dependencies"].values())
            or fingerprint(entry) != pin):
        errors.append("revision")
    if target.observation:
        name = profile["scenes"][alias]
        if name != f"bg-{entry['png_sha256']}.png":
            errors.append("binding")
        if entry["crop"] is not None and _outside(entry["crop"], entry["size"]):
            errors.append("bounds")
        if error := _image(files, name, entry, decoded, None):
            errors.append(error)
    else:
        frames = entry["frames"]
        if not frames or (not entry["animated"] and len(frames) != 1):
            errors.append("frames")
        for index, frame in enumerate(frames):
            if (frame["frame"] != index or (entry["animated"] and
                    (type(frame["duration_ms"]) is not int or frame["duration_ms"] <= 0))):
                errors.append(f"frames:{index}")
            # Signed destination offsets are not atlas coordinates.
            if (frame["outside_atlas"] is not False or frame["bounds"] != "strict"
                    or _outside(frame["rect"], frame["asset"]["size"])):
                errors.append(f"bounds:{index}")
            if frame["file"] != f"sprite-{frame['png_sha256']}.png":
                errors.append(f"binding:{index}")
            if error := _image(files, frame["file"], frame, decoded, frame["rect"][2:]):
                errors.append(f"{error}:{index}")
    return errors


def _inspect(target, review, packages, decoded, rights, private):
    errors = []
    # External B02 evidence is tied to the reviewed version, never to a filename alone.
    if (not review.reviewer or not review.framing or not target.style
            or review.style != target.style or not review.pack or not review.source):
        errors.append("art-review")
    if (not target.roles or tuple(role for role, _, _ in review.layers) != target.roles
            or len(set(target.roles)) != len(target.roles)
            or (target.observation and len(target.roles) != 1)):
        errors.append("incomplete-set")
    licences = {}
    for role, alias, pin in review.layers:
        licence = rights.get((review.pack, review.source, pin), "unknown")
        licences[role] = licence
        if licence != "cleared" and not (private and licence == "local-only"):
            errors.append(f"{role}:rights")
        try:
            issues = _check_entry(target, review, alias, pin, packages[review.pack], decoded)
        except KeyError:
            issues = ["resource"]
        except (ValueError, TypeError, IndexError, RecursionError):
            issues = ["malformed"]
        errors.extend(f"{role}:{issue}" for issue in issues)
    return {"pack": review.pack, "source": review.source, "reviewer": review.reviewer,
            "style": review.style, "framing": review.framing, "layers": review.layers,
            "licences": licences, "errors": errors}


def evaluate(targets, packages, decoded, rights, *, private=False):
    """One row per frozen slot/state. Evaluate even the unused fallback sets."""
    if type(private) is not bool:
        raise ValueError("Explicit boolean required for private evaluation")
    rows = []
    seen = set()
    for target in targets:
        key = (target.slot, target.state)
        if not all(key) or key in seen:
            raise ValueError("Missing or repeated slot/state in frozen inventory")
        seen.add(key)
        order = [("preferred", target.preferred)]
        order.extend(("alternative", item) for item in target.alternatives)
        if target.default is not None:
            order.append(("default", target.default))
        attempts = [dict(tier=tier, **_inspect(target, item, packages, decoded, rights, private))
                    for tier, item in order]
        winner = next((a for a in attempts if not a["errors"]), None)
        rows.append({"slot": target.slot, "state": target.state, "attempts": attempts,
                     "tier": winner["tier"] if winner else "text",
                     "selected": winner["pack"] if winner else None,
                     "layers": winner["layers"] if winner else ()})
    if not rows:
        raise ValueError("No frozen inventory")
    return {"private": private, "targets": len(rows), "rows": rows,
            "preferred_passed": sum(row["tier"] == "preferred" for row in rows),
            "tiers": dict(Counter(row["tier"] for row in rows)),
            "runtime_validation": "not-performed", "redistribution_authorized": False}


_ACTION = {"resource": "resolve-reference", "image": "quarantine-image",
           "bounds": "review-rect-no-implicit-padding"}


def strict_matrix(inventory, audit):
    """Compare #41 benchmark_sprites audit against frozen source -> (archive SHA, count)."""
    if not inventory or set(inventory) != set(audit["sources"]) or audit["input_archives_unchanged"] is not True:
        raise ValueError("Audit does not cover the frozen sources")
    shards = {}
    for source, (digest, total) in inventory.items():
        counts = audit["sources"][source]
        failures = [f for f in audit["failures"] if f["source"] == source]
        passed = counts.get("strict_decoded_definitions", 0)
        codes = Counter(f["code"] for f in failures)
        reported = {k.removeprefix("failure_"): v for k, v in counts.items() if k.startswith("failure_")}
        if (not _sha(digest) or digest != audit["input_sha256"][source]
                or type(total) is not int or total <= 0 or total != counts["definitions"]
                or type(passed) is not int or passed < 0 or passed + len(failures) != total
                or counts.get("table_failures", 0) or counts["tables_parsed"] != counts["tables_total"]
                or len(failures) != counts.get("strict_failures", 0) or reported != dict(codes)
                or any(not _sha(f["descriptor_sha256"]) or type(f["entry"]) is not int
                       or not 0 <= f["entry"] < total for f in failures)
                or len({(f["descriptor_sha256"], f["entry"]) for f in failures}) != len(failures)):
            raise ValueError("Unreconciled strict audit: " + source)
        shards[source] = {"input_sha256": digest, "total": total, "strict_passed": passed,
                          "codes": dict(codes), "failures": [
                              dict(f, action=_ACTION.get(f["code"], "investigate")) for f in failures]}
    if any(f["source"] not in inventory for f in audit["failures"]):
        raise ValueError("Unassigned audit failure")
    return shards
