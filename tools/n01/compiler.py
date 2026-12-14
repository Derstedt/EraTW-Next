"""N01 private front ends. No evaluator, code execution or source rewriting."""
from __future__ import annotations

import re
from codecs import BOM_UTF8
from dataclasses import dataclass
from enum import IntEnum
from typing import NamedTuple

IR_VERSION = 1
COMPILER = 'n01.1'


class State(IntEnum):
    GENERATED = 0
    LEGACY = 1
    BLOCKED = 2


class Span(NamedTuple):
    line: int
    start: int
    stop: int


class Issue(NamedTuple):
    code: str
    at: Span
    state: State = State.BLOCKED


class Op(NamedTuple):
    kind: str
    value: str | int | None
    at: Span


@dataclass(frozen=True, slots=True)
class Unit:
    name: str
    header: Span
    ops: tuple[Op, ...]
    issues: tuple[Issue, ...]

    @property
    def state(self) -> State:
        return max((i.state for i in self.issues), default=State.GENERATED)


# Deliberately distinct grammars. Never pass unknown author tokens through to ERB.
AUTHOR = {'说': 'PRINTL', '接写': 'PRINT', '等候': 'WAIT', '若': 'IF',
          '否则': 'ELSE', '结束': 'ENDIF', '返回': 'RETURN', '调用': 'CALL'}
TEXT = {'PRINT': 'text', 'PRINTL': 'line', 'PRINTW': 'pause-line',
        'PRINTFORM': 'text', 'PRINTFORML': 'line', 'PRINTFORMW': 'pause-line'}
SIMPLE = {'ELSE': 'else', 'ENDIF': 'end', 'WAIT': 'wait'}
NAME = re.compile(r'[^\W\d]\w*')
NUMBER = re.compile(r'-?(?:0|[1-9][0-9]{0,18})')
GUARD = re.compile(r'FLAG:(0|[1-9][0-9]{0,8})', re.ASCII | re.I)
DYNAMIC = {'CALLFORM', 'TRYCALLFORM', 'JUMPFORM', 'TRYJUMPFORM'}


def lower(raw: bytes, *, author: bool, aliases: dict[str, int]) -> tuple[Unit, ...]:
    """Source-local, unlinked units. Spans address original bytes, not Unicode offsets."""
    offset = len(BOM_UTF8) if raw.startswith(BOM_UTF8) else 0
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError as exc:
        start = offset + exc.start
        pos = Span(raw.count(b'\n', 0, start) + 1, start, offset + exc.end)
        return (Unit('', pos, (), (Issue('encoding', pos),)),)

    units: list[Unit] = []
    header = Span(1, offset, offset)
    name = ''
    ops: list[Op] = []
    errors: dict[str, Issue] = {}
    branches: list[tuple[Span, bool]] = []

    def reject(code: str, at: Span, state: State = State.BLOCKED) -> None:
        if code not in errors:
            errors[code] = Issue(code, at, state)
            ops.clear()

    def finish() -> None:
        if branches:
            reject('unclosed-if', branches[0][0])
        if not ops and not errors:
            reject('empty', header)
        units.append(Unit(name, header, tuple(ops), tuple(errors.values())))
        branches.clear()
        ops.clear()
        errors.clear()

    for number, physical in enumerate(text.split('\n'), 1):
        stop = offset + len(physical.encode('utf-8'))
        at = Span(number, offset, stop - int(physical.endswith('\r')))
        offset = stop + 1
        line = physical.removesuffix('\r').lstrip(' \t')
        if '\r' in line or '\x00' in line:
            reject('control', at)
            continue
        if not line or line.startswith(';'):
            continue
        if (line.startswith('场景 ') if author else line.startswith('@')):
            if name or errors:
                finish()
            header = at
            label = line[3:] if author else line[1:]
            label = label.strip(' \t')
            match = NAME.match(label)
            name = match[0].casefold() if match else ''
            if not match:
                reject('header', at)
            elif match.end() != len(label):
                reject('signature', at, State.BLOCKED if author else State.LEGACY)
            continue
        if not name:
            if not errors:
                header = at
            reject('orphan', at)
            continue
        parts = re.split(r'[ \t]', line, maxsplit=1)
        token, arg = parts[0], parts[1] if len(parts) == 2 else ''
        key = AUTHOR.get(token, '') if author else token.upper()
        if key in TEXT:
            special = ';\\%{}' if 'FORM' in key else ';\\'
            if not author and any(c in arg for c in special):
                reject('format', at, State.LEGACY)
            elif not errors:
                ops.append(Op('text', arg, at))
                if TEXT[key] != 'text':
                    ops.append(Op('newline', None, at))
                if TEXT[key] == 'pause-line':
                    ops.append(Op('wait', None, at))
            continue
        arg = arg.strip(' \t')
        if key == 'IF':
            branches.append((at, False))
            if author:
                index = aliases.get(arg)
            else:
                guard = GUARD.fullmatch(arg)
                index = int(guard[1]) if guard else None
            if type(index) is int and 0 <= index < 10**9:
                if not errors:
                    ops.append(Op('if-flag', index, at))
            elif author or not arg:
                reject('condition', at)
            else:
                reject('expression', at, State.LEGACY)
        elif key in SIMPLE and not arg:
            if key != 'WAIT':
                if not branches or (key == 'ELSE' and branches[-1][1]):
                    reject('branch', at)
                    continue
                opening, _ = branches.pop()
                if key == 'ELSE':
                    branches.append((opening, True))
            if not errors:
                ops.append(Op(SIMPLE[key], None, at))
        elif key == 'RETURN' and NUMBER.fullmatch(arg) and -(2**63) <= int(arg) < 2**63:
            if not errors:
                ops.append(Op('return', int(arg), at))
        elif key == 'CALL' and NAME.fullmatch(arg):
            if not errors:
                ops.append(Op('call', arg.casefold(), at))
        elif not author and key in DYNAMIC and arg:
            reject('dynamic', at, State.LEGACY)
        elif not author and line.startswith(('#', '[')):
            reject('directive', at, State.LEGACY)
        elif not author and key in ('RETURN', 'CALL') and arg:
            reject('operands', at, State.LEGACY)
        else:
            reject('unknown', at)
    finish()
    return tuple(units)
