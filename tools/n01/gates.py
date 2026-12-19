"""A local proof for a string argument immediately guarded by TRYCCALLFORM."""
from __future__ import annotations

from .compiler import CATCH_OPS, EVENTS, PrivateRef, PrivateText, Unit
from .symbols import PackageNames
from .terms import (CopyArray, Fill, Format, Literal, Method, NAME, RemoveArray, SharedTextSlot,
                    Slot, SplitText, TextStore, calls, is_text, stable_index)


def _parameter(unit: Unit, slot: Slot) -> bool:
    # ARGS and dynamic private strings are restored on return. A static private
    # parameter can be overwritten by reentry, so check the entire gate below.
    if (not isinstance(slot, Slot) or not is_text(slot) or len(slot.indices) != 1
            or type(slot.indices[0]) is not int or slot.indices[0] < 0):
        return False
    matches = [p for p in unit.params if p.dest == slot]
    if (len(matches) != 1 or type(matches[0].dest) is not type(slot)
            or not isinstance(matches[0].default, Literal) or any(isinstance(d, PrivateRef) for d in unit.private)):
        return False
    owned = [d for d in unit.private if d.name.casefold() == slot.bank.casefold()]
    for op in unit.ops:
        value = op.value
        if isinstance(value, TextStore):
            if value.dest.bank == slot.bank and (value.dest.indices == slot.indices
                                                 or not all(type(i) is int for i in value.dest.indices)):
                return False
        elif op.kind == 'swap-text' and any(cell.bank == slot.bank for cell in value):
            return False
        elif isinstance(value, (CopyArray, SplitText)) and value.dest == slot.bank:
            return False
        elif isinstance(value, (Fill, RemoveArray)) and value.bank == slot.bank:
            return False
        elif op.kind in ('clear-text', 'clear-array') and value == slot.bank:
            return False
    if slot.bank == 'ARGS':
        return type(slot) is Slot and not owned
    return (type(slot) is SharedTextSlot and len(owned) == 1 and isinstance(owned[0], PrivateText)
            and owned[0].name == slot.bank and not owned[0].const and owned[0].size == 1 and slot.indices == (0,))


def _fold(name: str) -> str:
    # Include both dotted and dotless I in the lookup envelope. Never use
    # this approximation as a value of the actual argument.
    return name.casefold().upper().replace('I\u0307', 'I')


def _closed_gates(roots: set[str], caller: str, units: dict[str, Unit], package: PackageNames,
                  ambiguous: set[str]) -> bool:
    # A gate executes before the argument is read again. Check all branches,
    # including calls in operands. Never drop a failing or wrong-kind target.
    active = {caller}
    done = set()

    def visit(name: str) -> bool:
        if name in done:
            return True
        target = units.get(name)
        if (name in active or _fold(name) in ambiguous or len(active) > 64
                or package.labels.get(name) != 1 or target is None
                or target.name != name or target.source_name.casefold() != name or target.issues or not target.ops
                or name in EVENTS or any(isinstance(d, PrivateRef) for d in target.private)):
            return False
        active.add(name)
        for op in target.ops:
            if op.kind in ('try-form', 'try-form-args', 'try-catch-form', 'try-catch-form-args',
                           'call-form', 'try-catch-jump-form', 'call-form-args', 'call-form-method',
                           'call-compound-args', 'try-catch-jump-form-args', 'load', 'save', 'placeholder'):
                return False
            operands = (op.value.dest, op.value.value) if op.kind == 'character-update' else op.value
            for call in calls(operands):
                if not visit(call.name):
                    return False
        active.remove(name)
        done.add(name)
        return True

    return all(visit(name) for name in roots)


def _matching_gates(unit: Unit, op_index: int, slot: Slot, units: dict[str, Unit],
                    package: PackageNames) -> tuple[str, str, set[str]] | None:
    """Prove the guarded read and collect every possible procedure, not its arguments."""
    if (not package or package.opaque or unit.issues or unit.method or not 0 < op_index < len(unit.ops)
            or package.labels.get(unit.name) != 1 or units.get(unit.name) != unit or not _parameter(unit, slot)):
        return None
    gate, site = unit.ops[op_index - 1:op_index + 1]
    if (gate.kind != 'try-catch-form' or not isinstance(gate.value, Format) or len(gate.value.fragments) != 3
            or site.kind != 'call-method' or not isinstance(site.value, Method)
            or not any(type(a) is type(slot) and a == slot for a in site.value.args)
            or any(a is not None and not stable_index(a) for a in site.value.args)):
        return None
    left, hole, right = gate.value.fragments
    if (type(hole) is not type(slot) or hole != slot or not isinstance(left, str) or not NAME.fullmatch(left)
            or not isinstance(right, str) or not right or not NAME.fullmatch('_' + right)):
        return None
    # No numeric transfer may bypass the guard. Lowering already validates
    # structured control flow; require the success arm to have its own CATCH.
    if any(o.kind in ('forward', 'local-goto', 'local-label') for o in unit.ops):
        return None
    depth = 0
    caught = False
    for op in unit.ops[op_index + 1:]:
        if op.kind in CATCH_OPS:
            depth += 1
        elif op.kind == 'catch' and depth == 0:
            caught = True
        elif op.kind == 'end-catch':
            if depth == 0:
                break
            depth -= 1
    else:
        return None
    if not caught:
        return None

    # Probe both case policies, including declarations absent from units.
    head, tail = _fold(left), _fold(right)
    if len(head) != len(left) or len(tail) != len(right):
        return None
    roots = set()
    seen, ambiguous = set(), set()
    for name in package.labels.keys() | units.keys():
        key = _fold(name)
        if key in seen:
            ambiguous.add(key)
        seen.add(key)
        if len(key) < len(head) + len(tail) or not key.startswith(head) or not key.endswith(tail):
            continue
        target = units.get(name)
        if (package.labels.get(name) != 1 or target is None or target.method is not None
                or name in package.integer or name in package.strings):
            return None
        if len(target.source_name) != len(key):
            return None  # A fold expansion could move the hole boundary.
        roots.add(name)
    if not roots or _fold(unit.name) in ambiguous or not _closed_gates(roots, unit.name, units, package, ambiguous):
        return None
    return left, right, roots


def gate_prefixes(unit: Unit, op_index: int, slot: Slot, units: dict[str, Unit],
                  package: PackageNames) -> frozenset[str] | None:
    """Bound the original slot spelling, not the case-folded lookup key."""
    match = _matching_gates(unit, op_index, slot, units, package)
    if match is None:
        return None
    left, right, roots = match
    prefixes = set()
    for name in roots:
        spelling = units[name].source_name
        middle = spelling[len(left):-len(right)]
        if spelling.upper() != _fold(name) or middle.lower() != middle.upper():
            return None
        prefixes.add(middle)
    return frozenset(prefixes)


def gate_targets(unit: Unit, op_index: int, slot: Slot, units: dict[str, Unit],
                 package: PackageNames, suffix: str) -> frozenset[str] | None:
    """Bound existing ordinal dispatch hits, never the runtime argument itself."""
    if not isinstance(suffix, str) or not suffix or not NAME.fullmatch('_' + suffix):
        return None
    match = _matching_gates(unit, op_index, slot, units, package)
    if match is None:
        return None
    left, right, roots = match
    stems = {units[k].source_name[len(left):-len(right)] for k in roots}
    if any(s.lower() != s.upper() for s in stems):
        # A cased gate is evidence only as a passive marker. A call, write,
        # parameter binding or opaque body invalidates the whole projection.
        for key in roots:
            gate = units[key]
            if (gate.params or len(gate.ops) != 1 or gate.ops[0].kind not in ('fallthrough', 'return')
                    or type(gate.ops[0].value) is not int):
                return None

    # Use the folded envelope only to identify possible gate hits, including
    # culture variants. The dispatched suffix and returned names are ordinal.
    gate_keys = {_fold(key) for key in roots}
    tail = suffix.casefold()
    hits = set()
    for key in package.labels.keys() | units.keys():
        if not key.endswith(tail) or _fold(left + key[:-len(tail)] + right) not in gate_keys:
            continue
        target = units.get(key)
        if (package.labels.get(key) != 1 or target is None or target.name != key
                or target.source_name.casefold() != key):
            return None  # A missing declaration is not evidence for a miss.
        spelling = target.source_name
        if spelling.endswith(suffix) and _fold(left + spelling[:-len(suffix)] + right) in gate_keys:
            hits.add(spelling)  # Leave kind, signature and callee failures to bind().

    # A folded-only counterpart cannot stand in for the exact gate pairing.
    if not all(stem + suffix in hits for stem in stems):
        return None
    return frozenset(hits)
