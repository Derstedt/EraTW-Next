"""N01 private front ends. No evaluator, code execution or source rewriting."""
from __future__ import annotations

import re
from codecs import BOM_UTF8
from dataclasses import dataclass
from enum import IntEnum
from typing import NamedTuple

from .symbols import Symbols
from .terms import (Call, Format, Invalid, NAME, Operand, Slot, Store, Unsupported,
                    arguments, expression, formatted, parameters, slot)

IR_VERSION = 2
COMPILER = 'n01.2'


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


class Inclusive(NamedTuple):
    low: int
    high: int

    def __str__(self) -> str:
        return f'{self.low} TO {self.high}'


class Op(NamedTuple):
    kind: str
    value: str | Operand | Store | Call | Format | tuple[int | Inclusive, ...] | None
    at: Span


@dataclass(frozen=True, slots=True)
class Unit:
    name: str
    header: Span
    ops: tuple[Op, ...]
    issues: tuple[Issue, ...]
    params: tuple[Slot, ...] = ()

    @property
    def state(self) -> State:
        return max((i.state for i in self.issues), default=State.GENERATED)


AUTHOR = {'说': 'PRINTL', '接写': 'PRINT', '等候': 'WAIT', '若': 'IF',
          '否则': 'ELSE', '结束': 'ENDIF', '返回': 'RETURN', '调用': 'CALL',
          '插值': 'PRINTFORM', '插值说': 'PRINTFORML', '赋值': 'SET', '若式': 'IF',
          '另若式': 'ELSEIF', '选择': 'SELECTCASE', '取值': 'CASE',
          '其余': 'CASEELSE', '结束选择': 'ENDSELECT'}
TEXT = {'PRINT': 'text', 'PRINTL': 'line', 'PRINTW': 'pause-line',
        'PRINTFORM': 'text', 'PRINTFORML': 'line', 'PRINTFORMW': 'pause-line'}
DYNAMIC = {'CALLFORM', 'TRYCALLFORM', 'JUMPFORM', 'TRYJUMPFORM'}
FLOW = {'IF', 'ELSE', 'ELSEIF', 'ENDIF', 'SIF', 'SELECTCASE', 'CASE', 'CASEELSE', 'ENDSELECT'}
ASSIGN = re.compile(r'(\w+(?::\w+)*)[ \t]*=(?!=)(.*)')
INTEGER = re.compile(r'-?(?:0|[1-9][0-9]{0,18})')


@dataclass
class Block:
    kind: str
    at: Span
    fallback: bool = False
    has_case: bool = False


def classify(line: str) -> str:
    """Fixed vocabulary only; these are still BLOCKED, not compatibility hits."""
    if '=' in line:
        return 'unsupported-store'
    key = line.upper().split(' ', 1)[0]
    if key.startswith(('PRINT', 'DATA', 'ENDDATA')):
        return 'unsupported-output'
    if key.startswith(('FOR', 'NEXT', 'REPEAT', 'REND', 'WHILE', 'WEND', 'DO', 'LOOP')):
        return 'unsupported-loop'
    if key.startswith(('JUMP', 'TRY', 'GOTO', '$', 'RETURNF')):
        return 'unsupported-transfer'
    return 'unknown'


def lower(raw: bytes, *, author: bool, aliases: dict[str, int],
          symbols: Symbols | None = None) -> tuple[Unit, ...]:
    """Unlinked units. Spans address original bytes, not Unicode offsets."""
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
    params: tuple[Slot, ...] = ()
    ops: list[Op] = []
    errors: dict[str, Issue] = {}
    blocks: list[Block] = []
    skip: Span | None = None
    single: Span | None = None

    def reject(code: str, at: Span, state: State = State.BLOCKED) -> None:
        if code not in errors or state > errors[code].state:
            errors[code] = Issue(code, at, state)
            ops.clear()

    def finish() -> None:
        nonlocal single
        if single:
            reject('dangling-sif', single)
        if skip:
            reject('skip-boundary', skip)
        if blocks:
            reject('unclosed-' + blocks[0].kind, blocks[0].at)
        if not ops and not errors:
            reject('empty', header)
        units.append(Unit(name, header, tuple(ops), tuple(errors.values()), params))
        single = None
        blocks.clear()
        ops.clear()
        errors.clear()

    def statement(line: str, at: Span) -> None:
        nonlocal single
        parts = re.split(r'[ \t]', line, maxsplit=1)
        token, arg = parts[0], parts[1] if len(parts) == 2 else ''
        key = AUTHOR.get(token, '') if author else token.upper()
        top = blocks[-1] if blocks else None
        if top and top.kind == 'select' and not top.has_case and key != 'CASE':
            raise Invalid('missing-case')
        if single and key in FLOW:
            raise Invalid('partial-sif')
        if key in TEXT:
            if 'FORM' in key:
                try:
                    value = formatted(arg, symbols)
                except Unsupported:
                    reject('format', at, State.BLOCKED if author else State.LEGACY)
                    return
            else:
                value = arg
            if not errors:
                ops.append(Op('format' if isinstance(value, Format) else 'text', value, at))
                if TEXT[key] != 'text':
                    ops.append(Op('newline', None, at))
                if TEXT[key] == 'pause-line':
                    ops.append(Op('wait', None, at))
            return

        arg = arg.strip(' \t')
        if key in ('IF', 'SIF', 'ELSEIF'):
            if key == 'ELSEIF':
                if not top or top.kind != 'if' or top.fallback:
                    raise Invalid('branch')
            elif key == 'IF':
                blocks.append(Block('if', at))
            else:
                single = at
            if author and token == '若':
                if arg not in aliases:
                    raise Invalid('condition')
                cond = Slot('FLAG', (aliases[arg],))
            else:
                try:
                    cond = expression(arg, symbols)
                except Unsupported as exc:
                    state = State.LEGACY if key == 'IF' and not author else State.BLOCKED
                    reject('expression-' + str(exc), at, state)
                    return
            if key != 'ELSEIF' and isinstance(cond, Slot) and cond.bank == 'FLAG' and isinstance(cond.indices[0], int):
                op = Op('if-flag', cond.indices[0], at)
            else:
                op = Op('elseif' if key == 'ELSEIF' else 'if', cond, at)
        elif key in ('ELSE', 'ENDIF', 'CASEELSE', 'ENDSELECT'):
            kind = 'if' if key in ('ELSE', 'ENDIF') else 'select'
            if arg or not top or top.kind != kind:
                raise Invalid('branch')
            if key.startswith('END'):
                blocks.pop()
                op = Op('end' if kind == 'if' else 'end-select', None, at)
            else:
                if top.fallback:
                    raise Invalid('branch')
                top.fallback = True
                op = Op('else' if kind == 'if' else 'default', None, at)
        elif key == 'SELECTCASE':
            blocks.append(Block('select', at))
            op = Op('select', expression(arg, symbols), at)
        elif key == 'CASE':
            if not top or top.kind != 'select' or top.fallback:
                raise Invalid('branch')
            top.has_case = True
            cases: list[int | Inclusive] = []
            for item in arg.split(','):
                bounds = re.split(r'[ \t]+TO[ \t]+', item.strip(' \t'), flags=re.I | re.ASCII)
                if len(bounds) > 2 or not all(INTEGER.fullmatch(v) and -(2**63) <= int(v) < 2**63 for v in bounds):
                    raise Unsupported('case-value')
                cases.append(int(bounds[0]) if len(bounds) == 1 else Inclusive(int(bounds[0]), int(bounds[1])))
            op = Op('case', tuple(cases), at)
        elif key == 'WAIT' and not arg:
            op = Op('wait', None, at)
        elif key in ('RETURN', 'CALL'):
            try:
                if key == 'RETURN':
                    if not arg or (INTEGER.fullmatch(arg) and -(2**63) <= int(arg) < 2**63):
                        op = Op('return', int(arg or '0'), at)
                    else:
                        op = Op('return', expression(arg, symbols), at)
                else:
                    match = NAME.match(arg)
                    if not match:
                        raise Invalid('call-name')
                    args = tuple(expression(item, symbols) for item in arguments(arg[match.end():]))
                    op = Op('call', Call(match[0].casefold(), args), at)
            except Unsupported as exc:
                reject('operands-' + str(exc), at, State.BLOCKED if author else State.LEGACY)
                return
        elif not author and key in DYNAMIC and arg:
            reject('dynamic', at, State.LEGACY)
            return
        elif not author and line.startswith(('#', '[')):
            reject('directive', at, State.LEGACY)
            return
        else:
            assign = ASSIGN.fullmatch(arg if author else line)
            if not assign or (author and key != 'SET'):
                raise Invalid(classify(line))
            op = Op('store', Store(slot(assign[1], symbols), expression(assign[2], symbols)), at)
        if not errors:
            ops.append(op)

    for number, physical in enumerate(text.split('\n'), 1):
        stop = offset + len(physical.encode('utf-8'))
        at = Span(number, offset, stop - int(physical.endswith('\r')))
        offset = stop + 1
        line = physical.removesuffix('\r').lstrip(' \t')
        if '\r' in line or '\x00' in line:
            reject('control', at)
            continue
        if not line:
            continue
        if not author:
            # The candidate preserves everything after the first raw PRINT separator.
            if '[[' in line:
                reject('rename', at)
                continue
            if re.split(r'[ \t]', line, maxsplit=1)[0].upper() not in TEXT:
                if ';' in line and line.partition(';')[0].upper() in TEXT:
                    reject('print-separator', at)
                    continue
                if ';!;' in line or ';#;' in line:
                    reject('conditional-comment', at)
                    continue
                line = line.partition(';')[0].rstrip(' \t')
            marker = line.upper() if line.startswith('[') else ''
            if marker == '[SKIPSTART]':
                if skip:
                    reject('nested-skip', at)
                skip = at
                continue
            if marker == '[SKIPEND]':
                if not skip:
                    reject('unexpected-skip', at)
                skip = None
                continue
            if skip and not line.startswith('@'):
                if marker or line.startswith(('{', '}')):
                    reject('complex-skip', at)
                continue
        if not line or line.startswith(';'):
            continue
        if (line.startswith('场景 ') if author else line.startswith('@')):
            if name or errors or skip:
                finish()
            header = at
            params = ()
            label = (line[3:] if author else line[1:]).strip(' \t')
            match = NAME.match(label)
            name = match[0].casefold() if match else ''
            if skip:
                reject('skip-boundary', at)
            if not match:
                reject('header', at)
            elif match.end() != len(label):
                try:
                    params = parameters(label[match.end():])
                except Invalid as exc:
                    reject(str(exc), at)
                except Unsupported:
                    reject('signature', at, State.BLOCKED if author else State.LEGACY)
            continue
        if not name:
            if not errors:
                header = at
            reject('orphan', at)
            continue
        closing = single
        try:
            statement(line, at)
        except (Invalid, Unsupported) as exc:
            reject(str(exc), at)
        if closing:
            if not errors:
                ops.append(Op('end', None, closing))
            single = None
    finish()
    return tuple(units)
