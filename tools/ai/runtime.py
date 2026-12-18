"""Optional sidecar orchestration; ERB remains the only state and timer authority."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import threading
import sqlite3

from tools.authoring.document import AuthoringError
from tools.content.catalog import Catalog
from tools.native_client import NativeClient
from .context import Context, Slot, canonical, digest, live_guard, parse_json, validate_output
from .budget import SharedBudget
from .execution import ExecutionSelection, capture_execution
from .library import lookup, make_draft
from .providers import Provider, ProviderFailure, request_body


@dataclass(frozen=True)
class Policy:
    mode: str = "classic"
    network: bool = False
    npc_choices: bool = False
    player_choices: bool = False
    max_calls: int = 20
    max_total_output_tokens: int = 8192

    def __post_init__(self):
        if self.mode not in {"classic", "offline", "manual", "gaps"}:
            raise ValueError("Unknown AI mode.")
        if any(type(b) is not bool for b in (self.network, self.npc_choices, self.player_choices)):
            raise ValueError("Permissions must be booleans.")
        if any(type(n) is not int or n < 0 for n in (self.max_calls, self.max_total_output_tokens)):
            raise ValueError("Session budgets must be nonnegative integers.")


@dataclass
class Ledger:
    attempts: int = 0
    reserved_or_used_output: int = 0
    usage: list[dict] = field(default_factory=list)


class HybridRuntime:
    """Call from a worker/CLI, not the Godot frame thread.

    A single instance is serial; concurrent callers receive 'busy'. No hidden
    polling, model retries, native timer, persistent world model or side effects
    inside generated narration. Every return carries a live adoption guard.
    """
    def __init__(self, native: NativeClient, catalog: Catalog | None, policy: Policy = Policy(),
                 provider: Provider | None = None, library: Path | None = None,
                 budget: SharedBudget | None = None):
        self.native, self.catalog, self.policy = native, catalog, policy
        self.provider, self.library, self.budget = provider, library, budget
        self._receipt: dict | None = None
        self.ledger = Ledger()
        self._lock = threading.Lock()
        self._last: tuple[str, str, dict] | None = None
        self._attempted: dict[str, str] = {}

    def _observe(self) -> dict:
        response = self.native.observe()
        if not response.get("ok") or not isinstance(response.get("frame"), dict):
            raise AuthoringError("state", "Native observation is unavailable.")
        return response["frame"]

    @staticmethod
    def _result(frame, status, *, context: Context | None = None, **extra):
        if context is not None and context.execution is not None:
            extra.update(execution=context.execution, placement="supplement-after-native-event",
                         native_output=parse_json(context.dynamic)["native_output"])
        return {"status": status, "guard": live_guard(frame),
                "original": frame.get("Lines", []), "overlay": None,
                "effects": "none", **extra}

    def _current(self, context: Context, cancel) -> tuple[bool, dict]:
        latest = self._observe()
        if cancel is not None and cancel.is_set():
            return False, latest
        for path, revision in context.source_versions or ((context.slot.path, context.slot.revision),):
            self.catalog.document(path, revision)
        return live_guard(latest) == context.guard and not latest.get("Ended"), latest

    @staticmethod
    def _permit(frame: dict, slot: Slot) -> dict | None:
        # Installed AI policy is not native control authority. The trusted host
        # grants one decision; this process has no grant/revoke tool.
        access = frame.get("InputControl") or {}
        actor = frame.get("InputActor") or {}
        permit = access.get("Permit")
        if (access.get("Owner") != "agent" or actor.get("Kind") != slot.actor or
                not isinstance(permit, dict) or not isinstance(permit.get("Id"), str) or
                permit.get("SessionId") != frame.get("SessionId") or
                permit.get("DecisionId") != frame.get("DecisionId") or
                permit.get("Actor") != actor):
            return None
        if slot.actor == "npc":
            values = [v["Value"] for v in (frame.get("World") or {}).get("Values", [])
                      if v.get("Key") == slot.actor_key and v.get("Available")]
            if (actor.get("Key") != slot.actor_key or len(values) != 1 or
                    not isinstance(actor.get("Identity"), str) or
                    parse_json(actor["Identity"]) != values[0]):
                return None
        return permit

    def _ask(self, context: Context, task: str, cancel=None) -> tuple[dict, dict]:
        provider = self.provider
        if not self.policy.network or provider is None:
            raise ProviderFailure("offline")
        import os
        if provider.config.key_env and not os.environ.get(provider.config.key_env):
            raise ProviderFailure("no_key")
        prompt = context.prompt(task)
        body = request_body(provider.config, prompt, context.namespace)  # Preflight; no network.
        reserved = provider.config.max_output_tokens
        if (self.ledger.attempts >= self.policy.max_calls or
                self.ledger.reserved_or_used_output + reserved > self.policy.max_total_output_tokens):
            raise ProviderFailure("session_budget")
        if self.budget is not None:
            self._receipt = self.budget.reserve(
                task=task, scope=digest([context.namespace, context.frame["SessionId"]]),
                input_bytes=len(canonical(body).encode("utf-8")), output_tokens=reserved)
        try:
            valid, _ = self._current(context, cancel)
            if not valid:
                raise ProviderFailure("cancelled" if cancel is not None and cancel.is_set() else "stale")
            if self.budget is not None:
                self._receipt = self.budget.dispatch(self._receipt["id"])
        except (AuthoringError, ProviderFailure, ValueError, TypeError, KeyError, OSError, sqlite3.Error):
            if self._receipt is not None and self._receipt["state"] == "reserved":
                self._receipt = self.budget.cancel(self._receipt["id"])
            raise
        self.ledger.attempts += 1
        self.ledger.reserved_or_used_output += reserved
        # Only an actually attempted request consumes the one-shot decision.
        # Missing credentials / preflight budgets did not send anything.
        self._attempted[task] = context.guard
        try:
            value, usage = provider.generate(prompt, context.namespace)
        except ProviderFailure as exc:
            if exc.usage is not None:
                self._account(exc.usage, reserved)
            if self.budget is not None:
                self._receipt = self.budget.settle(self._receipt["id"], exc.usage)
            # Unknown billing after a timeout retains the reservation; no retry.
            raise
        self._account(usage, reserved)
        if self.budget is not None:
            self._receipt = self.budget.settle(self._receipt["id"], usage)
        return validate_output(value, task, context), usage

    def _account(self, usage: dict, reserved: int):
        self.ledger.usage.append(dict(usage))
        actual = usage.get("output")
        if type(actual) is int and actual >= 0:
            self.ledger.reserved_or_used_output += actual - reserved

    def step(self, slot: Slot | None = None, *, namespace: str = "", character_notes: str = "",
             memory: str = "", manual: bool = False, action: bool = False,
             bake: bool = False, retry: bool = False, cancel=None,
             execution: ExecutionSelection | None = None) -> dict:
        if not self._lock.acquire(blocking=False):
            return {"status": "busy", "overlay": None, "effects": "none"}
        frame = {}
        self._receipt = None
        try:
            if any(type(flag) is not bool for flag in (manual, action, bake, retry)) or (action and bake):
                raise ValueError("Explicit boolean action/authoring flags are required.")
            frame = self._observe()
            if self.policy.mode == "classic":
                return self._result(frame, "classic")
            if frame.get("Ended") or frame.get("Error") or frame.get("RequestId", -1) < 0:
                return self._result(frame, "inactive")
            if cancel is not None and cancel.is_set():
                return self._result(frame, "cancelled")
            if slot is None or self.catalog is None:
                return self._result(frame, "unbound_slot")
            if execution is not None and (action or bake):
                return self._result(frame, "execution_is_narration_only")
            if execution is None:
                context = Context.capture(self.catalog, frame, slot, namespace=namespace,
                                          character_notes=character_notes, memory=memory)
            else:
                context = capture_execution(self.native, self.catalog, frame, slot, execution,
                                            namespace=namespace, character_notes=character_notes, memory=memory)
                protected = {"original": "original_preferred", "intentional-silence": "author_silence",
                             "explicit-refusal": "author_refusal", "unknown": "coverage_unknown"}
                disposition = context.execution["coverage"]
                if slot.coverage == "silent":
                    return self._result(frame, "author_silence", context=context)
                if disposition in protected:
                    return self._result(frame, protected[disposition], context=context)
                valid, frame = self._current(context, cancel)
                if not valid:
                    return self._result(frame, "stale", context=context)
            task = "decision" if action else "authoring" if bake else "narration"
            def finish(current_frame, status, **extra):
                if self._receipt is not None:
                    extra["budget"] = self._receipt
                return self._result(current_frame, status, context=context, **extra)

            if bake and (not manual or not slot.bake or self.policy.mode == "offline"):
                return finish(frame, "authoring_not_authorized")
            # Offline mode disables *all* model/control activity, even with credentials.
            if action:
                if self.policy.mode == "offline":
                    return finish(frame, "offline")
                allowed = ((slot.actor == "npc" and self.policy.npc_choices) or
                           (slot.actor == "player" and self.policy.player_choices and manual))
                permit = self._permit(frame, slot)
                if not allowed or not frame.get("Choices") or permit is None:
                    return finish(frame, "control_not_authorized")
                if permit.get("Submitted") or permit.get("Started") or frame["InputControl"].get("Pending"):
                    return finish(frame, "already_attempted")
            elif not bake:
                if context.execution is None and slot.coverage == "silent" and not manual:
                    return finish(frame, "author_silence")
                if self.library is not None:
                    saved = lookup(context, self.library)
                    if saved is not None:
                        valid, current = self._current(context, cancel)
                        return finish(current, "library" if valid else "stale",
                                            overlay=saved if valid else None)
                if not retry and self._last and self._last[:2] == (context.guard, context.key):
                    valid, current = self._current(context, cancel)
                    return finish(current, "session_reuse" if valid else "stale",
                                  overlay=self._last[2] if valid else None)
                if self.policy.mode == "offline":
                    return finish(frame, "offline_miss")
                # Static slot metadata cannot establish what this branch actually printed.
                should_generate = manual or (
                    self.policy.mode == "gaps" and context.execution is not None)
                if not should_generate:
                    return finish(frame, "original_preferred")
            if self._attempted.get(task) == context.guard and not (retry and manual and not action):
                return finish(frame, "already_attempted")
            try:
                output, usage = self._ask(context, task, cancel)
            except ProviderFailure as exc:
                return finish(frame, exc.code, usage=exc.usage)
            valid, current = self._current(context, cancel)
            if not valid:
                return finish(current, "cancelled" if cancel is not None and cancel.is_set()
                                    else "stale", usage=usage)
            if action:
                if output["choice"] is None:
                    return finish(current, "native_default", usage=usage)
                # Marked attempted before sending. A lost reply is not permission to retry.
                try:
                    result = self.native.request("agent_choose", context=frame["DecisionId"],
                                                 value=output["choice"], permit=permit["Id"])
                except (OSError, ValueError):
                    return finish(current, "delivery_unknown", effects="unknown", usage=usage)
                if not result.get("ok"):
                    return finish(current, "native_rejected", usage=usage)
                return finish(current, "queued" if result.get("queued") else "native_rejected",
                                    effects="pending" if result.get("queued") else "none",
                                    usage=usage, native=result)
            if not bake:
                self._last = (context.guard, context.key, output)
            draft = make_draft(context, output, model=self.provider.config.model,
                               wire=self.provider.config.wire, baked=bake)
            return finish(current, "draft" if bake else "generated",
                                overlay=None if bake else output, draft=draft, usage=usage)
        except (AuthoringError, ValueError, TypeError, KeyError, OSError, sqlite3.Error) as exc:
            # Operational errors remain visible; programming errors are not swallowed.
            return self._result(frame, "fallback", error=getattr(exc, "code", type(exc).__name__),
                                budget=self._receipt)
        finally:
            self._lock.release()
