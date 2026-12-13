"""Private player-side gate for an explicitly opened, reviewed offline supplement.

No launch, model adapter, renderer, action, or public transport is provided here.
The caller owns the existing local sidecar and actual native observer. Construct a
ticket only for an explicitly selected executed event, never a current menu.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from string import hexdigits
from typing import Callable

from tools.ai.context import live_guard
from tools.ai.execution import ExecutionSelection

_MAX_TEXT_BYTES = 4096


@dataclass(frozen=True, slots=True)
class PreviewTicket:
    selection: ExecutionSelection
    guard: str
    generation: int


@dataclass(frozen=True, slots=True)
class ReviewedSupplement:
    """Literal supplement; cannot replace author text or carry cue/input effects."""

    text: str
    identity: str
    ticket: PreviewTicket


def _current(ticket: PreviewTicket, observe: Callable, generation: Callable[[], int]) -> bool:
    # Check generation on both sides of I/O. Closing or changing the panel
    # while native observation is in flight cannot deliver to another panel.
    if type(ticket.generation) is not int or generation() != ticket.generation:
        return False
    try:
        reply = observe()
        frame = reply.get("frame") if isinstance(reply, dict) and reply.get("ok") is True else None
        if not isinstance(frame, dict):
            return False
        kojo = frame.get("Kojo")
        control = frame.get("InputControl")
        request = frame.get("RequestId")
        return (
            frame.get("SessionId") == ticket.selection.session
            and frame.get("Ended") is False and not frame.get("Error")
            and type(request) is int and request >= 0
            and isinstance(kojo, dict) and kojo.get("Status") == "observed"
            and kojo.get("Epoch") == ticket.selection.epoch
            and isinstance(control, dict) and control.get("Pending") is False
            and live_guard(frame) == ticket.guard and generation() == ticket.generation
        )
    except (OSError, ValueError, TypeError):
        return False


def still_current(preview: ReviewedSupplement, observe: Callable, generation: Callable[[], int]) -> bool:
    """Re-observe immediately before presenting; drop the text when false."""
    return _current(preview.ticket, observe, generation)


def read_reviewed_supplement(
    ask: Callable, observe: Callable, ticket: PreviewTicket, generation: Callable[[], int],
) -> ReviewedSupplement | None:
    """Request one offline reading, not generation, with no automatic retry.

    ask must be the existing JSONL channel of a trusted local sidecar. Use its
    status to fail closed before narrate, then accept only an actual reviewed
    library atom bound to the same event and current native guard.
    """
    if not _current(ticket, observe, generation):
        return None
    try:
        status = ask(operation="status")
        policy = status.get("policy") if isinstance(status, dict) and status.get("status") == "ready" else None
        if not isinstance(policy, dict) or policy.get("mode") != "offline" or not _current(ticket, observe, generation):
            return None
        result = ask(operation="narrate", execution=asdict(ticket.selection))
        if not isinstance(result, dict) or result.get("status") != "library" or result.get("effects") != "none" or (
                result.get("guard") != ticket.guard or result.get("placement") != "supplement-after-native-event"):
            return None
        proof, overlay = result.get("execution"), result.get("overlay")
        if not isinstance(proof, dict) or proof.get("coverage") != "supplementable" or (
                not isinstance(overlay, dict) or set(overlay) != {"text", "cues"}):
            return None
        identity = proof.get("identity")
        selected = proof.get("selection")
        fragments = result.get("native_output")
        if (
            not isinstance(identity, str) or len(identity) != 64 or any(c not in hexdigits for c in identity)
            or not isinstance(selected, dict) or not isinstance(fragments, list) or not fragments
        ):
            return None
        actual = asdict(ticket.selection)
        # The producer canonicalizes the reader cursor to the root entry.
        if any(type(selected.get(k)) is not type(actual[k]) or selected[k] != actual[k]
               for k in ("session", "epoch", "root", "command_request")):
            return None
        text = overlay.get("text")
        if (not isinstance(text, str) or not text.strip() or len(text.encode("utf-8")) > _MAX_TEXT_BYTES
                or any(ord(c) < 32 and c not in "\n\t" for c in text) or not isinstance(overlay.get("cues"), list)):
            return None
        # Do not return cue IDs, old menu lines, permissions or model output
        # metadata. Any future renderer must display this as literal text only.
        preview = ReviewedSupplement(text, identity, ticket)
        return preview if still_current(preview, observe, generation) else None
    except (OSError, ValueError, TypeError):
        return None
