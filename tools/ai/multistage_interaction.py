"""Read-only A07 support for a trusted host trace; never submits an action."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Wait:
    session: str
    branch: str
    request: int
    decision: str


@dataclass(frozen=True)
class Opportunity:
    """Already bound by the host to the actual following confirmation wait."""

    propose: Wait
    confirm: Wait
    event: str
    participant: str
    candidates: tuple[str, ...]


@dataclass(frozen=True)
class Confirmation:
    wait: Wait
    event: str
    participant: str
    selection: str
    following: Wait
    intent: str


@dataclass(frozen=True)
class Settlement:
    """A host-verified world fact, not a transport acknowledgement or model assertion."""

    observed: Wait
    confirmation: Wait
    event: str
    participant: str
    outcome: str
    intent: str


@dataclass(frozen=True)
class Result:
    status: str
    recordable: bool = False


def _identifier(value) -> bool:
    return isinstance(value, str) and 0 < len(value) <= 160 and all(char.isprintable() for char in value)


def _wait(value) -> bool:
    return (isinstance(value, Wait) and all(_identifier(v) for v in (value.session, value.branch, value.decision))
            and type(value.request) is int and value.request >= 0)


def _advance(previous: Wait, following: Wait) -> bool:
    return (_wait(previous) and _wait(following)
            and (previous.session, previous.branch) == (following.session, following.branch)
            and following.request > previous.request and following.decision != previous.decision)


def assess(opportunity: Opportunity, intent: str, confirmation: Confirmation | None = None,
           settlement: Settlement | None = None, *, current: Wait | None = None) -> Result:
    """Determine if one suggested interaction has actual native confirmation and effect.

    Only the intent may originate from an untrusted model. Other arguments are
    private typed evidence assembled by the host, not external declarations.
    No JSONL/MCP or production consumer is registered until such an adapter exists.
    """
    if (not isinstance(opportunity, Opportunity)
            or not _advance(opportunity.propose, opportunity.confirm)
            or not _identifier(opportunity.event) or not _identifier(opportunity.participant)
            or type(opportunity.candidates) is not tuple or not opportunity.candidates
            or len(opportunity.candidates) > 32 or not all(_identifier(c) for c in opportunity.candidates)
            or len(set(opportunity.candidates)) != len(opportunity.candidates)):
        return Result("unbound-opportunity")
    if not _identifier(intent) or intent not in opportunity.candidates:
        return Result("not-advertised")
    if confirmation is None:
        return Result("awaiting-confirmation")
    binding = (opportunity.event, opportunity.participant)
    if (not isinstance(confirmation, Confirmation)
            or confirmation.wait != opportunity.confirm or confirmation.intent != intent
            or (confirmation.event, confirmation.participant) != binding):
        return Result("stale-confirmation")
    if confirmation.selection in ("refuse", "cancel"):
        return Result("refused")
    if confirmation.selection != "accept" or not _advance(confirmation.wait, confirmation.following):
        return Result("unbound-confirmation")

    if settlement is None:
        return Result("awaiting-native-fact")
    if (not isinstance(settlement, Settlement) or settlement.confirmation != confirmation.wait
            or settlement.observed != confirmation.following or settlement.intent != intent
            or (settlement.event, settlement.participant) != binding):
        return Result("unbound-settlement")
    if current != settlement.observed or not _wait(current):
        return Result("inactive-settlement")
    if settlement.outcome == "refused":
        return Result("refused")
    if settlement.outcome != "recorded":
        return Result("awaiting-native-fact")
    return Result("recorded", recordable=True)
