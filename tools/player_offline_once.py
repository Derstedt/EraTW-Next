"""Private one-shot offline reader for the player.

It does not start the native host, configure a provider, grant input, or expose
a service. Supply a trusted local catalog/profile/library and a ticket captured
when the player explicitly selected a previously executed native event.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
from pathlib import Path
import sqlite3
import sys

from tools.ai.context import Slot, canonical, live_guard, parse_json
from tools.ai.execution import ExecutionSelection
from tools.ai.runtime import HybridRuntime, Policy
from tools.authoring.document import AuthoringError
from tools.content.catalog import Catalog
from tools.native_client import NativeClient
from tools.player_supplement import PreviewTicket, read_reviewed_supplement

_WAIT_FIELDS = {"SessionId", "DecisionId", "RequestId", "Revision"}
_UNAVAILABLE = {"status": "unavailable"}


def _bounded_json(data: bytes, limit: int):
    if not data or len(data) > limit:
        raise ValueError("Invalid local input size.")
    return parse_json(data.decode("utf-8"))


def _read(args, request) -> dict:
    if not isinstance(request, dict) or set(request) != {"execution", "wait", "generation"}:
        return _UNAVAILABLE
    pin, generation = request["wait"], request["generation"]
    if (
        not isinstance(pin, dict) or set(pin) != _WAIT_FIELDS
        or any(not isinstance(pin[key], str) or not pin[key] for key in ("SessionId", "DecisionId"))
        or any(type(pin[key]) is not int or pin[key] < 0 for key in ("RequestId", "Revision"))
        or type(generation) is not int or generation < 0
    ):
        return _UNAVAILABLE
    selection = ExecutionSelection(**request["execution"])
    if selection.session != pin["SessionId"]:
        return _UNAVAILABLE
    native = NativeClient(args.native_endpoint)

    def pinned_observe() -> dict:
        latest = native.observe()
        frame = latest.get("frame") if latest.get("ok") is True else None
        if not isinstance(frame, dict) or any(frame.get(key) != value for key, value in pin.items()):
            return {"ok": False}
        return latest

    initial = pinned_observe()
    if not initial["ok"]:
        return _UNAVAILABLE

    # Do not read configured review data for an already obsolete UI request.
    with args.profile.open("rb") as file:
        profile = _bounded_json(file.read(16385), 16384)
    if (not isinstance(profile, dict) or set(profile) - {"namespace", "slot", "character_notes"} or
            not isinstance(profile.get("namespace"), str) or not profile["namespace"] or
            not isinstance(profile.get("character_notes", ""), str)):
        return _UNAVAILABLE
    slot = Slot(**profile["slot"])
    catalog = Catalog(args.database)
    try:
        # Reuse the runtime without permitting any provider, network mode,
        # model allocation, draft baking, or agent choice.
        runtime = HybridRuntime(native, catalog, Policy(mode="offline", max_calls=0, max_total_output_tokens=0),
                                library=args.library)

        def ask(operation, **fields):
            if operation == "status" and not fields:
                return {"status": "ready", "policy": asdict(runtime.policy)}
            if operation != "narrate" or fields != {"execution": asdict(selection)}:
                return _UNAVAILABLE
            return runtime.step(slot, namespace=profile["namespace"],
                                character_notes=profile.get("character_notes", ""), execution=selection)

        ticket = PreviewTicket(selection, live_guard(initial["frame"]), generation)
        accepted = read_reviewed_supplement(ask, pinned_observe, ticket, lambda: generation)
        if accepted is None:
            return _UNAVAILABLE
        # The renderer still compares the exact pinned wait and panel/token
        # again at paint time; this reply is not display or input authority.
        return {"status": "ready", "wait": pin, "generation": generation,
                "text": accepted.text, "identity": accepted.identity}
    finally:
        catalog.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("native-endpoint", "database", "profile", "library"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    try:
        result = _read(args, _bounded_json(sys.stdin.buffer.readline(8193), 8192))
    except (AuthoringError, OSError, ValueError, TypeError, KeyError, AttributeError, sqlite3.Error):
        # Fail closed without returning raw instructions, errors, or paths.
        result = _UNAVAILABLE
    sys.stdout.reconfigure(encoding="utf-8")
    print(canonical(result), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
