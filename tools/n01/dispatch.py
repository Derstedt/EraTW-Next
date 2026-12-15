"""Conservative CALLFORMF filtering against original package spellings."""
from __future__ import annotations

from .terms import (Builtin, Choice, ConditionalText, Draw, Expr, Format, GetNum, Literal,
                    Method, RandomIndex, Slot, StyleRead, is_text)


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
