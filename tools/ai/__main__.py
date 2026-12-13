"""Optional JSONL sidecar. It does not start, stop or replace the native game."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
import sqlite3

from tools.authoring.document import AuthoringError
from tools.authoring.workspace import Workspace
from .authoring import propose_literal
from tools.content.catalog import Catalog
from tools.native_client import NativeClient
from .context import Slot, canonical, parse_json
from .execution import ExecutionSelection
from .library import approve
from .providers import Provider, ProviderConfig, ProviderFailure
from .budget import SharedBudget, Limits
from .runtime import HybridRuntime, Policy


def load(path: Path):
    return parse_json(path.read_text(encoding="utf-8"))


def serve(args) -> int:
    catalog = None
    try:
        policy = Policy(args.mode, args.network, args.allow_npc_choices,
                        args.allow_player_choices, args.max_calls, args.max_output_budget)
        # Classic mode does not even open optional profiles, keys, catalogs or providers.
        profile, provider, slot, budget = {}, None, None, None
        if policy.mode != "classic":
            if args.profile is None or args.database is None:
                raise ValueError("Non-classic modes require an installed profile and catalog.")
            profile = load(args.profile)
            if (not isinstance(profile, dict) or set(profile) - {"namespace", "slot", "character_notes"} or
                    not isinstance(profile.get("namespace"), str) or not profile["namespace"]):
                raise ValueError("Invalid local profile.")
            slot = Slot(**profile["slot"])
            catalog = Catalog(args.database)
            if policy.network and policy.mode != "offline" and args.provider is not None:
                provider = Provider(ProviderConfig(**load(args.provider)))
            if policy.network and policy.mode != "offline":
                if bool(args.budget_database) != bool(args.budget_account):
                    raise ValueError("Provide both shared budget database and account.")
                if args.budget_database is not None:
                    budget = SharedBudget(args.budget_database, args.budget_account)
        runtime = HybridRuntime(NativeClient(args.native_endpoint), catalog, policy, provider, args.library, budget)
        for line in sys.stdin:
            try:
                request = parse_json(line)
                if not isinstance(request, dict):
                    raise ValueError("Expected JSON object.")
                operation = request.get("operation", "narrate")
                if operation == "status" and set(request) == {"operation"}:
                    result = {"status": "ready", "policy": asdict(policy), "ledger": asdict(runtime.ledger),
                              "shared_budget": budget.status() if budget is not None else None}
                else:
                    if (operation not in {"narrate", "decide", "bake"} or
                            set(request) - {"operation", "manual", "retry", "memory", "execution"}):
                        raise ValueError("Unknown operation or field.")
                    result = runtime.step(
                        slot, namespace=profile.get("namespace", ""),
                        character_notes=profile.get("character_notes", ""),
                        memory=request.get("memory", ""), manual=request.get("manual", False),
                        retry=request.get("retry", False), action=operation == "decide",
                        bake=operation == "bake", execution=(ExecutionSelection(**request["execution"])
                            if "execution" in request else None))
                print(canonical(result), flush=True)
            except (AuthoringError, ProviderFailure, ValueError, TypeError, KeyError, OSError, sqlite3.Error) as exc:
                print(canonical({"status": "invalid_request", "error": getattr(exc, "code", type(exc).__name__),
                                 "effects": "none"}), flush=True)
        return 0
    finally:
        if catalog is not None:
            catalog.close()


def main() -> int:
    # JSONL is UTF-8 even when launched from a Windows legacy-codepage terminal.
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("serve", help="Serial JSONL; optional shared account budget plus per-process ceilings.")
    run.add_argument("--native-endpoint", type=Path, required=True)
    run.add_argument("--mode", choices=("classic", "offline", "manual", "gaps"), default="classic")
    run.add_argument("--database", type=Path)
    run.add_argument("--profile", type=Path)
    run.add_argument("--provider", type=Path)
    run.add_argument("--library", type=Path)
    run.add_argument("--budget-database", type=Path, help="Existing local shared allowance ledger; never a save file.")
    run.add_argument("--budget-account", help="Trusted non-secret account label shared by creation and play.")
    run.add_argument("--network", action="store_true", help="Permit sending selected source and state to this endpoint.")
    run.add_argument("--allow-npc-choices", action="store_true")
    run.add_argument("--allow-player-choices", action="store_true")
    run.add_argument("--max-calls", type=int, default=20)
    run.add_argument("--max-output-budget", type=int, default=8192)
    accept = commands.add_parser("approve", help="Local author review, never exposed as a model operation.")
    accept.add_argument("--draft", type=Path, required=True)
    accept.add_argument("--reviewed-id", required=True)
    accept.add_argument("--library", type=Path, required=True)
    proposal = commands.add_parser("propose-kojo", help="Reviewed text -> existing author-service proposal; never writes ERB.")
    proposal.add_argument("--workspace", type=Path, required=True)
    proposal.add_argument("--draft", type=Path, required=True)
    proposal.add_argument("--reviewed-id", required=True)
    proposal.add_argument("--start", type=int, required=True, help="First byte of complete literal PRINTL line(s).")
    proposal.add_argument("--end", type=int, required=True, help="End byte, including original newline.")
    proposal.add_argument("--encoding")
    for name in ("budget-configure", "budget-status", "budget-reconcile", "budget-cancel-unsent"):
        budget_cmd = commands.add_parser(name, help="Local operator accounting; never a model operation.")
        budget_cmd.add_argument("--database", type=Path, required=True)
        budget_cmd.add_argument("--account", required=True)
        if name == "budget-configure":
            budget_cmd.add_argument("--expected-revision", type=int, required=True)
            budget_cmd.add_argument("--window-seconds", type=int, required=True)
            budget_cmd.add_argument("--max-calls", type=int, required=True)
            budget_cmd.add_argument("--max-input-bytes", type=int, required=True)
            budget_cmd.add_argument("--max-output-budget", type=int, required=True)
        elif name == "budget-status":
            budget_cmd.add_argument("--first", type=int, default=0)
            budget_cmd.add_argument("--limit", type=int, default=50)
        else:
            budget_cmd.add_argument("--reservation", required=True)
            if name == "budget-reconcile":
                budget_cmd.add_argument("--usage", type=Path, required=True,
                                        help="Verified provider counters, not a generated estimate.")
    args = parser.parse_args()
    try:
        if args.command.startswith("budget-"):
            budget = SharedBudget(args.database, args.account)
            if args.command == "budget-configure":
                result = budget.configure(Limits(args.window_seconds, args.max_calls,
                    args.max_input_bytes, args.max_output_budget), expected_revision=args.expected_revision)
            elif args.command == "budget-status":
                result = budget.status(first=args.first, limit=args.limit)
            elif args.command == "budget-reconcile":
                result = budget.settle(args.reservation, load(args.usage))
            else:
                result = budget.cancel(args.reservation)
            print(canonical(result))
            return 0
        if args.command == "serve":
            return serve(args)
        if args.command == "propose-kojo":
            result = propose_literal(Workspace(args.workspace), load(args.draft), args.reviewed_id,
                                     start=args.start, end=args.end, encoding=args.encoding)
            print(canonical(result))
            return 0
        destination = approve(load(args.draft), args.reviewed_id, args.library)
        print(canonical({"status": "approved", "artifact": destination.name, "effects": "none"}))
        return 0
    except (AuthoringError, ProviderFailure, ValueError, TypeError, KeyError, OSError, sqlite3.Error) as exc:
        # Do not print endpoint secrets, request content or provider error bodies.
        print(canonical({"status": "error", "error": getattr(exc, "code", type(exc).__name__)}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
