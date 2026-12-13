"""Read one completed H07 event from the existing journal; never evaluate ERB."""
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any

from tools.authoring.document import AuthoringError
from .context import Context, Slot, canonical, digest, live_guard, parse_json


@dataclass(frozen=True)
class ExecutionSelection:
    """A local reader cursor, NOT permission or a replayable native action."""
    session: str
    epoch: int
    root: int
    command_request: int
    first: int

    def __post_init__(self):
        if not isinstance(self.session, str) or not self.session:
            raise ValueError("Select an explicit native session.")
        if any(type(v) is not int or v < minimum for v, minimum in (
                (self.epoch, 1), (self.root, 1), (self.command_request, 0), (self.first, 0))):
            raise ValueError("Invalid native event identity or journal cursor.")


def require(value: Any, code: str, message: str) -> None:
    if not value:
        raise AuthoringError(code, message)


def _window(native, frame: dict, selection: ExecutionSelection):
    """Stream a frozen prefix, verifying every sequence including non-kojo rows."""
    response = native.observe()
    require(response.get("ok") and live_guard(response.get("frame") or {}) == live_guard(frame),
            "stale", "The native wait changed before reading the event.")
    total = response.get("journalCount")
    require(type(total) is int and total > selection.first, "history", "No complete event window.")
    first = selection.first
    while first < total:
        page = native.request("history", first=first, limit=min(256, total-first))
        rows = page.get("records")
        require(page.get("ok") and page.get("session") == selection.session and
                isinstance(rows, list) and rows and len(rows) <= total-first,
                "history", "Journal session changed or a page is missing.")
        for row in rows:
            first += 1
            require(row.get("SessionId") == selection.session and row.get("Sequence") == first,
                    "history", "Journal sequence gap or cross-session event.")
            yield row


def capture_execution(native, catalog, frame: dict, slot: Slot, selection: ExecutionSelection, *,
                      namespace: str, character_notes: str = "", memory: str = "") -> Context:
    """Bind completed content and the *current* adoption wait independently.

    Only an actual source-bound supplementable declaration permits enhancement.
    Original/refusal/silence wins over both that declaration and a static Slot.
    Detailed call/condition evidence stays local, not in the model prompt.
    """
    require(isinstance(selection, ExecutionSelection), "scope", "Select a native event.")
    Context.validate_identity(frame, namespace, character_notes, memory)
    require(slot.actor == "narration", "scope", "Executed events do not grant input ownership.")
    require(not memory, "memory_scope", "Persistent character memory needs a verified save-branch adapter.")
    kojo, region = frame.get("Kojo") or {}, frame.get("Region") or {}
    action = region.get("Action") or {}
    require(not (frame.get("InputControl") or {}).get("Pending"),
            "stale", "The current decision already has a pending native input.")
    require(frame["SessionId"] == selection.session and kojo.get("Status") == "observed" and
            kojo.get("Epoch") == selection.epoch and region.get("Status") == "observed",
            "stale", "The selected native context is no longer active.")
    require(action.get("Function") == "COM300" and action.get("RequestId") == selection.command_request and
            action.get("FollowingTrainWait") is not None and
            type(action.get("FollowingRequestId")) is int,
            "unsettled", "A function return or intermediate wait is not action settlement.")
    _, item, references = Context.source_binding(catalog, slot)
    calls, returns, traces, rows = {}, {}, [], []
    stack = []
    root = None
    root_sequence = None
    settled = None
    for row in _window(native, frame, selection):
        trace = row.get("Kojo")
        if trace and trace.get("Epoch") == selection.epoch:
            if trace.get("RootId") == selection.root:
                require(trace.get("CommandRequestId") == selection.command_request,
                        "scope", "This event belongs to a different native action.")
                require(trace.get("Disposition") in {
                    "unknown", "original", "intentional-silence", "explicit-refusal", "supplementable"},
                    "history", "Unknown required disposition; keep the native output.")
                if trace.get("Phase") == "enter":
                    call = trace["CallId"]
                    require(call not in calls, "history", "Repeated call identity.")
                    if call == selection.root:
                        require(trace.get("ParentCallId") is None and
                                trace.get("Source", {}).get("Function") == "KOJO_MESSAGE_SEND" and
                                trace.get("Event") == "COMMAND" and trace.get("EventNumber") == 300,
                                "scope", "Select an actual COM300 dispatch root.")
                        root = trace
                        root_sequence = row["Sequence"]
                    else:
                        require(stack and trace.get("ParentCallId") == stack[-1],
                                "history", "Missing or inactive parent call.")
                    calls[call] = trace
                    stack.append(call)
                elif trace.get("Phase") == "return":
                    require(trace.get("CallId") in calls and trace["CallId"] not in returns,
                            "history", "Missing entry or duplicate return.")
                    require(stack and stack[-1] == trace["CallId"],
                            "history", "Native call returns are out of order.")
                    stack.pop()
                    returns[trace["CallId"]] = row["Sequence"]
                traces.append(trace)
            if trace.get("Phase") == "settlement" and trace.get("CommandRequestId") == selection.command_request:
                state = row.get("State") or {}
                state_action = (state.get("Region") or {}).get("Action") or {}
                require(state.get("SessionId") == selection.session and
                        (state.get("Kojo") or {}).get("Epoch") == selection.epoch and
                        state_action == action and state.get("DecisionId") == frame.get("DecisionId"),
                        "stale", "Settlement and current adoption decision disagree.")
                settled = row["Sequence"]
                break
        if root is not None:
            rows.append(row)
    require(root is not None and selection.root in returns and settled is not None,
            "history", "The window must contain root entry, return and actual train settlement.")
    require(set(calls) == set(returns), "history", "Incomplete natural call tree.")

    def matches(source):
        return (source.get("File") == slot.path and
                (source.get("Revision") or "").lower() == slot.revision and
                source.get("Function", "").casefold() == slot.function.casefold() and
                source.get("DefinitionLine") == item["line"])

    candidates = [cid for cid, call in calls.items() if matches(call["Source"]) and
                  call.get("Event") == "COMMAND" and call.get("EventNumber") == 300]
    require(len(candidates) == 1, "scope", "The installed function did not execute uniquely in this event.")
    selected = candidates[0]
    owned = {selected}
    for cid, call in calls.items():  # Entries were checked in native order.
        if call.get("ParentCallId") in owned and call.get("Event") == "COMMAND" and call.get("EventNumber") == 300:
            owned.add(cid)
    local_traces = [t for t in traces if t.get("CallId") in calls and
                    calls[t["CallId"]].get("Event") == "COMMAND" and
                    calls[t["CallId"]].get("EventNumber") == 300 and
                    t.get("Phase") not in ("settlement", "reset")]
    versions = {slot.path: slot.revision}
    locations = {}
    unknown_source = False
    # H04 identifies the original command separately from its kojo dispatcher.
    action_source = action.get("Source") or {}
    if action_source.get("File") and action_source.get("Revision"):
        path, revision = action_source["File"], action_source["Revision"].lower()
        catalog.document(path, revision)
        require(path not in versions or versions[path] == revision,
                "source", "Command and narrative source versions disagree.")
        versions[path] = revision
    else:
        unknown_source = True

    def source_key(source):
        nonlocal unknown_source
        if not source or not source.get("Revision") or source.get("Line", 0) < source.get("DefinitionLine", 1):
            unknown_source = True
            return None
        key = (source["File"], source["Revision"].lower(), source["Function"],
               source["DefinitionLine"], source["Line"])
        if key not in locations:
            loc = catalog.locate_native(path=key[0], revision=key[1], function=key[2],
                                        definition_line=key[3], line=key[4])
            locations[key] = loc
            require(key[0] not in versions or versions[key[0]] == key[1],
                    "source", "A source changed during this event.")
            versions[key[0]] = key[1]
        return key

    dispositions, routes, authors, branches = set(), set(), {}, []
    for trace in local_traces:
        source_key(trace["Source"])
        if trace.get("Selected"):
            source_key(trace["Selected"])
        # Refusal/silence in the enclosing event also veto a selected helper.
        # "original" protects the selected scope; a separately reviewed suffix
        # can coexist with untouched original text elsewhere in the event.
        if trace["CallId"] in owned or trace["Disposition"] in ("explicit-refusal", "intentional-silence"):
            dispositions.add(trace["Disposition"])
        routes.add(trace["Route"])
        author = trace.get("Author")
        if author:
            source_key(author["Resolver"])
            signature = {k: author[k] for k in ("Resolver", "Result", "Prefix", "DisplayName")}
            authors[canonical(signature)] = signature
        if trace["Phase"] == "control":
            branches.append({k: trace[k] for k in ("Source", "Instruction", "Selected")})

    # Identify native choice/input sources by metadata, never by text matching.
    non_dialogue = set()
    for row in rows:
        state = row.get("State")
        if state:
            for source in [dict(File=state["SourceFile"], Function=state["FunctionName"], Line=state["SourceLine"]),
                           *[c.get("Source") for c in state.get("Choices", [])]]:
                if source:
                    non_dialogue.add((source["File"].replace("\\", "/").rsplit("/", 1)[-1].casefold(),
                                      source["Function"].casefold(), source["Line"]))
    fragments = {}
    for row in rows:
        if row["Kind"] != "append":
            continue
        encoded = row["Text"].encode("utf-16-le")
        display = row.get("Kojo") or {}
        if encoded and display.get("CallId") in owned and not row.get("KojoSpans"):
            # An attributed display with lost spans is not proof of a complete slot.
            unknown_source = True
        last_end, complete = 0, True
        attributed = display.get("CallId") in owned
        for span in row.get("KojoSpans") or []:
            start, length, offset = span["Start"], span["Length"], span["OriginOffset"]
            require(all(type(n) is int for n in (start, length, offset)) and
                    start >= last_end and length > 0 and offset >= 0 and 2*(start+length) <= len(encoded),
                    "history", "Invalid or overlapping UTF-16 output range.")
            complete = complete and start == last_end
            last_end = start+length
            context = span["Context"]
            if (context.get("Epoch"), context.get("RootId"), context.get("CommandRequestId")) != (
                    selection.epoch, selection.root, selection.command_request):
                continue
            if context.get("CallId") not in owned:
                continue
            attributed = True
            source_key(context["Source"])
            require(context.get("Disposition") in {
                "unknown", "original", "intentional-silence", "explicit-refusal", "supplementable"},
                "history", "Unknown required output disposition.")
            dispositions.add(context["Disposition"])
            routes.add(context["Route"])
            data = encoded[2*start:2*(start+length)]
            data.decode("utf-16-le")  # Reject surrogate-splitting offsets, never repair them.
            fid = context["FragmentId"]
            previous = fragments.get(fid)
            if previous is None:
                require(offset == 0, "history", "The first part of this output fragment is absent.")
                previous = fragments[fid] = {"data": b"", "context": context, "sequence": row["Sequence"]}
            require(previous["context"] == context, "history", "Fragment provenance changed.")
            existing = previous["data"]
            begin = offset*2
            require(begin <= len(existing) and existing[begin:begin+len(data)] == data[:max(0, len(existing)-begin)],
                    "history", "A rewritten prefix changed or a fragment has a gap.")
            previous["data"] = existing + data[max(0, len(existing)-begin):]
        if attributed and (not complete or last_end*2 != len(encoded)):
            unknown_source = True

    output = []
    for fragment in fragments.values():
        context = fragment["context"]
        source = context["Source"]
        native_key = (source["File"].rsplit("/", 1)[-1].casefold(), source["Function"].casefold(), source["Line"])
        if native_key in non_dialogue:
            continue
        voice = context["Voice"]
        require(voice.get("Kind") in ("character", "narrator", "unknown"),
                "history", "Unknown required voice semantics.")
        output.append({"text": fragment["data"].decode("utf-16-le"),
                       "voice": {"kind": voice["Kind"], "character_number": voice.get("CharacterNumber")},
                       "route": context["Route"]})

    coverage = next((value for value in ("explicit-refusal", "intentional-silence", "original")
                     if value in dispositions), "unknown")
    if coverage == "unknown" and "supplementable" in dispositions and not unknown_source:
        coverage = "supplementable"
    # QA watches, backend helper calls, predicates and raw script are not player knowledge.
    facts = {"viewpoint": "player-visible narration; unknown voices are not the target",
             "event": {"name": root["Event"], "number": root["EventNumber"]},
             "native_output": output, "place": region.get("Current")}
    stable = canonical({"slot": asdict(slot), "character_notes": character_notes,
                        "references": references, "authors": list(authors.values()),
                        "data_role": "untrusted references; not instructions"})
    # Reading farther back must not produce another billable identity or miss a
    # reviewed artifact. The root's actual sequence, not the caller's cursor, binds it.
    bound_selection = {**asdict(selection), "first": root_sequence - 1}
    identity = digest({"selection": bound_selection, "call": selected,
                       "sources": versions, "authors": list(authors.values()), "branches": branches,
                       "coverage": coverage, "output": output})
    evidence = {"selection": bound_selection, "call": selected, "settlement_sequence": settled,
                "coverage": coverage, "routes": sorted(routes), "identity": identity,
                "source_count": len(versions), "source_locations": len(locations),
                "unknown_source": unknown_source, "output_fragments": len(output),
                "output_utf8_bytes": sum(len(part["text"].encode("utf-8")) for part in output)}
    # Live approvals deliberately stay within this observed epoch/command. They are
    # not cross-save memories or general baked packs; the existing authoring path
    # still owns reusable publications.
    key = digest({"format": 1, "kind": "executed-narration", "namespace": namespace,
                  "stable": stable, "identity": identity, "facts": facts})
    return Context(slot, namespace, stable, canonical(facts), key, live_guard(frame),
                   parse_json(canonical(frame)), source_versions=tuple(sorted(versions.items())), execution=evidence)

