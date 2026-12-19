"""Conservative CALLFORMF filtering against original package spellings."""
from __future__ import annotations

import re

from .compiler import ASSIGN, Unit
from .terms import (NAME, QUOTED, Builtin, Choice, ConditionalText, Draw, Expr, Format,
                    GetNum, Invalid, Literal, Method, RandomIndex, Slot, StyleRead,
                    Unsupported, arguments, is_text, strip_comment)


def rejected_literal_entries(raw: bytes, unit: Unit, stop: int, key: str, selector: int,
                             prefix: int, arity: int) -> tuple[tuple[int, Method], ...] | None:
    """Recover only literal routing evidence from otherwise rejected ERB units.

    This is not a call to link or emit. Non-routing arguments remain unknown,
    and the original rejection is untouched. The caller must reconcile all
    occurrences against the independent whole-snapshot inventory.
    """
    if (not unit.issues or not 0 <= unit.header.start <= unit.header.stop <= stop <= len(raw)
            or not key or not 0 <= selector < arity <= 256 or not 0 <= prefix < arity or selector == prefix):
        return None
    try:
        body = raw[unit.header.start:stop].decode('utf-8')
    except UnicodeDecodeError:
        return None
    if key not in body.casefold():
        return ()
    token = re.compile(r'(?<!\w)' + re.escape(key) + r'(?!\w)')
    entries = []
    joined = False
    for line, physical in enumerate(body.split('\n'), unit.header.line):
        row = physical.removesuffix('\r').strip(' \t')
        if row in ('{', '}'):
            joined = row == '{'
            continue
        if not token.search(row.casefold()):
            continue
        if not joined and row.startswith(';') and not row.startswith((';#;', ';!;')):
            continue
        if joined or any(mark in row for mark in ('[[', ';#;', ';!;', '\x00', '\r')):
            return None
        assignment = ASSIGN.fullmatch(strip_comment(row).rstrip(' \t'))
        if not assignment or assignment[2] != '=':
            return None
        rhs = assignment[3].lstrip(' \t')
        name = NAME.match(rhs)
        if not name or name[0].casefold() != key:
            return None
        tail = rhs[name.end():].lstrip(' \t')
        if not tail.startswith('('):
            return None
        try:
            fields = arguments(tail)
        except (Invalid, Unsupported):
            return None
        if len(fields) != arity:
            return None
        projected = [None] * arity
        for index in (selector, prefix):
            if not QUOTED.fullmatch(fields[index]):
                return None
            projected[index] = Literal(fields[index][1:-1])
        entries.append((line, Method(key, tuple(projected))))
    return tuple(entries)


def normal_text_outputs(unit: Unit) -> frozenset[str] | None:
    """Bound normal results of a one-argument SELECT mapper, not its effects.

    The caller must still link and execute the unique mapper. In particular, a
    failed lookup throws; the structural return following THROW is unreachable.
    """
    ops = unit.ops
    if (unit.issues or not unit.method or unit.returns != 'str' or len(unit.params) != 1
            or len(ops) < 6 or len(ops) % 2 or ops[0].kind != 'select'
            or [op.kind for op in ops[-3:]] != ['end-select', 'throw', 'return-text-method']):
        return None
    param = unit.params[0]
    if not isinstance(param.default, Literal) or ops[0].value != param.dest:
        return None
    results = set()
    for i in range(1, len(ops) - 3, 2):
        arm, result = ops[i], ops[i + 1]
        if (arm.kind == 'case' and (not arm.value or not all(isinstance(key, Literal) for key in arm.value))
                or arm.kind not in ('case', 'default') or result.kind != 'return-text-method'):
            return None
        if isinstance(result.value, Literal):
            results.add(result.value.text)
        elif arm.kind == 'case' and result.value == param.dest:
            # The host compares equal strings ordinally. No intervening operation
            # can change the slot between selecting this arm and returning it.
            results.update(key.text for key in arm.value)
        else:
            # A default arm returning its input is unbounded: it cannot certify
            # a finite dispatch domain.
            return None
    return frozenset(results)


class _Limit(Exception):
    pass


def _decimal_ends(name: str, starts: set[int]) -> set[int]:
    # NativePart passes no width. Keep every canonical Int64 prefix, since the
    # next fragment may itself start with a digit.
    ends = set()
    for start in starts:
        negative = name.startswith('-', start)
        first = start + int(negative)
        if name.startswith('0', first):
            if not negative:
                ends.add(first + 1)
            continue
        limit = 2**63 if negative else 2**63 - 1
        number = 0
        for j in range(first, min(len(name), first + 19)):
            if not '0' <= name[j] <= '9':
                break
            number = 10 * number + ord(name[j]) - ord('0')
            if number > limit:
                break
            ends.add(j + 1)
    return ends


def may_name(form: Format, spelling: str) -> bool:
    """False excludes a spelling. True leaves all normal binding checks in force."""
    size = len(spelling)
    if size > 512:  # Native identifier limit. Leave malformed names to validation.
        return True
    budget = 32768

    def spend(cost: int) -> None:
        nonlocal budget
        budget -= cost
        if budget < 0:
            raise _Limit

    def check_expr(expr: Expr, depth: int) -> None:
        # Bound the recursive type query before calling is_text on a compound expression.
        if depth > 32:
            raise _Limit
        spend(1 + len(expr.args))
        for child in expr.args:
            if isinstance(child, Expr):
                check_expr(child, depth + 1)

    def advance(value, starts: set[int], depth: int) -> set[int]:
        if not starts:
            return set()
        if depth > 32:
            raise _Limit
        spend(1 + len(starts))
        if isinstance(value, Format):
            spend(len(value.fragments))
            for part in value.fragments:
                starts = advance(part, starts, depth + 1)
                if not starts:
                    break
            return starts
        if isinstance(value, (Choice, ConditionalText)):
            if type(value.test) is int:
                return advance(value.yes if value.test else value.no, starts, depth + 1)
            return advance(value.yes, starts, depth + 1) | advance(value.no, starts, depth + 1)
        if isinstance(value, Literal):
            value = value.text
        if isinstance(value, Expr):
            check_expr(value, depth)
            if value.op in ('+', '-') and len(value.args) == 1 and type(value.args[0]) is int:
                magnitude = value.args[0]
                if 0 <= magnitude < 2**63:
                    value = -magnitude if value.op == '-' else magnitude
        if type(value) is int:
            if not -(2**63) <= value < 2**63:
                raise _Limit
            value = str(value)
        if isinstance(value, str):
            spend(len(starts) * len(value))
            return {i + len(value) for i in starts if spelling.startswith(value, i)}
        if isinstance(value, (Slot, Method, Builtin, Draw, RandomIndex, GetNum, StyleRead, Expr)) and not is_text(value):
            spend(20 * len(starts))
            return _decimal_ends(spelling, starts)
        # Unknown text can emit an empty string or consume any suffix prefix.
        # The earliest possible start subsumes all later starts.
        spend(size + 1)
        return set(range(min(starts), size + 1))

    try:
        return size in advance(form, {0}, 0)
    except _Limit:
        return True
