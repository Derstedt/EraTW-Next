"""Local proof windows and ordinal hit projection for guarded decimal dispatch.

The caller must separately prove the zero-initialized private table, complete
writer/reader coverage, row identity and the absence of callbacks in wrappers.
None always means retain the original wide candidate set.
"""
from __future__ import annotations

from collections import Counter
import re

from .compiler import EVENTS, Private, PrivateRef, PrivateText, Unit
from .gates import _fold
from .symbols import PackageNames
from .terms import (Builtin, Expr, Format, FormMethod, Literal, Method, SharedTextSlot,
                    Slot, Store, TextStore, is_text, stable_index)


def _scalar(unit: Unit, slot: Slot, *, text: bool, parameter: bool) -> bool:
    """Match the actual, unaliased storage, not just a bank's spelling."""
    if (not isinstance(slot, Slot) or is_text(slot) != text or len(slot.indices) != 1
            or type(slot.indices[0]) is not int or slot.indices[0] < 0):
        return False
    key = _fold(slot.bank)
    params = [p for p in unit.params if _fold(p.dest.bank) == key and p.dest.indices == slot.indices]
    if (parameter or params) and (len(params) != 1 or type(params[0].dest) is not type(slot)
                                  or params[0].dest != slot or type(params[0].default) is not (Literal if text else int)):
        return False
    owned = [d for d in unit.private if _fold(d.name) == key]
    if not owned:
        return bool(params) and type(slot) is Slot and slot.bank == ('ARGS' if text else 'ARG')
    return (len(owned) == 1 and type(owned[0]) is (PrivateText if text else Private)
            and owned[0].name == slot.bank and slot.indices == (0,) and owned[0].size == 1
            and not owned[0].const and not owned[0].dynamic and type(slot) is (SharedTextSlot if text else Slot))


def _reject_guard(ops):
    # Both SIF and a canonical IF lower to this three-op, terminal false arm.
    check, reject, end = ops
    if (check.kind == 'if' and isinstance(check.value, Expr) and check.value.op == '!'
            and len(check.value.args) == 1 and reject.kind == 'return-text-method'
            and reject.value == Literal('') and end.kind == 'end'):
        return check.value.args[0]
    return None


def dispatch_query(unit: Unit, op_index: int) -> tuple[Method, int] | None:
    """Return the direct lookup and inclusive bound dominating this name read."""
    # domains wires this module into the package proof; reuse its existing
    # owned-vector check without introducing an import-time cycle.
    from .domains import _private_write

    ops = unit.ops
    if (unit.issues or not unit.method or unit.returns != 'str' or type(op_index) is not int
            or not 6 <= op_index < len(ops) or any(isinstance(d, PrivateRef) for d in unit.private)
            or any(o.kind in ('forward', 'local-label', 'local-goto') for o in ops)):
        return None
    site = ops[op_index]
    if (site.kind != 'call-form-method' or not isinstance(site.value, FormMethod)
            or len(site.value.form.fragments) != 2 or not all(map(stable_index, site.value.args))):
        return None
    key, number = site.value.form.fragments
    if (not _scalar(unit, key, text=True, parameter=True) or not _scalar(unit, number, text=False, parameter=True)
            or _fold(key.bank) == _fold(number.bank)):
        return None
    limit = _reject_guard(ops[:3])
    query = _reject_guard(ops[3:6])
    if (not isinstance(limit, Builtin) or limit.name != 'INRANGE' or len(limit.args) != 3
            or type(limit.args[0]) is not Slot or limit.args[0] != number
            or type(limit.args[1]) is not int or limit.args[1] != 0
            or type(limit.args[2]) is not int or not 0 <= limit.args[2] < 2**63
            or type(query) is not Method or query.name == unit.name or query.args != (key, number)
            or type(query.args[0]) is not type(key) or type(query.args[1]) is not type(number)):
        return None
    # Only evaluate disjoint scratch writes before dispatch. A terminal call
    # after the name read does not invalidate it; a jump back into it would.
    for op in ops[6:op_index]:
        if (op.kind not in ('store', 'text-store', 'string-store', 'append-text')
                or not isinstance(op.value, (Store, TextStore)) or not _private_write(unit, op.value)
                or _fold(op.value.dest.bank) in (_fold(key.bank), _fold(number.bank))):
            return None
    return query, limit.args[2]


def registration_gate(unit: Unit, op_index: int) -> tuple[str, str, str] | None:
    """Recognize only the adjacent success call on the very same two slots."""
    ops = unit.ops
    if (unit.issues or unit.method or type(op_index) is not int or not 0 < op_index < len(ops) - 2
            or any(isinstance(d, PrivateRef) for d in unit.private)
            or any(o.kind in ('forward', 'local-label', 'local-goto') for o in ops)):
        return None
    gate, site, miss, end = ops[op_index - 1:op_index + 3]
    if (gate.kind != 'try-catch-form' or not isinstance(gate.value, Format)
            or site.kind != 'call-method' or type(site.value) is not Method or len(site.value.args) != 2
            or miss.kind != 'catch' or end.kind != 'end-catch'):
        return None
    key, number = site.value.args
    if (not _scalar(unit, key, text=True, parameter=True) or not _scalar(unit, number, text=False, parameter=False)
            or _fold(key.bank) == _fold(number.bank)):
        return None
    # Literal runs are optional: formatted() omits empty fragments.
    literals = ['', '', '']
    holes = []
    for part in gate.value.fragments:
        if isinstance(part, str):
            literals[len(holes)] += part
        elif len(holes) < 2:
            holes.append(part)
        else:
            return None
    if (holes != [key, number] or type(holes[0]) is not type(key) or type(holes[1]) is not type(number)
            or not any(literals)):
        return None
    return tuple(literals)


def project_numeric(pattern: tuple[str, str, str], high: int, files: dict[str, tuple[Unit, ...]],
                    package: PackageNames) -> frozenset[str] | None:
    """Project declared hits. An empty set denotes a proven missing counterpart."""
    if (not package or package.opaque or type(high) is not int or not 0 <= high < 2**63
            or not isinstance(pattern, tuple) or len(pattern) != 3 or not any(pattern)
            or not all(isinstance(p, str) and re.fullmatch(r'\w*', p) for p in pattern)):
        return None
    left, join, right = map(_fold, pattern)
    counts = Counter()
    gates = set()
    candidates = set()
    required = set()
    max_width = len(str(high))
    for group in files.values():
        for unit in group:
            raw = unit.source_name
            if not raw and not unit.name:
                continue
            if not raw or raw.casefold() != unit.name:
                return None
            counts[unit.name] += 1
            if raw[-1] in '0123456789':
                candidates.add(raw)
            folded = _fold(raw)
            if not folded.startswith(left) or not folded.endswith(right):
                continue
            core = folded[len(left):len(folded) - len(right)]
            if not core or core[-1] not in '0123456789' or join not in core:
                continue
            # Check every occurrence, even outside the dispatch range: such a
            # gate could reenter the registrar before the setter's range test.
            if (unit.method or unit.name in EVENTS or unit.params or unit.private or unit.issues
                    or unit.name in package.integer or unit.name in package.strings
                    or len(unit.ops) != 1 or unit.ops[0].kind != 'fallthrough'):
                return None
            gates.add(folded)
            # A nonempty set of hits must not hide a different orphan marker.
            # Keep original spelling for the ordinal method lookup. A folded
            # expansion cannot establish the boundaries of the original stem.
            if len(raw) != len(folded) or any(len(p) != len(_fold(p)) for p in pattern):
                return None
            for width in range(1, min(max_width, len(core) - len(join) - 1) + 1):
                digits = core[-width:]
                if not digits.isascii() or not digits.isdecimal():
                    break
                if not core[:-width].endswith(join) or str(int(digits)) != digits or int(digits) > high:
                    continue
                end = len(raw) - len(right) - width - len(join)
                required.add(raw[len(left):end] + digits)
    if counts != package.labels or not gates:
        return None
    if not required.issubset(candidates):
        return frozenset()

    hits = set()
    for raw in candidates:
        # The stem can itself end in digits. Keep a hit for ANY legal split;
        # never prune by target kind, arity, failure or declaration count.
        for width in range(1, min(max_width, len(raw) - 1) + 1):
            digits = raw[-width:]
            if digits[0] not in '0123456789':
                break
            if width > 1 and digits[0] == '0' or int(digits) > high:
                continue
            if left + _fold(raw[:-width]) + join + digits + right in gates:
                hits.add(raw)
                break
    # The binder still checks every declaration for each selected spelling.
    return frozenset(hits) if hits else None
