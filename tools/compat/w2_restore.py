"""Compare three privately captured native W2 observations; never launches a host."""
import argparse
import json
from pathlib import Path


def _state(frame, keys):
    fields = (frame.get("World") or {}).get("Values", [])
    values = {}
    for key in keys:
        found = [entry for entry in fields if entry.get("Key") == key]
        if len(found) != 1 or found[0].get("Available") is not True or type(found[0].get("Value")) not in (int, str):
            raise ValueError(f"Unavailable declared observation: {key}")
        item = found[0]
        values[key] = (item["Variable"], item["Indices"], item["Value"])
    return values


def compare_restore(saved, later, restored, *, slot, keys):
    """Evidence about observed fields, not VM stack, causality or cross-version compatibility."""
    if not keys:
        raise ValueError("Declare at least one observed field.")
    if slot < 0 or any(frame.get("Ended") or frame.get("Error") or
           type(frame.get("RequestId")) is not int or frame["RequestId"] < 0 or
           type(frame.get("Revision")) is not int or not frame.get("SessionId") or not frame.get("DecisionId")
           for frame in (saved, later, restored)):
        raise ValueError("Provide three live native waits.")
    if (saved["SessionId"] != later["SessionId"] or saved.get("LoadEpoch", 0) != later.get("LoadEpoch", 0)
            or later["Revision"] <= saved["Revision"]):
        raise ValueError("The later observation must advance the original save branch.")
    same_session = later["SessionId"] == restored["SessionId"]
    if (restored.get("LastLoadedSlot") != slot or type(restored.get("LoadEpoch")) is not int
            or restored["LoadEpoch"] <= (later.get("LoadEpoch", 0) if same_session else 0)
            or (same_session and restored["Revision"] <= later["Revision"])
            or restored["DecisionId"] in (saved["DecisionId"], later["DecisionId"])):
        raise ValueError("There is no new successful native load identity for that slot.")
    anchor = ("SourceFile", "SourceLine", "FunctionName", "InputType", "Choices")
    if (not saved.get("SourceFile") or type(saved.get("SourceLine")) is not int or saved["SourceLine"] <= 0
            or any(saved.get(key) != restored.get(key) for key in anchor)):
        raise ValueError("The saved and restored waits do not match.")
    original_path, restored_path = saved.get("WaitCallPath"), restored.get("WaitCallPath")
    if (original_path is not None or restored_path is not None) and original_path != restored_path:
        raise ValueError("The saved and restored native call paths do not match.")
    initial, future, recovered = (_state(frame, keys) for frame in (saved, later, restored))
    if any(initial[key][:2] != future[key][:2] for key in keys):
        raise ValueError("The later observation uses a different watch mapping.")
    diverged = [key for key in keys if initial[key] != future[key]]
    if not diverged:
        raise ValueError("No declared field distinguishes the future branch from the save.")
    mismatched = [key for key in keys if initial[key] != recovered[key]]
    return {"scope": "observed-native-fields-and-wait-only", "passed": not mismatched,
            "changed_in_future": diverged, "mismatched_after_load": mismatched, "cold": not same_session,
            "call_path_compared": bool(original_path)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("saved", "later", "restored"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--slot", type=int, required=True)
    parser.add_argument("--field", action="append", required=True)
    args = parser.parse_args()
    try:
        frames = [json.loads(path.read_text(encoding="utf-8-sig")) for path in
                  (args.saved, args.later, args.restored)]
        result = compare_restore(*(item.get("frame", item) for item in frames),
                                 slot=args.slot, keys=list(dict.fromkeys(args.field)))
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        parser.exit(2, f"Inconclusive observation: {exc}\n")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
