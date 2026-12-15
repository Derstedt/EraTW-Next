"""Typed IR operands for the closed N01 subset. No evaluation or host lookup."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import NamedTuple

from .symbols import Symbols


class Unsupported(ValueError):
    """Outside this dialect. Only fixed category names may be reported."""


class Invalid(ValueError):
    """Malformed within the supported subset."""


# VariableCode + VariableParser: LOCAL and ARG are function-relative arrays,
# not fresh call-frame temporaries. An omitted character owner requires explicit dialect evidence.
ARRAYS = frozenset('LOCAL ARG RESULT FLAG TFLAG TARGET MASTER ASSI PLAYER COUNT DAY TIME MONEY '
                   'SELECTCOM PREVCOM NEXTCOM ASSIPLAY ITEM GLOBAL UP DOWN PALAMLV EXPLV EJAC '
                   'NOITEM LOSEBASE ITEMSALES PBAND BOUGHT'.split()) | frozenset('ABCDEFGHIJKLMNOPQRSTUVWXYZ')
CHAR_ARRAYS = frozenset('BASE MAXBASE ABL TALENT EXP MARK PALAM CFLAG TCVAR RELATION EQUIP TEQUIP '
                        'SOURCE EX JUEL STAIN GOTJUEL NOWEX DOWNBASE CUP CDOWN'.split())
NAMES = frozenset('NAME CALLNAME NICKNAME MASTERNAME'.split())
STRINGS = frozenset('LOCALS ARGS RESULTS STR SAVESTR TSTR GLOBALS ABLNAME TALENTNAME TRAINNAME '
                    'ITEMNAME FLAGNAME TFLAGNAME CFLAGNAME'.split())
# ConstantData.GetKeywordDictionary reuses tables, not necessarily dimensions.
KEYWORDS = {
    'UP': 'PALAM', 'DOWN': 'PALAM', 'JUEL': 'PALAM', 'GOTJUEL': 'PALAM',
    'CUP': 'PALAM', 'CDOWN': 'PALAM', 'LOSEBASE': 'BASE', 'MAXBASE': 'BASE',
    'DOWNBASE': 'BASE', 'NOWEX': 'EX', 'ITEMSALES': 'ITEM', 'TRAINNAME': 'TRAIN',
}
READONLY = frozenset('CHARANUM LINECOUNT ISTIMEOUT LASTLOAD_NO'.split())
NUMBER = re.compile(r'0|[1-9][0-9]{0,18}')
NAME = re.compile(r'[^\W\d]\w*')
# From OperatorCode's priority mask; equal priority reduces left-to-right.
LEVEL = {op: level for level, group in enumerate((
    '&& ||', '& | ^', '== !=', '< > <= >=', '<< >>', '+ -', '* / %'), 1) for op in group.split()}
TOKEN = re.compile(r'\w+|&&|\|\||==|!=|<=|>=|<<|>>|\+\+|--|!&|!\||\^\^|[^ \t]')


class Slot(NamedTuple):
    bank: str
    indices: tuple[int | str, ...]

    def render(self) -> str:
        return ':'.join((self.bank, *map(str, self.indices)))


@dataclass(frozen=True, slots=True)
class Expr:
    op: str
    args: tuple[Operand, ...]


@dataclass(frozen=True, slots=True)
class Draw:
    # Preserve exactly one draw at this position; do not sample or fold it.
    bound: int
    modulo: int | None = None


@dataclass(frozen=True, slots=True)
class Method:
    name: str
    args: tuple[Operand, ...]


Operand = int | Slot | Expr | Draw | Method


def render(value: Operand) -> str:
    if isinstance(value, int):
        return str(value)
    if isinstance(value, Draw):
        return 'RAND:' + str(value.bound if value.modulo is None else value.modulo)
    if isinstance(value, Method):
        return value.name + '(' + ', '.join(map(render, value.args)) + ')'
    if isinstance(value, Slot):
        return value.render()
    if len(value.args) == 1:
        return f'({value.op}{render(value.args[0])})'
    left, right = value.args
    return f'({render(left)} {value.op} {render(right)})'


def unsigned(token: str) -> int:
    if not NUMBER.fullmatch(token) or int(token) > 2**63 - 1:
        raise Invalid('integer')
    return int(token)


def slot(text: str, symbols: Symbols | None = None, *, string: bool = False) -> Slot:
    base, *parts = text.split(':')
    bank = base.upper()
    if bank == 'RAND':
        raise Unsupported('random-policy')
    # VariableParser inserts TARGET only under the verified permissive policy.
    character_array = bank in CHAR_ARRAYS or bank == 'CSTR'
    table = KEYWORDS.get(bank, bank)
    if (character_array and len(parts) < 2) or (bank in NAMES | {'NO'} and not parts):
        if symbols is None or symbols.system_no_target is None:
            raise Unsupported('implicit-target')
        if symbols.system_no_target:
            raise Invalid('target-forbidden')
        parts = ['TARGET', *(parts or ['0'])] if character_array else ['TARGET']
    ordinary = STRINGS if string else ARRAYS
    indices: list[int | str] = []
    for i, part in enumerate(parts):
        key = part.upper()
        if key in ARRAYS:
            indices.append(key)
        elif part.isascii() and part.isdigit():
            indices.append(unsigned(part))
        elif symbols and symbols.headers_known and key in symbols.macros:
            indices.append(symbols.macros[key].number)
        elif (symbols and symbols.headers_known and i == int(character_array)
              and key not in symbols.reserved and key not in symbols.private
              and key not in READONLY | CHAR_ARRAYS | STRINGS | NAMES | {'CSTR', 'NO', 'RAND'}
              and (table, part) in symbols.names):
            indices.append(symbols.names[table, part].number)
        else:
            raise Unsupported('index')
    if not string and symbols and bank in symbols.private:
        if not indices:
            indices.append(0)
        if len(indices) != 1 or not isinstance(indices[0], int) or indices[0] >= symbols.private[bank]:
            raise Invalid('private-index')
        # Identity is relative to the owning Unit, never to the caller.
        return Slot(bank, tuple(indices))
    if bank in ordinary:
        if not indices:
            indices.append(0)
        width = 1
    elif bank in (NAMES if string else {'NO'}):
        width = 1
    elif (string and bank == 'CSTR') or (not string and bank in CHAR_ARRAYS):
        width = 2
    else:
        raise Unsupported('symbol')
    if len(indices) > width:
        raise Invalid('dimension')
    if len(indices) < width:
        raise Unsupported('implicit-target')
    return Slot(bank, tuple(indices))


def expression(text: str, symbols: Symbols | None = None) -> Operand:
    """Integer AST, preserving short-circuit subtrees and operand order, even for literals."""
    tokens = TOKEN.findall(text)
    if len(tokens) > 128:
        raise Unsupported('complexity')
    tokens.append('')
    pos = 0

    def parse(minimum: int) -> Operand:
        nonlocal pos
        token = tokens[pos]
        if not token or token == ')':
            raise Invalid('operand')
        pos += 1
        left: Operand
        if token == '(':
            left = parse(1)
            if tokens[pos] != ')':
                raise Invalid('parentheses')
            pos += 1
        elif token in ('!', '~', '+', '-'):
            if token == '-' and tokens[pos] == '9223372036854775808':
                left = -(2**63)
                pos += 1
            else:
                left = Expr(token, (parse(8),))
        elif token.isascii() and token.isdigit():
            left = unsigned(token)
        elif NAME.fullmatch(token):
            while tokens[pos] == ':':
                if not tokens[pos + 1]:
                    raise Invalid('index')
                token += ':' + tokens[pos + 1]
                pos += 2
            key = token.upper()
            if tokens[pos] == '(':
                if not symbols or token.casefold() not in symbols.methods or key in symbols.reserved:
                    raise Unsupported('function')
                pos += 1
                actual = []
                if tokens[pos] != ')':
                    while True:
                        actual.append(parse(1))
                        if tokens[pos] != ',':
                            break
                        pos += 1
                if tokens[pos] != ')':
                    raise Invalid('method-arguments')
                pos += 1
                left = Method(token.casefold(), tuple(actual))
            elif key in READONLY:
                if symbols and (not symbols.headers_known or key in symbols.reserved):
                    raise Unsupported('scalar-binding')
                left = Slot(key, ())  # Runtime read only; never legal as a destination.
            elif key == 'RAND' or key.startswith('RAND:'):
                if symbols is None or symbols.compati_rand is None:
                    raise Unsupported('random-policy')
                bound = unsigned(key.partition(':')[2] or '0')
                if symbols.compati_rand:
                    left = Draw(32768, bound) if bound else 0
                elif not bound:
                    raise Invalid('random-bound')
                else:
                    left = Draw(bound)
            elif (symbols and symbols.headers_known and key in symbols.macros
                    and key not in ARRAYS | CHAR_ARRAYS | NAMES | STRINGS | READONLY | {'NO', 'RAND', 'CSTR'}):
                left = symbols.macros[key].number
            else:
                left = slot(token, symbols)
        else:
            raise Unsupported('operator')
        while LEVEL.get(tokens[pos], 0) >= minimum:
            operator = tokens[pos]
            pos += 1
            right = parse(LEVEL[operator] + 1)
            left = Expr(operator, (left, right))
        return left

    tree = parse(1)
    if tokens[pos]:
        raise Unsupported('trailing')
    return tree


def arguments(text: str) -> tuple[str, ...]:
    """CALL and label headers support both parenthesized and comma forms."""
    text = text.strip(' \t')
    if not text:
        return ()
    if text.startswith('(') and text.endswith(')'):
        text = text[1:-1].strip(' \t')
        if not text:
            return ()
    elif text.startswith(','):
        text = text[1:]
    else:
        raise Unsupported('arguments')
    items = tuple(s.strip(' \t') for s in text.split(','))
    if not all(items):
        raise Invalid('missing-argument')
    return items


def parameters(text: str) -> tuple[Slot, ...]:
    params = []
    for item in arguments(text):
        if not re.fullmatch(r'ARG(?::[0-9]+)?', item, re.I | re.ASCII):
            raise Unsupported('parameter')
        dest = slot(item)
        if dest in params:
            raise Invalid('duplicate-parameter')
        params.append(dest)
    return tuple(params)


class Counted(NamedTuple):
    counter: Slot
    start: Operand
    limit: Operand
    step: int

    def render(self) -> str:
        return ', '.join((self.counter.render(), render(self.start), render(self.limit), str(self.step)))


class Call(NamedTuple):
    name: str
    args: tuple[Operand, ...]

    def render(self) -> str:
        return self.name + '(' + ', '.join(map(render, self.args)) + ')'


class Store(NamedTuple):
    dest: Slot
    value: Operand
    operator: str = '='

    def render(self) -> str:
        return f'{self.dest.render()} {self.operator} {render(self.value)}'


class Fill(NamedTuple):
    bank: str
    value: Operand

    def render(self) -> str:
        return f'{self.bank}, {render(self.value)}'


class Format(NamedTuple):
    fragments: tuple[str | Operand, ...]

    def render(self) -> str:
        def part(item):
            if isinstance(item, str):
                return ''.join(ENCODE.get(c, c) for c in item)
            if isinstance(item, Slot) and item.bank in NAMES | STRINGS | {'CSTR'}:
                return '%' + item.render() + '%'
            return '{' + render(item) + '}'
        return ''.join(map(part, self.fragments))


def calls(value):
    """Find calls even inside short-circuited terms without evaluating either arm."""
    if isinstance(value, (Method, Call)):
        yield value
    if isinstance(value, (Expr, Method, Call)):
        for child in value.args:
            yield from calls(child)
    elif isinstance(value, Counted):
        yield from calls(value.start)
        yield from calls(value.limit)
    elif isinstance(value, (Store, Fill)):
        yield from calls(value.value)
    elif isinstance(value, Format):
        for part in value.fragments:
            yield from calls(part)


# LexicalAnalyzer.AnalyseFormattedString: these escape forms do not depend on
# a configuration switch. Never fold a conditional or reinterpret escaped text.
ESCAPES = {'s': ' ', 'S': '\u3000', 't': '\t', 'n': '\n',
           **{c: c for c in '\\%{}*+=/$'}}
ENCODE = {c: '\\' + c for c in '\\%{}*+=/$'} | {'\n': r'\n'}


def formatted(text: str, symbols: Symbols | None = None) -> Format | str:
    # Keep interpolation atomic. An escaped newline is part of the string, not
    # a physical line break or a second instruction in the editable draft.
    if re.search(r'([*+=/$])\1\1', text):
        raise Unsupported('format-mode')
    if not any(c in text for c in '\\%{}'):
        return text
    parts: list[str | Operand] = []
    literal: list[str] = []
    pos = 0
    while pos < len(text):
        char = text[pos]
        pos += 1
        if char == '\\':
            if pos == len(text):
                raise Invalid('trailing-escape')
            if text[pos] not in ESCAPES:
                raise Unsupported('format-mode')
            literal.append(ESCAPES[text[pos]])
            pos += 1
        elif char == '}':
            raise Invalid('format-delimiter')
        elif char in '%{':
            if literal:
                parts.append(''.join(literal))
                literal.clear()
            end = text.find('}' if char == '{' else '%', pos)
            if end < 0:
                raise Invalid('format-delimiter')
            body = text[pos:end].strip(' \t')
            if not body or '{' in body or '}' in body:
                raise Invalid('format-delimiter')
            if '\\' in body:
                raise Unsupported('format-mode')
            parts.append(expression(body, symbols) if char == '{' else slot(body, symbols, string=True))
            pos = end + 1
        else:
            literal.append(char)
    if literal:
        parts.append(''.join(literal))
    if len(parts) == 1 and isinstance(parts[0], str) and '\n' not in parts[0]:
        return parts[0]
    return Format(tuple(parts))
