"""N01 private front ends. No evaluator, code execution or source rewriting."""
from __future__ import annotations

import re
from codecs import BOM_UTF8
from dataclasses import dataclass, field, replace
from enum import IntEnum
from typing import NamedTuple

from .symbols import BUILTINS, FALLEN_DEFAULTS, HOST_FUNCTIONS, LETTER_BANKS, PURE_BUILTINS, Symbols, _IDENTIFIER, _PACKAGE_HEAD
from .terms import (ARRAYS, CHAR_ARRAYS, NAMES, READONLY, STRINGS, Builtin, Call, Counted, Fill, Format, Invalid, Method, StyleRead,
                    Button, Choice, CopyArray, DataGroups, Expr, FormCall, FormMethod, GetNum, Index, KeywordIndex, Literal, NAME, NUMBER, Operand, Parameter,
                    BareFirst, BareSlot, BareTextSlot, PaddedInteger, QUOTED, RandomRange, RemoveArray, SharedTextSlot, Slot, SplitText, Store,
                    _builtin, _const_vector_axis, _quoted_end, _unquote, PaddedText, price_read, direct_int_cell,
                    TEXT_BANKS, TextStore, Unsupported, stable_index, tcvar_text_destination,
                    arguments, bank_name, calls, dynamic_name, expression, formatted, integer_literal,
                    interpolation_end, is_text, parameters, render, resolve_conditional_renames, slot, strip_comment)

IR_VERSION = 66
COMPILER = 'n01.77'


# IdentifierDictionary.IsEventLabelName is an exact list, not a prefix test.
EVENTS = frozenset('eventfirst eventtrain eventshop eventbuy eventcom eventturnend eventcomend '
                   'eventend eventload before_throw before_error'.split())
SYSTEM = EVENTS | frozenset('show_status show_usercom usercom source_check calltrainend show_juel '
                            'show_ablup_select userablup show_shop saveinfo usershop title_loadgame '
                            'system_autosave system_title system_loadend'.split())
SYSTEM_NUMBER = re.compile(r'(?:com|com_able|ablup)[0-9]+')
# Single system dispatch only. SHOP, TRAIN and ABLUP need more callbacks.
BEGIN_ENTRIES = {'TITLE': 'SYSTEM_TITLE', 'FIRST': 'EVENTFIRST',
                 'AFTERTRAIN': 'EVENTEND', 'TURNEND': 'EVENTTURNEND'}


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
    # Local manifest key and unit ordinal, never part of the aggregate report.
    via: tuple[str, int] | None = None


class Inclusive(NamedTuple):
    low: Operand
    high: Operand

    def __str__(self) -> str:
        return f'{render(self.low)} TO {render(self.high)}'


class Private(NamedTuple):
    name: str
    size: int
    dynamic: bool
    at: Span
    initial: tuple[int, ...] = ()
    const: bool = False


class PrivateMatrix(NamedTuple):
    name: str
    size: int
    dynamic: bool
    at: Span
    second: int
    initial: tuple[int, ...] = ()


class PrivateText(NamedTuple):
    name: str
    size: int
    dynamic: bool
    at: Span
    initial: tuple[str, ...]
    const: bool


class PrivateRef(NamedTuple):
    name: str
    text: bool
    at: Span


class CaseTest(NamedTuple):
    operator: str
    value: int | Slot | Expr

    def __str__(self) -> str:
        return f'IS {self.operator} {render(self.value)}'


class BitWrite(NamedTuple):
    dest: Slot
    bits: tuple[int | Slot, ...]


CaseValue = int | Inclusive | CaseTest | Literal | GetNum | Slot | Method | Expr


class RowFill(NamedTuple):
    dest: Slot
    value: Operand
    start: Operand | None
    end: Operand | None


class Op(NamedTuple):
    kind: str
    value: str | Operand | Store | TextStore | SplitText | CopyArray | Button | DataGroups | tuple[Format | str, ...] | Fill | RowFill | Counted | Call | FormCall | FormMethod | Format | BitWrite | tuple[int, str] | tuple[CaseValue, ...] | tuple[Slot, Operand, Operand] | tuple[Slot, str] | tuple[Operand, ...] | None
    at: Span
    # Source binding constraint, not part of the canonical author operation.
    exact_target: str | None = None


@dataclass(frozen=True, slots=True)
class Unit:
    name: str
    header: Span
    ops: tuple[Op, ...]
    issues: tuple[Issue, ...]
    params: tuple[Parameter, ...] = ()

    private: tuple[Private | PrivateText | PrivateMatrix | PrivateRef, ...] = ()
    method: Span | None = None
    source_name: str = ''
    returns: str | None = None
    empty_candidate: bool = False
    adapted_return: bool = False
    local_size: int | None = None
    locals_size: int | None = None

    @property
    def state(self) -> State:
        return max((i.state for i in self.issues), default=State.GENERATED)


AUTHOR = {'说': 'PRINTL', '接写': 'PRINT', '等候': 'WAIT', '若': 'IF',
          '否则': 'ELSE', '结束': 'ENDIF', '返回': 'RETURN', '调用': 'CALL',
          '插值': 'PRINTFORM', '插值说': 'PRINTFORML', '纯文本': 'PRINTPLAIN', '纯文本插值': 'PRINTPLAINFORM',
          '赋值': 'SET', '若式': 'IF', '交换': 'SWAP', '拆分': 'SPLIT', '复制数组': 'ARRAYCOPY', '清空数组': 'CLEAR_ARRAY',
          '随机输出': 'PRINTDATA', '随机输出行': 'PRINTDATAL', '候选': 'DATAFORM', '结束随机输出': 'ENDDATA',
          '另若式': 'ELSEIF', '选择': 'SELECTCASE', '取值': 'CASE',
          '其余': 'CASEELSE', '结束选择': 'ENDSELECT', '整列': 'VARSET',
          '方法': '#FUNCTION', '字符串方法': '#FUNCTIONS', '方法返回': 'RETURNF', '私有': '#DIM', '私有字符串': '#DIMS',
          '占位': 'PLACEHOLDER', '前跳': 'FORWARD', '执行方法': 'CALLF', '清空整列': 'CLEAR_TEXT', '恢复字色': 'RESETCOLOR',
          '局部容量': '#LOCALSIZE', '局部字符串容量': '#LOCALSSIZE', '设置字体': 'SETFONT',
          '限时等候': 'TWAIT', '退出游戏': 'QUIT', '切换场景': 'BEGIN',
          '输出字符串': 'PRINTS', '输出字符串行': 'PRINTSL', '输出字符串等待': 'PRINTSW',
          '逐项输出': 'PRINTV', '逐项输出行': 'PRINTVL', '逐项输出等待': 'PRINTVW',
          '计数': 'FOR', '下次': 'NEXT', '重复': 'REPEAT', '结束重复': 'REND',
          '当': 'WHILE', '结束当': 'WEND', '执行': 'DO', '循环若': 'LOOP',
          '跳出': 'BREAK', '继续循环': 'CONTINUE', '转入': 'JUMP', '自然结束': 'FALLTHROUGH',
          '字色': 'SETCOLOR', '底色': 'SETBGCOLOR', '恢复底色': 'RESETBGCOLOR',
          '字形': 'FONTSTYLE', '加粗': 'FONTBOLD', '倾斜': 'FONTITALIC', '恢复字形': 'FONTREGULAR',
          '分隔线': 'DRAWLINE', '清行': 'CLEARLINE', '自定分隔线': 'DRAWLINEFORM', '跳过显示': 'SKIPDISP',
          '存档': 'SAVEDATA', '读档': 'LOADDATA',
          '输入整数': 'INPUT', '输入文本': 'INPUTS', '置位': 'SETBIT', '清位': 'CLEARBIT', '翻位': 'INVERTBIT'}
# Keep D output atomic: skip/style scope includes interpolation, newline and wait.
DEFAULT_OUTPUT = {
    'default-text': ('原色接写', '原色插值'),
    'default-line': ('原色说', '原色插值说'),
    'default-pause-line': ('原色说等候', '原色插值说等候'),
}
TEXT = {'PRINT': 'text', 'PRINTL': 'line', 'PRINTW': 'pause-line',
        'PRINTFORM': 'text', 'PRINTFORML': 'line', 'PRINTFORMW': 'pause-line',
        'PRINTPLAINFORM': 'plain-format'}
for suffix, mode in (('', 'default-text'), ('L', 'default-line'), ('W', 'default-pause-line')):
    for command, word in zip(('PRINTD', 'PRINTFORMD'), DEFAULT_OUTPUT[mode]):
        TEXT[command + suffix] = mode
        AUTHOR[word] = command + suffix
# These operations carry native layout/wait flags and must not be split.
FORM_OUTPUT = {'PRINTFORM' + suffix: 'format-' + suffix.lower()
               for suffix in ('C', 'LC', 'CK', 'LCK', 'CD', 'LCD', 'K', 'KL', 'KW')}
FORM_OUTPUT['REUSELASTLINE'] = 'reuse-line'
FORM_OUTPUT['DEBUGPRINTFORM'] = 'debug-format'
FORM_OUTPUT['DEBUGPRINTFORML'] = 'debug-format-line'
RAW_OUTPUT = {'PRINTPLAIN': 'plain-text', 'DEBUGPRINT': 'debug-format', 'DEBUGPRINTL': 'debug-format-line'}
BUTTONS = {'PRINTBUTTON': 'button', 'PRINTBUTTONC': 'button-c', 'PRINTBUTTONLC': 'button-lc'}
DATA_OUTPUT = {'PRINTDATA': 'data-groups', 'PRINTDATAL': 'data-groups-line', 'PRINTDATAW': 'data-groups-wait',
               'PRINTDATAD': 'data-groups-d', 'PRINTDATADL': 'data-groups-d-line', 'PRINTDATADW': 'data-groups-d-wait'}
VALUE_OUTPUT = {'PRINTV': 'print-values', 'PRINTVL': 'print-values-line', 'PRINTVW': 'print-values-wait'}
# A semicolon immediately after an opcode can be a command separator.
# Reject it before strip_comment can turn an operand or raw body into a blank.
PRINT_SEPARATORS = (TEXT.keys() | RAW_OUTPUT.keys() | FORM_OUTPUT.keys() | BUTTONS.keys() | DATA_OUTPUT.keys() | VALUE_OUTPUT.keys()
                    | {'DATA', 'DATAFORM', 'DATALIST', 'ENDLIST', 'ENDDATA', 'SKIPDISP', 'REDRAW', 'TRYCALLFORM', 'TRYCCALLFORM',
                       'TRYCJUMPFORM'})
OUTPUT_WORDS = {kind: '排版插值' + command[9:] for command, kind in FORM_OUTPUT.items()}
OUTPUT_WORDS.update({'debug-format': '调试插值', 'debug-format-line': '调试插值行', 'reuse-line': '复用末行',
                     'button': '按钮', 'button-c': '按钮C', 'button-lc': '按钮LC',
                     'data-groups': '随机输出', 'data-groups-line': '随机输出行', 'data-groups-wait': '随机输出等待',
                     'data-groups-d': '原色随机输出', 'data-groups-d-line': '原色随机输出行', 'data-groups-d-wait': '原色随机输出等待'})
AUTHOR.update({OUTPUT_WORDS[kind]: command for command, kind in (FORM_OUTPUT | BUTTONS | DATA_OUTPUT).items()})
AUTHOR['正则替换至结果'] = 'REPLACE'
AUTHOR.update({'调试开始': '[IF_DEBUG]', '调试结束': '[ENDIF]', '重绘': 'REDRAW', '求幂写入': 'POWER', '倍率写入': 'TIMES'})
RESTART_WORDS = {'restart-method': '重启方法', 'restart-procedure': '重启过程',
                 'restart-text-method': '重启字符串方法'}
AUTHOR['局部标记'] = 'LOCAL_ANCHOR'
AUTHOR.update({'选择定点': 'CASE_POINT', '选择转往': 'CASE_GOTO'})
AUTHOR.update(dict.fromkeys(RESTART_WORDS.values(), 'RESTART'))
AUTHOR.update({'候选组': 'DATALIST', '结束候选组': 'ENDLIST', '原文候选': 'DATA'})
FORM_TRANSFERS = {'CALLFORM': 'CALL', 'JUMPFORM': 'JUMP',
                  'TRYCALLFORM': 'TRYCALL', 'TRYJUMPFORM': 'TRYJUMP'}
AUTHOR.update({'插值调用': 'CALLFORM', '插值执行方法': 'CALLFORMF', '移除数组段': 'ARRAYREMOVE', '抛错': 'THROW',
               '尝试调用': 'TRYCALL', '尝试转入': 'TRYJUMP', '尝试插值调用': 'TRYCALLFORM',
               '捕获插值调用': 'TRYCCALLFORM', '捕获插值转入': 'TRYCJUMPFORM', '捕获': 'CATCH', '结束捕获': 'ENDCATCH'})
# U+FF06 is part of the host identifier, not the ASCII '&' operator.
# Restrict it to procedure heads and static calls, never variables or methods.
_PROCEDURE_NAME = re.compile(NAME.pattern + r'(?:＆\w+)*')
# Only a literal identifier with optional constant, unpadded interpolation.
FORM_PART = re.compile(r'\w+|\{(0|[1-9][0-9]{0,18})\}|%"(\w+)"%')


def fixed_target(arg: str) -> tuple[str, str] | None:
    pos = 0
    pieces = []
    while match := FORM_PART.match(arg, pos):
        if match[1] and int(match[1]) >= 2**63:
            return None
        pieces.append(match[1] or match[2] or match[0])
        pos = match.end()
    rest = arg[pos:].lstrip(' \t')
    name = ''.join(pieces)
    if not NAME.fullmatch(name) or (rest and rest[0] not in '(,'):
        return None
    return name, rest


LOOP_END = {'NEXT': 'for', 'REND': 'repeat', 'WEND': 'while', 'LOOP': 'do'}
LOOPS = frozenset(LOOP_END.values())
# Each admitted body emits exactly one non-partial host instruction.
_DEBUG_SIF_BODY = frozenset({'store', 'string-store', 'text-store', 'append-text', 'call', 'call-method',
                             'text', 'format', 'sif-line', 'print-string', 'print-string-line'})
CATCH_OPS = frozenset({'try-catch-form', 'try-catch-form-args', 'try-catch-jump-form', 'try-catch-jump-form-args'})
CATCH_FLOW = {'TRYCCALLFORM', 'TRYCJUMPFORM', 'CATCH', 'ENDCATCH'}
FLOW = CATCH_FLOW | {'FOR', 'REPEAT', 'WHILE', 'DO', *LOOP_END, 'IF', 'ELSE', 'ELSEIF', 'ENDIF', 'SIF', 'SELECTCASE', 'CASE', 'CASEELSE', 'ENDSELECT'}
# Bound nesting for lvalues. Each alternative consumes either a parenthesized
# atom or a single non-parenthesis, so malformed input cannot split runs many ways.
_PAREN = r'\([^()\r\n]*\)'
for _level in range(7):
    _PAREN = r'\((?:[^()\r\n]|' + _PAREN + r')*\)'
_SUBS = r'(?::(?:\w+|' + _PAREN + r'))*'
ASSIGN = re.compile(r'(\w+' + _SUBS + r')[ \t]*([+\-*/%]?=)(?!=)(.*)')
# SET lexes the left side as tokens. Do not widen the general lvalue grammar.
_TCVAR_STORE = re.compile(r'TCVAR[ \t]*:[ \t]*(TARGET|MASTER|[0-9]+)[ \t]*:[ \t]*('
                          + _IDENTIFIER.pattern + r')[ \t]*=[ \t]*(-?[0-9]+)')
# One complete invocation only. Drafts enclose the same index in parentheses.
_INDEXED_STORE = re.compile(r'(\w+):(\()?(' + NAME.pattern + _PAREN + r')(?(2)\))[ \t]*=[ \t]*([0-9]+)')
_MASK_UPDATE = re.compile(r'((?ai:STAIN|CFLAG|TEQUIP)' + _SUBS + r')[ \t]*([|&^]=)(?!=)(.*)')
TEXT_ASSIGN = re.compile(r'(\w+)(' + _SUBS + r")[ \t]*('=|\+=|=(?!=))(.*)")
STEP = re.compile(r'(\w+' + _SUBS + r')[ \t]*(\+\+|--)')
_OR_UPDATE = re.compile(r'(\w+' + _SUBS + r')[ \t]*\|=(?!=)(.*)')
DECL = re.compile(r'(?:(STATIC|DYNAMIC)[ \t]+)?([^\W\d]\w*)(?:[ \t]*,[ \t]*([1-9][0-9]{0,6}))?', re.I)
RESERVED = ARRAYS | CHAR_ARRAYS | STRINGS | NAMES | READONLY | FLOW | TEXT.keys() | set(AUTHOR.values()) | {
    'RAND', 'NO', 'CSTR', 'DYNAMIC', 'STATIC', 'CONST', 'REF', 'GLOBAL', 'SAVEDATA', 'CHARADATA',
    'CALL', 'RETURN', 'RETURNF', 'VARSET', 'WAIT', 'TO', 'IS'}
# ff3ce7e VariableData.cs:158–360: union of both registration tables, by key
# (including aliases), not just the subset we support as operands.
SYSTEM_VARIABLES = ARRAYS | CHAR_ARRAYS | STRINGS | NAMES | READONLY | frozenset('''
    ARGF LOCALF RESULTF RAND RANDDATA NO CSTR ISASSI SAVEDATA_TEXT CDFLAG DITEMTYPE DA DB DC DD DE TA TB
    ITEMPRICE BASENAME CDFLAGNAME1 CDFLAGNAME2 CSTRNAME DAYNAME EQUIPNAME EXNAME EXPNAME GLOBALNAME
    GLOBALSNAME MARKNAME MONEYNAME PALAMNAME SAVESTRNAME SOURCENAME STAINNAME STRNAME TCVARNAME
    TEQUIPNAME TIMENAME TSTRNAME
    GAMEBASE_ALLOWVERSION GAMEBASE_AUTHER GAMEBASE_AUTHOR GAMEBASE_DEFAULTCHARA GAMEBASE_GAMECODE
    GAMEBASE_INFO GAMEBASE_NOITEM GAMEBASE_TITLE GAMEBASE_URL GAMEBASE_VERSION GAMEBASE_VERSIONNAME GAMEBASE_YEAR
    DRAWLINESTR EMUERA_VERSION LASTLOAD_TEXT LASTLOAD_VERSION MONEYLABEL WINDOW_TITLE
    __FILE__ __FUNCTION__ __INT_MAX__ __INT_MIN__ __LINE__
'''.split())
# Additional reserved words for the narrow private-parameter path only.
PRIVATE_RESERVED = RESERVED | FORM_TRANSFERS.keys() | {
    'INT', 'REFFUNC', 'PRIVATE', 'REFF', '__DEBUG__', '__SKIP__', '_', 'VARIADIC', 'ARGF', 'LOCALF', 'RESULTF'}
INTEGER = re.compile(r'-?(?:0|[1-9][0-9]{0,18})')

# Draft-only command spellings. Do not reserve more names for method lookup.
AUTHOR.update({'读取时间': 'GETTIME', '重置污渍': 'RESET_STAIN', '全员写列': 'CVARSET', '限时输入整数': 'TINPUT'})


@dataclass
class Block:
    kind: str
    at: Span
    fallback: bool = False
    has_case: bool = False
    counter: Slot | None = None
    text_selector: bool | None = None  # None until the selector has parsed successfully.


@dataclass
class _PrintData:
    kind: str
    start: Span
    dest: Slot | None
    groups: list[tuple[Format | str, ...]] = field(default_factory=list)
    current: list[Format | str] | None = None
    rows: int = 0
    simple: bool = True

    def consume(self, key: str, arg: str, symbols: Symbols, author: bool) -> Op | None:
        if key in ('DATA', 'DATAFORM') and self.rows < 65536:
            # DATA is STR_NULLABLE, never feed its percent signs to the form lexer.
            # Unlike raw PRINT, the host skips command whitespace for DATA rows.
            if not author:
                arg = arg.lstrip(' \t')
                if arg.startswith(('\u3000', ';!;', ';#;')):
                    raise Unsupported('print-data-body')
                if arg.startswith(';'):
                    arg = ''
            item = formatted(arg, symbols, dialogue=not author) if key == 'DATAFORM' else arg
            self.simple &= key == 'DATAFORM'
            if self.current is None:
                self.groups.append((item,))
            else:
                self.current.append(item)
            self.rows += 1
        elif key == 'DATALIST' and self.current is None and not arg.strip(' \t'):
            self.current = []
            self.simple = False
        elif key == 'ENDLIST' and self.current and not arg.strip(' \t'):
            self.groups.append(tuple(self.current))
            self.current = None
        elif key == 'ENDDATA' and self.groups and self.current is None and not arg.strip(' \t'):
            # The compact encoding has no default-color or wait flag.
            if self.simple and self.dest is None and self.kind in ('data-groups', 'data-groups-line'):
                kind = 'print-data-line' if self.kind == 'data-groups-line' else 'print-data'
                return Op(kind, tuple(group[0] for group in self.groups), self.start)
            return Op(self.kind, DataGroups(tuple(self.groups), self.dest), self.start)
        else:
            raise Invalid('print-data-body')
        return None


_CASE_TO = re.compile(r'(?<=[ \t])TO(?=[ \t])', re.I | re.ASCII)


def _case_range(item: str) -> tuple[str, str] | None:
    # arguments() already checked balance. Only a single outer TO separates bounds.
    if not _CASE_TO.search(item):
        return None
    split = None
    pos = depth = 0
    while pos < len(item):
        if item.startswith(('"', '@"', r'\@'), pos):
            pos = _quoted_end(item, pos)
            continue
        if item[pos] == '(':
            depth += 1
        elif item[pos] == ')':
            depth -= 1
        elif not depth and _CASE_TO.match(item, pos):
            if split is not None:
                raise Unsupported('case-value')
            split = pos
        pos += 1
    if split is not None:
        return item[:split].rstrip(' \t'), item[split + 2:].lstrip(' \t')
    return None


def _static_integer(token: str, symbols: Symbols) -> int | None:
    if (fixed := symbols.constant(token)) is not None:
        token = str(fixed)
    return int(token) if integer_literal(token) else None


def _bit_position(text: str, symbols: Symbols) -> int | Slot:
    # Keep the strict dialect decimal-only. Native slots stay live: SETBIT
    # reads each position after the preceding write, even for repeated slots.
    if NUMBER.fullmatch(text) and int(text) <= 63:
        return int(text)
    if symbols.native and symbols.headers_known:
        value = expression(text, symbols)
        if type(value) is int and 0 <= value <= 63:
            return value
        if isinstance(value, Slot) and stable_index(value):
            return value
    raise Unsupported('bit-position')


def _private_dimension(left: str, symbols: Symbols) -> re.Match[str] | None:
    dim = DECL.fullmatch(left)
    if dim or not symbols.native or not symbols.headers_known:
        return dim
    name, sep, extent = left.partition(',')
    if not sep:
        return None
    extent = extent.strip(' \t')
    if extent.startswith('(') and extent.endswith(')'):
        extent = extent[1:-1].strip(' \t')
    # A proven header constant with an optional literal offset. Never evaluate
    # an arbitrary expression or rewrite the declaration's source coordinates.
    match = re.fullmatch(r'([^\W\d]\w*)(?:[ \t]*\+[ \t]*(0|[1-9][0-9]{0,6}))?', extent)
    if not match or (base := symbols.constant(match[1])) is None:
        return None
    size = base + int(match[2] or 0)
    return DECL.fullmatch(f'{name},{size}') if 1 <= size <= 1_000_000 else None


def _case_bound(token: str, symbols: Symbols) -> Operand:
    if (fixed := _static_integer(token, symbols)) is not None:
        return fixed
    if not symbols.native:
        raise Unsupported('case-value')
    # Preserve runtime order. Do not turn a static reversed interval into two
    # unchecked expression nodes by adding parentheses or constant arithmetic.
    def constant_tree(value):
        if isinstance(value, Expr):
            return all(map(constant_tree, value.args))
        return isinstance(value, (int, Literal))

    value = expression(token, symbols)
    # A literal offset plus a resolved constant has no live reads. Emit a
    # number so the existing interval checks still see both static bounds.
    if (isinstance(value, Expr) and value.op == '+' and len(value.args) == 2
            and all(type(n) is int for n in value.args)):
        total = sum(value.args)
        if -(2**63) < total < 2**63:
            return total
    if constant_tree(value):
        raise Unsupported('case-value')
    return value


def _case_arithmetic(value: Operand) -> bool:
    # An integer result alone is insufficient: comparisons, calls and draws
    # must not sneak into an IS bound, including through a computed subscript.
    if isinstance(value, Slot):
        return not is_text(value) and all(isinstance(i, (int, str)) or
                                          isinstance(i, Index) and _case_arithmetic(i.value) for i in value.indices)
    if isinstance(value, Expr):
        return value.op in ('+', '-', '*', '/', '%') and all(map(_case_arithmetic, value.args))
    return type(value) is int


def _case_comparison(item: str, symbols: Symbols, *, author: bool) -> Expr | None:
    # Normal CASE matches the selector against a live 0/1 result. Never parse
    # IS or TO as an operand, or resolve a symbolic subscript as a fixed axis.
    if (not symbols.headers_known or symbols.macro_names is None
            or not re.fullmatch(r'[\w:() \t!<>=&|]+', item) or re.search(r':(?![0-9]+\b)|\w[ \t]*\(', item)
            or any(w.upper() in ('IS', 'TO', 'RAND') or w.upper() in symbols.macro_names
                   for w in re.findall(r'\w+', item))):
        return None
    try:
        value = expression(item, symbols, author_condition=author)
    except (Invalid, Unsupported):
        return None
    pending = [value]
    while pending:
        node = pending.pop()
        if type(node) is not Expr or len(node.args) != 2:
            return None
        if node.op in ('&&', '||'):
            pending.extend(node.args)
            continue
        if node.op not in ('==', '!=', '<', '>', '<=', '>=') or not any(type(v) is Slot for v in node.args):
            return None
        for cell in node.args:
            if type(cell) is int and cell >= 0:
                continue
            if (type(cell) is not Slot or is_text(cell) or not 1 <= len(cell.indices) <= 2
                    or any(type(i) is not int or not 0 <= i <= 2147483647 for i in cell.indices)
                    or symbols.private.get(cell.bank.upper(), 0) is None
                    or cell.bank.upper() in symbols.macro_names
                    or cell.bank not in symbols.shared and cell.bank.upper() in symbols.reserved):
                return None
    return value


def case_values(arg: str, text: bool | None, symbols: Symbols, *, author: bool = False) -> tuple[CaseValue, ...]:
    values: list[CaseValue] = []
    # ReduceCaseExpressions stops at EOL after consuming the last separator.
    if symbols.native:
        arg = arg.removesuffix(',')
    for item in arguments(',' + arg):
        if text:
            # Exact equality only. Ordered string comparison depends on SCExpression.
            if not QUOTED.fullmatch(item):
                raise Unsupported('case-value')
            values.append(Literal(item[1:-1]))
            continue
        if bounds := _case_range(item):
            low, high = bounds
            values.append(Inclusive(_case_bound(low, symbols), _case_bound(high, symbols)))
            continue
        # Test the complete item before the shared-cell shortcut consumes its prefix.
        if text is False and symbols.native and any(c in item for c in '<>='):
            if comparison := _case_comparison(item, symbols, author=author):
                values.append(comparison)
                continue
        # A shared cell is read when this arm is tested, regardless of persistence.
        if symbols.native and symbols.headers_known and (decl := symbols.shared.get(item.partition(':')[0])):
            if decl.kind != 'int' or decl.chara or decl.second is not None:
                raise Unsupported('case-value')
            cell = slot(item, symbols)
            if len(cell.indices) != 1 or type(cell.indices[0]) is not int:
                raise Unsupported('case-value')
            values.append(cell)
            continue
        if symbols.native and re.match(r'[^\W\d]\w*[ \t]*\(', item):
            term = expression(item, symbols)
            if type(term) is Method:
                # ERB admits only empty calls. Drafts spell out the linked defaults,
                # including unary minus; never accept live arguments or holes here.
                if term.args and (not author or not all(
                        isinstance(a, (int, Literal)) or (isinstance(a, Expr) and a.op == '-'
                        and len(a.args) == 1 and type(a.args[0]) is int) for a in term.args)):
                    raise Unsupported('case-value')
            elif not isinstance(term, GetNum):
                raise Unsupported('case-value')
            values.append(term)
            continue
        match = re.fullmatch(r'IS[ \t]*(==|!=|<=|>=|<|>)[ \t]*(.+)', item)
        bound = _static_integer(match[2] if match else item, symbols)
        if bound is None:
            if not match or not symbols.native:
                raise Unsupported('case-value')
            bound = expression(match[2], symbols)
            if not _case_arithmetic(bound):
                raise Unsupported('case-value')
        values.append(CaseTest(match[1], bound) if match else bound)
    return tuple(values)


def call_value(item: str, symbols: Symbols) -> Operand:
    # A single literal fragment in a quoted format is already a string value.
    if item.startswith('@"') and QUOTED.fullmatch(item[1:]):
        body = item[2:-1]
        if not any(ch in body for ch in '%{}'):
            formatted(body, symbols)  # Reuse the triple-symbol policy; QUOTED already excludes escapes.
            return Literal(body)
    return expression(item, symbols, actual=True)


def _source_arguments(tail: str) -> tuple[str, ...]:
    # ff3ce7e ReduceArguments consumes a separator before testing EOL or ')'.
    # Drop exactly the boundary, never real omissions: 7,, still has two slots.
    items = arguments(tail, holes=True, allow_trailing=True)
    return items[:-1] if items and not items[-1] else items


def _source_call_integer(item: str) -> int | None:
    # A whole ReadInt64 token only. Decimal leading zero is not octal.
    if re.fullmatch(r'0[0-9]{1,18}', item):
        return int(item, 10)
    if re.fullmatch(r'0(?:[xX][0-9a-fA-F]+|[bB][01]+)', item):
        return int(item, 0)
    return None


def _decimal_guard(text: str, symbols: Symbols) -> str:
    # ReadInt64 parses digits as decimal even with leading zeros. Restrict
    # normalization to a complete equality, never another operand or a key.
    match = re.fullmatch(r'([A-Z][A-Z0-9_]*)[ \t]*:[ \t]*([0-9]+)[ \t]*==[ \t]*([0-9]+)', text)
    if not match or not symbols.headers_known or symbols.macro_names is None:
        return text
    bank, axis, value = match.groups()
    if (bank not in ARRAYS or bank in symbols.reserved or bank in symbols.private
            or bank in symbols.shared or bank in symbols.macro_names or bank in symbols.constant_keys
            or bank.casefold() in symbols.methods):
        return text
    # Leave magnitude, array bounds and the live read to the ordinary parser.
    return f"{bank}:{axis.lstrip('0') or '0'} == {value.lstrip('0') or '0'}"


def _direct_call_value(item: str, symbols: Symbols) -> Operand:
    # ff3ce7e ReadInt64 uses Convert.ToInt64 for radix literals. High-bit
    # patterns become negative there, not a positive decimal draft operand.
    if (value := _source_call_integer(item)) is not None:
        if value >= 2**64:
            raise Invalid('integer')
        if value >= 2**63:
            raise Unsupported('integer')
        return value
    return call_value(item, symbols)


def _padded_assignment(text: str, symbols: Symbols) -> Format:
    # Keep the quoted form and the suffix separate. A literal suffix (including
    # repetition) is one string-valued fragment, not another pass through FORM.
    stop = _quoted_end(text, 0)
    head = formatted(text[2:stop - 1], symbols)
    tail = text[stop:].lstrip(' \t')
    if (not isinstance(head, Format) or len(head.fragments) > 16 or not tail.startswith('+')
            or not any(isinstance(v, (PaddedInteger, PaddedText)) for v in head.fragments)):
        raise Unsupported('string-form')
    suffix = expression(tail[1:], symbols, actual=True)
    match suffix:
        case Literal():
            pass
        case Expr('+', (Literal(), Expr('*', (Literal(), int(count))))) if 0 <= count < 10000:
            pass
        case _:
            raise Unsupported('string-form')
    return Format((*head.fragments, suffix))


def _print_values(arg: str, symbols: Symbols) -> tuple[Operand, ...]:
    # AnalyzePrintV: an apostrophe starts a string ending at the next unescaped
    # comma or EOL. In particular, semicolons and trailing spaces are data.
    values: list[Operand] = []
    pos = 0
    boundary = True
    while pos < len(arg):
        if arg[pos] in ' \t\u3000':
            pos += 1
            continue
        if arg[pos] == ';':
            # Only between operands. Apostrophe strings retain semicolons.
            if boundary and arg.startswith(';!;', pos):
                pos += 3
                continue
            if arg.startswith((';#;', ';!;'), pos):
                raise Unsupported('conditional-comment')
            break
        if len(values) >= 256:
            raise Invalid('arity')
        start = pos
        if arg[pos] == "'":
            pos += 1
            while pos < len(arg) and arg[pos] != ',':
                pos += 2 if arg[pos] == '\\' else 1
            if pos > len(arg):
                raise Invalid('trailing-escape')
            # Supply the missing closing delimiter only for ReadString decoding.
            values.append(Literal(_unquote(arg[start:pos] + "'")))
        else:
            depth = 0
            while pos < len(arg):
                if arg.startswith(('"', '@"', r'\@'), pos):
                    pos = _quoted_end(arg, pos)
                    continue
                ch = arg[pos]
                if ch == ';' or (not depth and ch == ','):
                    break
                if ch == '(':
                    depth += 1
                elif ch == ')':
                    depth -= 1
                    if depth < 0:
                        raise Invalid('parentheses')
                pos += 1
            if depth or pos == start:
                raise Invalid('argument-boundary')
            values.append(call_value(arg[start:pos].rstrip(' \t\u3000'), symbols))
        # ReduceArguments consumes one final separator, never an interior hole.
        boundary = pos < len(arg) and arg[pos] == ','
        if boundary:
            pos += 1
    if not values:
        raise Invalid('arity')
    return tuple(values)


def _form_parts(arg: str, symbols: Symbols) -> tuple[Format, str]:
    # Only an unquoted delimiter outside an interpolation begins the arguments.
    pos = 0
    while pos < len(arg) and arg[pos] not in '(,':
        ch = arg[pos]
        if ch in '%{':
            pos = interpolation_end(arg, pos) + 1
        elif ch.isalnum() or ch == '_' or ch in ' \t':
            pos += 1
        else:
            raise Unsupported('method-form')
    form = formatted(arg[:pos].rstrip(' \t'), symbols)
    if not dynamic_name(form):
        raise Unsupported('method-form')
    return form, arg[pos:]


def _form_method(arg: str, symbols: Symbols) -> FormMethod:
    form, tail = _form_parts(arg, symbols)
    args = tuple(call_value(item, symbols) for item in arguments(tail))
    if len(args) > 256:
        raise Invalid('arity')
    return FormMethod(form, args)


def counted(key: str, arg: str, symbols: Symbols) -> Counted:
    if key == 'REPEAT':
        count = expression(arg, symbols)
        # Keep a direct local cell live until REPEAT has reset COUNT:0.
        if type(count) is Slot and symbols.native and symbols.headers_known:
            if (not re.fullmatch(r'(?:ARG|LOCAL)[ \t]*:[ \t]*[0-9]+', arg)
                    or count.bank not in ('ARG', 'LOCAL') or len(count.indices) != 1 or type(count.indices[0]) is not int
                    or any(name in symbols.reserved or name in symbols.private or name in symbols.shared
                           or name in symbols.macros or name in symbols.constants for name in (count.bank, 'COUNT'))):
                raise Unsupported('repeat-bound')
        elif not isinstance(count, int) or count <= 0:
            raise Unsupported('repeat-bound')
        return Counted(Slot('COUNT', (0,)), 0, count, 1)
    # A single trailing separator terminates the list; internal holes and
    # repeated trailing commas still fail the regular argument parser.
    if symbols.native:
        arg = arg.rstrip(' \t').removesuffix(',')
    fields = arguments(',' + arg)
    if len(fields) not in (3, 4):
        raise Invalid('for-arity')
    dest = slot(fields[0], symbols)
    if (len(dest.indices) != 1 or symbols.readonly_integer(dest.bank)
            or (dest.bank not in ARRAYS and symbols.private.get(dest.bank.upper()) is None)
            or not isinstance(dest.indices[0], int)):
        raise Unsupported('for-counter')
    raw = fields[3] if len(fields) == 4 else '1'
    if INTEGER.fullmatch(raw):
        step = int(raw)
    elif symbols.native:
        # Preserve a slot read until FOR entry, after the counter and limit.
        # Only a sign applied to an already proved integer can be folded.
        step = expression(raw, symbols)
        if (isinstance(step, Expr) and step.op in ('+', '-') and len(step.args) == 1
                and type(step.args[0]) is int):
            step = -step.args[0] if step.op == '-' else step.args[0]
    else:
        raise Unsupported('for-step')
    if isinstance(step, Slot):
        if (is_text(step) or step.bank in CHAR_ARRAYS or step.bank == 'NO'
                or (step.bank in symbols.shared and symbols.shared[step.bank].chara)
                or any(type(i) is not int or not 0 <= i <= 2147483647 for i in step.indices)):
            raise Unsupported('for-step')
    elif type(step) is not int or not 0 < abs(step) < 2**63:
        raise Unsupported('for-step')
    return Counted(dest, expression(fields[1], symbols), expression(fields[2], symbols), step)


def _foreground_choice(value: Choice, symbols: Symbols) -> bool:
    # One packed operand, not a component list. Leave both arms lazy.
    test = value.test
    return (symbols.headers_known and type(test) is Expr and test.op == '==' and len(test.args) == 2
            and direct_int_cell(test.args[0], symbols)
            and (type(test.args[1]) is int and test.args[1] >= 0 or direct_int_cell(test.args[1], symbols))
            and all(type(arm) is int and 0 <= arm <= 0xffffff or direct_int_cell(arm, symbols)
                    for arm in (value.yes, value.no)))


def color(arg: str, *, native: bool = False, background: bool = False) -> int:
    parts = arguments(',' + arg)
    if len(parts) not in (1, 3):
        raise Invalid('color-arity')
    if native and len(parts) == 1:
        # SP_COLOR passes the whole Int64. Process.ScriptProc extracts RGB;
        # neither a negative decimal nor high bits are component errors.
        token = parts[0]
        if integer_literal(token):
            return int(token)
        if (packed := _source_call_integer(token)) is not None:
            if packed >= 2**63:  # no unsigned-to-signed reinterpretation in the draft
                raise Unsupported('color-range')
            return packed
    if len(parts) == 1 and re.fullmatch(r'0[xX][0-9a-fA-F]{1,6}', parts[0]):
        return int(parts[0], 16)
    if not all(INTEGER.fullmatch(v) for v in parts):
        raise Unsupported('color-value')
    values = tuple(map(int, parts))
    if native and background and len(values) == 3:
        # Only SETBGCOLOR consumes SP_COLOR's IsConst fast path. All three
        # decimal literals restructure to SingleTerm. Addition carries across
        # bytes; refuse any overflow instead of wrapping, masking or clamping.
        r, g, b = values
        red, green = r << 16, g << 8
        total = red + green + b
        if any(abs(n) >= 2**63 for n in (red, green, b, red + green, total)):
            raise Unsupported('color-range')
        return total
    limit = 0xffffff if len(values) == 1 else 255
    if any(not 0 <= n <= limit for n in values):
        raise Unsupported('color-range')
    return values[0] if len(values) == 1 else (values[0] << 16) | (values[1] << 8) | values[2]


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


def _structure_retries(ops: list[Op], *, native: bool = False) -> list[Op] | None:
    """Turn local, backwards-only GOTOs into counter-free retry loops.

    ErbLoader registers $ labels per function. CONTINUE to DO evaluates LOOP's
    constant 1; normal fallthrough exits by BREAK without touching COUNT.
    Reject any edge that would enter a branch or bypass a nearer loop.
    """
    # A distinct arm identity (not just nesting depth) for every IF/CASE branch.
    openings: list[int] = []
    arms: list[int] = []
    ends: dict[int, int] = {}
    labels: dict[str, tuple[int, int]] = {}
    folded = set()
    jumps: dict[int, int] = {}
    loops = []
    for i, op in enumerate(ops):
        kind = op.kind
        if kind in CATCH_OPS:
            return None
        if native and kind in LOOPS:
            loops.append(kind)
            continue
        if loops:
            # No endpoint can split an original loop; BREAK/CONTINUE bind
            # to that loop, never the synthetic DO surrounding it.
            if kind in ('local-label', 'local-goto'):
                return None
            if kind in ('break', 'continue') and op.value != loops[-1]:
                return None
            if kind.upper() in LOOP_END and loops.pop() != LOOP_END[kind.upper()]:
                return None
            continue
        if kind in LOOPS or kind in ('break', 'continue'):
            return None
        if kind in ('if', 'if-flag', 'select'):
            openings.append(i)
            arms.append(i)
        elif kind in ('elseif', 'else', 'case', 'default'):
            arms[-1] = i
        elif kind in ('end', 'end-select'):
            arms.pop()
            ends[openings.pop()] = i
        elif kind == 'local-label':
            if op.value.upper() in folded:
                return None
            folded.add(op.value.upper())
            labels[op.value] = (i, arms[-1] if arms else -1)
        elif kind == 'local-goto':
            target = labels.get(op.value)
            if target is None:
                return None
            start, arm = target
            if arm != -1 and arm not in arms:
                return None
            # Close after the outermost conditional enclosing this jump but
            # not its destination, so both normal and retry paths stay nested.
            depth = 0 if arm == -1 else arms.index(arm) + 1
            jumps[start] = openings[depth] if depth < len(arms) else i
    if loops or len(jumps) != len(labels):
        return None
    result = []
    active = []
    for i, op in enumerate(ops):
        if op.kind == 'local-label':
            end = ends.get(jumps[i], jumps[i])
            if active and end > active[-1][1]:
                return None
            active.append((op.value, end))
            result.append(Op('do', None, op.at))
        elif op.kind == 'local-goto':
            if not active or active[-1][0] != op.value:
                return None
            result.append(Op('continue', 'do', op.at))
        else:
            result.append(op)
        while active and active[-1][1] == i:
            active.pop()
            result.extend((Op('break', 'do', op.at), Op('loop', 1, op.at)))
    if active:
        return None
    return _bounded_structure(result) if native else result


def _ancestor_retry(ops: list[Op]) -> list[Op] | None:
    """Two backward targets in an IF tree, with a terminal inner arm tail."""
    labels = [i for i, op in enumerate(ops) if op.kind == 'local-label']
    if len(labels) != 2 or any(op.kind in LOOPS or op.kind in ('select', 'forward', 'break', 'continue')
                               or op.kind.startswith(('try', 'debug-', 'restart-')) for op in ops):
        return None
    outer, inner = (ops[i] for i in labels)
    if outer.value.upper() == inner.value.upper() or outer.value.casefold() == inner.value.casefold():
        return None

    # End before the next arm/close of the IF containing the inner label.
    # Keep every condition, including ELSEIF, in place. Only a nested IF
    # can supply either edge, never a sibling branch or an external entry.
    start = labels[1]
    stop = len(ops)
    depth = 0
    used = set()
    body = []
    for i in range(start + 1, len(ops)):
        op = ops[i]
        if op.kind in ('if', 'if-flag'):
            depth += 1
        elif op.kind in ('elseif', 'else', 'end'):
            if not depth:
                stop = i
                break
            if op.kind == 'end':
                depth -= 1
        elif op.kind == 'local-goto':
            if not depth or op.value not in (inner.value, outer.value):
                return None
            used.add(op.value)
            op = Op('continue' if op.value == inner.value else 'break', 'do', op.at)
        body.append(op)
    # Only an outer retry may reach the instruction after LOOP. In particular
    # a SIF without a terminal suffix is not proof of an exhaustive choice.
    if depth or len(used) != 2 or not _returns_on_all_branches(
            body, terminals=('return', 'return-values', 'break', 'continue')):
        return None
    # The ordinary retry proof checks that the outer label belongs to this
    # exact arm or an ancestor, and rejects any other reference to the now
    # private inner entry. Each original GOTO keeps its own source span.
    at = body[-1].at
    region = [Op('do', None, inner.at), *body, Op('loop', 1, at), Op('local-goto', outer.value, at)]
    return _structure_retries(ops[:start] + region + ops[stop:], native=True)


def _retry_with_exit(ops: list[Op]) -> list[Op] | None:
    """Only two root labels, with every edge between them."""
    labels = [i for i, op in enumerate(ops) if op.kind == 'local-label']
    if len(labels) != 2:
        return None
    start, end = labels
    retry, done = ops[start].value, ops[end].value
    if retry.upper() == done.upper() or retry.casefold() == done.casefold():
        return None
    depth = 0
    loops = []
    used = set()
    result = []
    for i, op in enumerate(ops):
        kind = op.kind
        if kind in CATCH_OPS:
            return None
        # Original loops are opaque: neither endpoint may split one, and even
        # a counted BREAK must still advance its original counter, not our DO.
        if kind in LOOPS:
            loops.append(kind)
        elif kind.upper() in LOOP_END:
            if not loops or loops.pop() != LOOP_END[kind.upper()]:
                return None
        elif loops and kind in ('local-label', 'local-goto'):
            return None
        elif kind in ('break', 'continue') and (not loops or op.value != loops[-1]):
            return None
        if kind in ('if', 'if-flag', 'select'):
            depth += 1
        elif kind in ('end', 'end-select'):
            depth -= 1
        if kind == 'local-label':
            if depth:
                return None
            # CONTINUE on DO tests LOOP 1; normal fallthrough must BREAK first.
            if i == start:
                result.append(Op('do', None, op.at))
            else:
                result.extend((Op('break', 'do', op.at), Op('loop', 1, op.at)))
        elif kind == 'local-goto':
            if not start < i < end or op.value not in (retry, done):
                return None
            used.add(op.value)
            result.append(Op('continue' if op.value == retry else 'break', 'do', op.at))
        else:
            result.append(op)
    return _bounded_structure(result) if not loops and used == {retry, done} else None


def _guarded_skip(ops: list[Op]) -> list[Op] | None:
    """Structure noncrossing, same-arm IF x; GOTO L; ENDIF regions.

    Forward guards skip via ELSE; backward guards retry via counter-free DO.
    The original IF (including any effects) always runs at the original site.
    """
    labels: dict[str, int] = {}
    last: dict[str, int] = {}
    folded = set()
    upper = set()
    for i, op in enumerate(ops):
        if op.kind in CATCH_OPS or op.kind == 'forward':
            return None
        if op.kind == 'local-label':
            if op.value.casefold() in folded or op.value.upper() in upper:
                return None
            folded.add(op.value.casefold())
            upper.add(op.value.upper())
            labels[op.value] = i
        elif op.kind == 'local-goto':
            last[op.value] = i
    if not labels or labels.keys() != last.keys():
        return None

    # Each open region records its unique label PC and original branch depth.
    # No arm separator or loop boundary at that depth may be crossed, even
    # when a different arm/loop would later restore the same numeric depth.
    active: list[tuple[int, int]] = []
    result = []
    depth = retries = i = 0
    while i < len(ops):
        op = ops[i]
        kind = op.kind
        if (kind in ('if', 'if-flag') and i + 2 < len(ops)
                and ops[i + 1].kind == 'local-goto' and ops[i + 2].kind == 'end'):
            jump = ops[i + 1]
            label = labels[jump.value]
            result.append(op)
            if label > i:
                # A label cannot serve as both a forward join and a retry.
                if label <= i + 3 or last[jump.value] > label:
                    return None
                active.append((label, depth))
                result.append(Op('else', None, jump.at))
            else:
                if not active or active[-1] != (label, depth):
                    return None
                result.extend((Op('continue', 'do', jump.at), ops[i + 2]))
                if i + 1 == last[jump.value]:
                    active.pop()
                    retries -= 1
                    # False at the last guard falls through. CONTINUE tests
                    # LOOP 1; neither path changes an enclosing counter.
                    result.extend((Op('break', 'do', jump.at), Op('loop', 1, jump.at)))
            i += 3
            continue
        if kind == 'local-goto':
            return None  # not a whole guard
        if kind == 'local-label':
            if last[op.value] > i:
                active.append((i, depth))
                retries += 1
                result.append(Op('do', None, op.at))
            else:
                if not active or active[-1] != (i, depth):
                    return None
                # Several guards can share this join. Close only the suffix
                # of the stack; a crossing edge leaves an unclosed region.
                while active and active[-1] == (i, depth):
                    active.pop()
                    result.append(Op('end', None, op.at))
        else:
            if active and (kind in LOOPS or kind.upper() in LOOP_END):
                return None
            if retries and kind in ('break', 'continue'):
                return None  # never capture an original loop transfer
            if kind in ('if', 'if-flag', 'select'):
                depth += 1
            elif kind in ('elseif', 'else', 'case', 'default', 'end', 'end-select'):
                if not depth or active and active[-1][1] >= depth:
                    return None
                if kind in ('end', 'end-select'):
                    depth -= 1
            result.append(op)
        i += 1
    return None if active or depth or retries else _bounded_structure(result)


def _method_guarded_skip(ops: list[Op], return_kind: str) -> list[Op] | None:
    # statement() admits one root SIF/GOTO and only subsequent root labels.
    # Require a typed RETURNF in the skipped region and in the continuation,
    # not necessarily adjacent to the join or exhaustive on either path.
    region = 0
    returned = set()
    loops = []
    for op in ops:
        if op.kind in RESTART_WORDS or op.kind.startswith(('try', 'debug-')):
            return None
        if op.kind == 'local-goto':
            if region != 0:
                return None
            region = 1
        elif op.kind == 'local-label':
            if region != 1:
                return None
            region = 2
        elif op.kind in LOOPS:
            # Only the untouched text continuation may own original loops.
            # The generated END at the join precedes every loop and its exits.
            if region != 2 or return_kind != 'return-text-method':
                return None
            loops.append(op.kind)
        elif op.kind.upper() in LOOP_END:
            if not loops or loops.pop() != LOOP_END[op.kind.upper()]:
                return None
        elif op.kind in ('break', 'continue'):
            if not loops or loops[-1] != op.value:
                return None
        elif op.kind == return_kind:
            returned.add(region)
    if loops or not {1, 2} <= returned:
        return None
    # Exact, unique join; IF keeps the one evaluation, ELSE the GOTO span,
    # END the label span. No method forward opcode or synthetic loop.
    return _guarded_skip(ops)


def _forward_ops(ops: list[Op]) -> list[Op] | None:
    """Resolve exact, local forward labels after SIF and output expansion."""
    result = []
    labels = {}
    folded = set()
    used = set()
    roots = set()
    depth = 0
    has_for = False
    for op in ops:
        kind = op.kind
        if kind in ('repeat', 'while', 'do', 'debug-if') or kind in CATCH_OPS:
            return None
        if kind == 'local-label':
            if op.value.casefold() in folded:
                return None
            labels[op.value] = len(result)
            if not depth:
                roots.add(len(result))
            folded.add(op.value.casefold())
            continue
        if kind == 'for':
            has_for = True
        elif kind in ('if', 'if-flag', 'select'):
            depth += 1
        elif kind in ('end', 'end-select'):
            depth -= 1
        result.append(op)
    # IF a: GOTO L; ELSEIF b: GOTO M; ENDIF; RETURN; $L; IF ...
    # The first jump would land on a block opener. Move the terminal RETURN
    # into ELSE instead: identical short-circuit order and no new jump target.
    for i, op in enumerate(result):
        if (has_for or op.kind != 'local-goto' or not i or i + 5 not in roots or i + 5 >= len(result)
                or labels.get(op.value) != i + 5 or result[i + 5].kind not in ('if', 'if-flag')
                or result[i - 1].kind not in ('if', 'if-flag')
                or [v.kind for v in result[i + 1:i + 5]] != ['elseif', 'local-goto', 'end', 'return']):
            continue
        branch, jump, end, ret = result[i + 1:i + 5]
        result[i:i + 5] = [branch, jump, Op('else', None, op.at), ret, end]
        used.add(op.value)

    # Each arm's opening PC uniquely identifies its entire ancestry. A FOR
    # boundary is a barrier even if a jump would skip the whole balanced loop.
    # Validate the final stream, including numeric destinations from drafts.
    arms = [-1]
    pending: dict[int, int | None] = {}
    for i, op in enumerate(result):
        kind = op.kind
        if kind in ('for', 'next') and pending:
            return None
        if i in pending:
            source = pending.pop(i)
            # Keep IR24's loop-free exits to root. All new edges require the
            # exact same arm, not just the same depth or the same opener.
            if (has_for or arms[-1] != -1) and source != arms[-1]:
                return None
            if kind in ('if', 'if-flag', 'select', 'elseif', 'else', 'case', 'default', 'end', 'end-select',
                        'break', 'continue', 'forward', 'local-goto', 'newline', 'fallthrough', 'placeholder'):
                return None
        if kind in ('if', 'if-flag', 'select', 'for'):
            arms.append(i)
        elif kind in ('elseif', 'else', 'case', 'default'):
            arms[-1] = i
        elif kind in ('end', 'end-select', 'next'):
            arms.pop()
        elif kind in ('local-goto', 'forward'):
            if kind == 'local-goto':
                used.add(op.value)
                dest = labels.get(op.value)
            else:
                dest = op.value
            if dest is None or not i < dest < len(result):
                return None
            if pending.setdefault(dest, arms[-1]) != arms[-1]:
                pending[dest] = None  # mixed origins are legal only at a legacy root exit
            result[i] = Op('forward', dest, op.at)
    return result if used == labels.keys() else None


def _structure_exit(ops: list[Op]) -> list[Op] | None:
    """Lower a single forward join to a one-pass DO, never a branch entry.

    All sources must already be in the destination arm, or in earlier arms
    of the *same* IF/SELECT with a final ELSE/CASEELSE destination. In the
    latter case execute only the balanced suffix following the label, then
    exit the common block. The ordinary fallback still runs its own prefix.
    """
    stack = []  # (opening index, current arm index)
    label = stop = None
    jumps = []
    has_for = False
    for_depth = 0
    for i, op in enumerate(ops):
        kind = op.kind
        if kind == 'for':
            has_for = True
            for_depth += 1
        elif kind == 'next':
            if not for_depth:
                return None
            for_depth -= 1
        elif for_depth and kind in ('local-goto', 'local-label'):
            return None  # BREAK must always reach the synthetic DO, never a FOR.
        elif kind == 'continue':
            # Neither endpoint can split this FOR. Its original NEXT remains
            # the nearest loop target, even when the DO wraps the whole FOR.
            if not for_depth or op.value != 'for':
                return None
        elif kind in LOOPS or kind in ('break', 'forward') or kind in CATCH_OPS:
            return None  # never capture another transfer
        if kind in ('if', 'if-flag', 'select'):
            stack.append((i, i))
        elif kind in ('else', 'elseif', 'case', 'default'):
            stack[-1] = (stack[-1][0], i)
        elif kind in ('end', 'end-select'):
            if label is not None and stack[-1][0] == opening:
                stop = i
            stack.pop()
        elif kind == 'local-goto':
            if label is not None:
                return None
            jumps.append(i)
        elif kind == 'local-label':
            if label is not None or not jumps or any(ops[j].value != op.value for j in jumps):
                return None
            label = i
            opening, arm = stack[-1] if stack else (-1, -1)
    if label is None or for_depth:
        return None
    if has_for and (arm < 0 or ops[arm].kind not in ('case', 'default') or jumps[0] <= arm):
        return None  # Only wrap a single CASE arm, without duplicating any loop.

    if jumps[0] > arm:
        # Every source is within this arm (possibly nested). Fallthrough
        # evaluates LOOP 0; BREAK on a DO never increments COUNT.
        start, stop = arm + 1, label + 1
        suffix = []
    else:
        if (jumps[0] <= opening or jumps[-1] >= arm or stop is None
                or ops[arm].kind not in ('else', 'default')):
            return None
        start = opening
        suffix = ops[label + 1:stop]
        stop += 1
    # Limit amplification as well as the host's per-unit instruction count.
    if len(suffix) * len(jumps) > 65536 or len(ops) + 1 + len(suffix) * len(jumps) > 1_000_000:
        return None
    result = ops[:start] + [Op('do', None, ops[start].at)]
    for op in ops[start:stop]:
        if op.kind == 'local-goto':
            result.extend(suffix)  # retain original spans and binding constraints
            result.append(Op('break', 'do', op.at))
        elif op.kind != 'local-label':
            result.append(op)
    result.append(Op('loop', 0, ops[label].at))
    result.extend(ops[stop:])
    return _bounded_structure(result)


def _ancestor_exit(ops: list[Op]) -> list[Op] | None:
    """One forward join out of IF arms; isolate it from unrelated loops."""
    first = label = None
    for i, op in enumerate(ops):
        if op.kind == 'forward' or op.kind.startswith(('try', 'debug-', 'restart-')):
            return None
        if op.kind == 'local-goto':
            if label is not None:
                return None
            if first is None:
                first = i
        elif op.kind == 'local-label':
            if first is None or label is not None:
                return None
            label = i
    if label is None:
        return None

    # Walk back to the opening IF enclosing the first source at the join's
    # depth. A separator without its END would enter a sibling arm. Neither
    # split a loop nor capture any existing BREAK/CONTINUE in the new DO.
    depth = 0
    for start in range(label - 1, -1, -1):
        kind = ops[start].kind
        if (kind in LOOPS or kind.upper() in LOOP_END
                or kind in ('select', 'end-select', 'case', 'default', 'break', 'continue')):
            return None
        if kind == 'end':
            depth += 1
        elif kind in ('if', 'if-flag', 'else', 'elseif', 'local-goto'):
            if not depth:
                return None
            if kind in ('if', 'if-flag'):
                depth -= 1
                if start < first and not depth:
                    # The slice has only one root label. _structure_exit checks
                    # exact spelling and emits DO / BREAK per edge / LOOP 0.
                    region = _structure_exit(ops[start:label + 1])
                    if region is None:
                        return None
                    return _bounded_structure(ops[:start] + region + ops[label + 1:])
    return None


def _paired_if_guards(ops: list[Op]) -> list[Op] | None:
    """One exit and one retry, each leaving exactly one IF for its parent arm."""
    # The enclosing arm's own PC proves its whole ancestry. Keep the IF
    # opener separately: an ELSE/ELSEIF source still needs the entire IF.
    stack = []
    labels = {}
    jumps = {}
    ends = {}
    for i, op in enumerate(ops):
        kind = op.kind
        if (kind in LOOPS or kind in ('select', 'break', 'continue', 'forward')
                or kind.startswith(('try', 'debug-', 'restart-'))):
            return None
        if kind in ('if', 'if-flag'):
            stack.append((i, i))
        elif kind in ('else', 'elseif'):
            stack[-1] = (stack[-1][0], i)
        elif kind == 'end':
            ends[stack.pop()[0]] = i
        elif kind == 'local-label':
            if not stack or op.value in labels or len(labels) == 2:
                return None
            labels[op.value] = i, stack[-1][1]
        elif kind == 'local-goto':
            if len(stack) < 2 or op.value in jumps or len(jumps) == 2:
                return None
            jumps[op.value] = i, stack[-1][0], stack[-2][1]
    if len(labels) != 2 or labels.keys() != jumps.keys():
        return None
    a, b = labels
    if a.upper() == b.upper() or a.casefold() == b.casefold():
        return None
    exit_edge = retry_edge = None
    for name, (jump, opening, parent) in jumps.items():
        label, arm = labels[name]
        if parent != arm:
            return None
        if label > jump:
            exit_edge = opening, jump, label
        else:
            retry_edge = label, jump, ends[opening]
    if exit_edge is None or retry_edge is None:
        return None
    start, leave, done = exit_edge
    again, retry, stop = retry_edge
    # Check expanded intervals, not just the two GOTO edges. Even properly
    # nested intervals are unsafe if the inner DO captures the outer jump.
    if not (done < again or stop < start
            or start < again < stop < done and not again < leave < stop
            or again < start < done < stop and not start < retry < done):
        return None
    result = []
    for i, op in enumerate(ops):
        if i == start:
            result.append(Op('do', None, op.at))
        if i == again:
            result.append(Op('do', None, op.at))
        elif i == leave:
            result.append(Op('break', 'do', op.at))
        elif i == done:
            result.append(Op('loop', 0, op.at))
        elif i == retry:
            result.append(Op('continue', 'do', op.at))
        else:
            result.append(op)
        if i == stop:
            result.extend((Op('break', 'do', op.at), Op('loop', 1, op.at)))
    return _bounded_structure(result)


def _local_regions(ops: list[Op], symbols: Symbols) -> list[Op] | None:
    """Last resort for fully parsed procedures: one balanced DO per join or retry."""
    if not symbols.headers_known or symbols.macro_names is None:
        return None
    # Arm PCs are unique, including ELSEIF and each CASE. A separator keeps
    # the opener but gets a new identity; equal depth never proves ancestry.
    parents = {}  # arm -> (parent arm, opener)
    ends = {}
    labels = {}
    upper, folded = set(), set()
    jumps = []
    arm = -1
    for i, op in enumerate(ops):
        kind = op.kind
        if (kind in ('forward', 'catch', 'end-catch')
                or kind.startswith(('try', 'debug-', 'restart-'))):
            return None
        if kind in ('if', 'if-flag', 'select') or kind in LOOPS:
            parents[i] = arm, i
            arm = i
        elif kind in ('else', 'elseif', 'case', 'default'):
            parents[i] = parents[arm]
            arm = i
        elif kind in ('end', 'end-select') or kind.upper() in LOOP_END:
            arm, opening = parents[arm]
            ends[opening] = i
        elif kind == 'local-label':
            name = op.value
            if (name.upper() in upper or name.casefold() in folded or name.upper() in symbols.macro_names
                    or len(name) > 512 or any(ord(c) > 0xffff for c in name)):
                return None
            upper.add(name.upper())
            folded.add(name.casefold())
            labels[name] = i, arm
        elif kind == 'local-goto':
            jumps.append((i, arm))
    if arm != -1 or not jumps or labels.keys() != {ops[i].value for i, _ in jumps}:
        return None  # no missing, misspelled or unreferenced targets

    # Expand to the complete outermost child of the destination arm. This
    # leaves every predicate, selector and statement on its original path.
    exits, retries = {}, {}
    for i, source in jumps:
        label, dest = labels[ops[i].value]
        child = i
        while source != dest:
            if source == -1:
                return None  # sibling or branch entry
            source, child = parents[source]
            if ops[child].kind in LOOPS:
                return None
        if i < label:
            exits[label] = min(exits.get(label, label), child)
        else:
            retries[label] = max(retries.get(label, label), ends.get(child, i))

    # Half-open intervals: at a shared landing PC close the forward DO
    # before opening a retry DO. All incoming edges must hit their own
    # innermost region; even well-nested ranges can capture an outer jump.
    starts = {}
    for label, first in exits.items():
        starts.setdefault(first, []).append((label, label))
    for label, last in retries.items():
        starts.setdefault(label, []).append((last + 1, label))
    result = []
    active = []  # (exclusive stop, label PC)
    for i in range(len(ops) + 1):
        while active and active[-1][0] == i:
            stop, label = active.pop()
            if stop == label:
                result.append(Op('loop', 0, ops[label].at))
            else:
                at = ops[stop - 1].at
                result.extend((Op('break', 'do', at), Op('loop', 1, at)))
        if i == len(ops):
            break
        op = ops[i]
        if i in starts:
            for stop, label in sorted(starts[i], reverse=True):
                if active and stop > active[-1][0]:
                    return None
                active.append((stop, label))
                result.append(Op('do', None, op.at))
        # The original loop may surround a region, never intersect it.
        if active and (op.kind in LOOPS or op.kind.upper() in LOOP_END or op.kind in ('break', 'continue')):
            return None
        if op.kind == 'local-goto':
            label = labels[op.value][0]
            if not active or active[-1][1] != label:
                return None
            result.append(Op('break' if i < label else 'continue', 'do', op.at))
        elif op.kind != 'local-label':
            result.append(op)
    return None if active else _bounded_structure(result)


def _bounded_structure(result: list[Op]) -> list[Op] | None:
    if len(result) > 1_000_000:
        return None
    depth = 0
    for op in result:
        if op.kind in ('if', 'if-flag', 'select') or op.kind in LOOPS:
            depth += 1
            if depth > 256:
                return None
        elif op.kind in ('end', 'end-select') or op.kind.upper() in LOOP_END:
            depth -= 1
    return result


def _text_assignment(line: str, symbols: Symbols):
    match = TEXT_ASSIGN.fullmatch(line)
    if match:
        bank = match[1]
        if bank == 'MASTERNAME':
            # A character scalar, never a 1D text array. Classify before
            # stripping comments: ordinary string SET consumes the entire form.
            if (symbols.native and match[3] == '=' and match[2].startswith(':')
                    and NUMBER.fullmatch(match[2][1:]) and symbols.headers_known
                    and symbols.macro_names is not None and bank not in symbols.macro_names
                    and bank not in symbols.private and bank not in symbols.reserved
                    and bank not in symbols.constant_keys and bank.casefold() not in symbols.methods
                    and not any(n.casefold() == 'mastername' for n in symbols.shared)
                    and not any(n.casefold() == 'mastername' for n, *_ in symbols.alias_rows)):
                return match  # _text_target -> _write_slot checks the Int32 actor.
            return None
        decl = symbols.shared.get(bank)
        if bank.upper() in symbols.private_text or (bank.isascii() and bank.upper() in TEXT_BANKS) or (decl and decl.kind == 'str'):
            return match
    return None


def _exp_axis(value: Operand) -> bool:
    # Extend stable_index only for integer method calls. Preserve argument
    # order and omissions for binding, but do not admit draws alongside them.
    if type(value) is Method or isinstance(value, (Expr, Builtin)):
        return all(arg is None or _exp_axis(arg) for arg in value.args)
    # Nested slots still use VariableTerm's shared transporter; the outer
    # update's per-frame cell cannot protect those indices from re-entry.
    if isinstance(value, Choice):
        return all(map(_exp_axis, (value.test, value.yes, value.no)))
    return stable_index(value)


def _write_slot(text: str, symbols: Symbols, *, string: bool = False, update: str | None = None,
                tcvar_owners: set[str] | None = None) -> Slot:
    keyword = (tcvar_text_destination(text, symbols, tcvar_owners)
               if tcvar_owners is not None and symbols.native and update == '=' and text.startswith('TCVAR:') else None)
    if keyword is not None:
        target = keyword
    elif '(' in text:
        if not symbols.native or not re.fullmatch(r'\w+' + _SUBS, text):
            raise Unsupported('computed-target')
        target = expression(text, symbols, actual=True)
    else:
        target = slot(text, symbols, string=string)
    if not isinstance(target, Slot) or is_text(target) != string or target.bank in READONLY:
        raise Invalid('destination')
    if target.bank == 'EQUIPNAME' or target.bank in symbols.const_text or symbols.readonly_integer(target.bank):
        raise Invalid('const-write')
    if symbols.private.get(target.bank.upper(), 0) is None:
        raise Invalid('ref-write')
    for index in target.indices:
        if isinstance(index, (Index, KeywordIndex)) and not stable_index(index.value):
            # Only an explicit EXP compound assignment may bind an integer
            # method as an axis. Leave its entire argument tree on the slot.
            if not (symbols.native and update in ('+=', '-=') and target.bank == 'EXP'
                    and len(target.indices) == 2 and isinstance(index, Index) and _exp_axis(index.value)):
                raise Unsupported('unstable-index')
        if isinstance(index, int) and not 0 <= index <= 2147483647:
            raise Invalid('destination-index')
    return target


def _digit_cell(text: str, symbols: Symbols) -> str:
    # ff3ce7e Analyse dispatches only ASCII 0..9 to ReadInt64. A full-width
    # digit starts an identifier; reduceIdentifier requires an exact table hit.
    # Only a whole integer SET operand, never a substring or a computed axis.
    match = re.fullmatch(r'([A-Z]+)(?::(TARGET|MASTER|[0-9]+))?:(0[xX][0-9a-fA-F]{1,16}|'
                         r'0[bB][01]{1,64}|[０-９]\w+)', text.strip(' \t'))
    if not match or not symbols.headers_known or symbols.macro_names is None:
        return text
    bank, actor, column = match.groups()
    if bank not in (CHAR_ARRAYS if actor else ARRAYS):
        return text
    # N01Terms.Slot reads numeric actors as Int32, independently of the column limit.
    if actor and actor not in ('TARGET', 'MASTER') and (not NUMBER.fullmatch(actor) or int(actor) > 2147483647):
        raise Invalid('index')
    for word in (bank, actor or bank, column):
        key = word.casefold().upper()
        if (key in symbols.reserved or key in symbols.private or key in symbols.macro_names
                or key in symbols.macros or key in symbols.constant_keys or word in symbols.shared
                or word.casefold() in symbols.methods):
            return text
    if column.isascii():
        # High-bit patterns are negative in Convert.ToInt64, never valid columns.
        # The ordinary slot path checks the smaller host array limit as well.
        index = int(column, 0)
        if index >= 2**63:
            raise Invalid('index')
    elif definition := symbols.digit_columns.get((bank, column)):
        index = definition.number
    else:
        return text
    return f'{bank}:{actor}:{index}' if actor else f'{bank}:{index}'


def _tcvar_store(match: re.Match, symbols: Symbols) -> Store:
    owner, column, number = match.groups()
    if not symbols.headers_known or not integer_literal(number):
        raise Unsupported('unsupported-store')
    for token in ('TCVAR', owner, column):
        key = token.casefold().upper()
        if (key in symbols.private or key in symbols.reserved or key in symbols.macros
                or key in symbols.constant_keys or token in symbols.constants or token in symbols.shared
                or token.casefold() in symbols.methods):
            raise Unsupported('unsupported-store')
    # A variable or function takes precedence over a column name in the host.
    if not NUMBER.fullmatch(column):
        key = column.casefold().upper()
        if (('TCVAR', column) not in symbols.names or key in SYSTEM_VARIABLES or key in HOST_FUNCTIONS
                or any(alias.casefold() == column.casefold() for alias, *_ in symbols.alias_rows)):
            raise Unsupported('unsupported-store')
    dest = _write_slot(f'TCVAR:{owner}:{column}', symbols)
    if type(dest.indices[1]) is not int:
        raise Unsupported('unsupported-store')
    return Store(dest, expression(number, symbols))


def _indexed_store(match: re.Match, symbols: Symbols) -> Store:
    # ff3ce7e SET evaluates its integer source before SetValue resolves the
    # single axis. Never turn this into a read-modify-write or a second call.
    bank, _, text, number = match.groups()
    decl = symbols.shared[bank]
    if decl.const_values is not None:
        raise Invalid('const-write')
    if (not symbols.headers_known or decl.kind != 'int' or decl.chara or decl.second is not None
            or bank.upper() in symbols.private or not integer_literal(number)):
        raise Unsupported('indexed-store')
    axis = expression(text, symbols)
    if (type(axis) is not Method or len(axis.args) != 2 or type(axis.args[0]) is not Slot
            or is_text(axis.args[0]) or not stable_index(axis.args[0]) or type(axis.args[1]) is not Literal):
        raise Unsupported('unstable-index')
    return Store(Slot(decl.name, (Index(axis),)), int(number))


def _character_cell(dest: Slot) -> Slot:
    if len(dest.indices) != 2 or any(isinstance(i, KeywordIndex) for i in dest.indices):
        raise Unsupported('update-index')
    # Index(0) and a bare 0 both become SingleTerm in the native loader.
    indices = tuple(i.value if isinstance(i, Index) and type(i.value) is int else i for i in dest.indices)
    if any(type(i) is int and not 0 <= i <= 2147483647 for i in indices):
        raise Invalid('destination-index')
    return dest._replace(indices=indices)


def _joined_cflag_store(op: Op, symbols: Symbols) -> bool:
    # A join is one SET, not a new kind of update. Keep both live axes on
    # the original destination; only the column has a VariableSize bound.
    if (op.kind != 'store' or not isinstance(op.value, Store) or not stable_index(op.value.value)
            or not symbols.headers_known or symbols.macro_names is None
            or 'CFLAG' in symbols.reserved or 'CFLAG' in symbols.macro_names
            or 'CFLAG' in symbols.private or 'CFLAG' in symbols.shared):
        return False
    dest = op.value.dest
    size = symbols.sum_sizes.get('CFLAG')
    if not size or type(dest) is not Slot or dest.bank != 'CFLAG' or len(dest.indices) != 2:
        return False
    live = False
    for pos, axis in enumerate(dest.indices):
        if type(axis) is Index and _const_vector_axis(axis.value, symbols):
            live = True
        elif type(axis) is int:
            if not 0 <= axis < (size if pos else 2**31):
                return False
        elif type(axis) is not str or axis not in ARRAYS or axis in symbols.reserved or axis in symbols.macro_names:
            return False
    return live


def _text_target(bank: str, indices: str, symbols: Symbols) -> Slot:
    if not symbols.headers_known or (bank not in symbols.shared and bank.upper() in symbols.reserved):
        raise Unsupported('text-destination')
    return _write_slot(bank + indices, symbols, string=True)


def _row_fill(arg: str, symbols: Symbols) -> RowFill:
    # VARSET binds the character before evaluating end, start, then the value.
    # Leave this ordering and the reversal of descending ranges to the host.
    items = arguments(',' + arg)
    if not 1 <= len(items) <= 4:
        raise Invalid('fill-range')
    bank = items[0].partition(':')[0]
    shared = symbols.shared.get(bank)
    text = shared.kind == 'str' if shared else bank.upper() == 'CSTR'
    if (not symbols.headers_known or (not shared and bank.upper() in symbols.reserved)
            or not (shared.chara if shared else bank.upper() in CHAR_ARRAYS or text)):
        raise Unsupported('fill-target')
    dest = _write_slot(items[0], symbols, string=text)
    if len(dest.indices) != 2 or dest.indices[1] != 0:
        raise Unsupported('fill-target')
    value = call_value(items[1], symbols) if len(items) >= 2 else Literal('') if text else 0
    bounds = [expression(part, symbols) for part in items[2:]]
    if is_text(value) != text or any(map(is_text, bounds)):
        raise Invalid('fill-type')
    start, end = (bounds + [None, None])[:2]
    return RowFill(dest, value, start, end)


def _array(name: str, symbols: Symbols, *, write: bool = False) -> tuple[str, str]:
    if not symbols.headers_known or not NAME.fullmatch(name):
        raise Unsupported('array-name')
    if write and (name in symbols.const_text or symbols.readonly_integer(name)):
        raise Invalid('const-write')
    if name in symbols.shared:
        if symbols.shared[name].chara:
            raise Invalid('character-array')
        return name, symbols.shared[name].kind
    bank = name.upper()
    if symbols.private.get(bank, 0) is None:
        raise Invalid('ref-array')
    if bank in symbols.private_text:
        if name != symbols.private_text[bank]:
            raise Invalid('private-spelling')
        return name, 'str'
    if bank in symbols.private:
        if isinstance(symbols.private[bank], tuple):
            raise Invalid('array-dimension')
        return bank_name(name, symbols.private_parameters), 'int'
    if bank not in symbols.reserved:
        if bank in TEXT_BANKS - {'CSTR'}:
            return bank, 'str'
        if bank in ARRAYS:
            return bank, 'int'
    raise Unsupported('array-name')


def _writable_vector(token: str, symbols: Symbols) -> tuple[str, str]:
    name, kind = _array(token, symbols, write=True)
    if name in symbols.shared and symbols.shared[name].second is not None:
        raise Invalid('array-dimension')
    return name, kind


def _returns_on_all_branches(ops: list[Op], *, terminals: tuple[str, ...] = (
        'return-method', 'return-text-method')) -> bool:
    """Prove a terminal IF tree, without treating a loop body or SIF as exhaustive."""
    branches = []
    returned = False
    for op in ops:
        if op.kind in ('if', 'if-flag'):
            branches.append((True, False))
            returned = False
        elif op.kind in ('else', 'elseif'):
            complete, _ = branches.pop()
            branches.append((complete and returned, op.kind == 'else'))
            returned = False
        elif op.kind == 'end':
            complete, fallback = branches.pop()
            returned = complete and fallback and returned
        else:
            returned = op.kind in terminals
    return returned and not branches


def _ref_debug_body(ops: list[Op], private: list[Private | PrivateText | PrivateMatrix | PrivateRef]) -> bool:
    """The only write in a REF method is advancement of an owned FOR counter."""
    refs = {d.name for d in private if isinstance(d, PrivateRef)}
    counters = {d.name for d in private if isinstance(d, Private) and d.size == 1 and not d.dynamic and not d.initial}
    owned = refs | counters
    if len(owned) != len(private) or len({key.casefold() for key in owned}) != len(owned):
        return False

    def readable(value):
        if isinstance(value, Slot):
            return value.bank in owned and len(value.indices) == 1 and readable(value.indices[0])
        if isinstance(value, Index):
            return readable(value.value)
        if isinstance(value, Builtin):
            return value.name == 'STRLENS' and all(map(readable, value.args))
        if isinstance(value, Expr):
            return all(map(readable, value.args))
        if isinstance(value, Format):
            return all(map(readable, value.fragments))
        return isinstance(value, (str, int, Literal))

    # Inspect lowered operations so SIF and the canonical draft IF agree.
    # No implicit trust in a method call buried in a format or subscript.
    for i, op in enumerate(ops):
        if op.kind in ('debug-format', 'debug-format-line'):
            if not readable(op.value):
                return False
        elif op.kind == 'for':
            loop = op.value
            if (loop.counter.bank not in counters or loop.counter.indices != (0,)
                    or not all(map(readable, (loop.start, loop.limit, loop.step)))):
                return False
        elif op.kind == 'if':
            if not readable(op.value) or [v.kind for v in ops[i + 1:i + 3]] != ['break', 'end']:
                return False
        elif op.kind == 'break':
            if op.value != 'for' or not i or ops[i - 1].kind != 'if':
                return False
        elif op.kind not in ('next', 'end'):
            if op.kind != 'return-text-method' or i != len(ops) - 1 or op.value != Literal(''):
                return False
    return True


class BareTextPair(BareFirst):
    # Lexical only. An ordinary by-value CALL still renders explicit cells.
    __slots__ = ()


def _text_pair(params) -> bool:
    return len(params) == 2 and all(type(p.dest) is SharedTextSlot and p.default is None for p in params)


def _writer_operand(text: str, vector: str) -> str:
    # ff3ce7e ReadInt64: decimal, not octal. Only complete literals and
    # fixed cells of this REF; preserve the general parser and extent check.
    bank, sep, digits = text.rpartition(':')
    if (not sep or bank == vector) and re.fullmatch(r'0[0-9]{1,18}', digits):
        return bank + sep + (digits.lstrip('0') or '0')
    return text


def _writer_predicate(op: Op, params) -> Method | None:
    # No REF or computed actual can escape. The linker checks the whole method graph.
    call = op.value
    if (op.kind == 'if' and _text_pair(params) and type(call) is Method and len(call.args) == 2
            and type(call.args[0]) is int and type(call.args[1]) is Literal):
        return call
    return None


def _writer_extent(ops, params, *, symbols: Symbols | None = None) -> tuple[int, ...]:
    """One minimum per REF in parameter order, including all live reads."""
    pair = _text_pair(params)
    banks = [p.dest.bank for p in params[:2 if pair else 1]]
    extents = [2] * len(banks)  # Never infer a vector from a scalar declaration.
    text = type(params[0].dest) is SharedTextSlot

    def cell(value):
        if type(value) is not (SharedTextSlot if text else Slot) or value.bank not in banks or len(value.indices) != 1:
            return False
        axis, = value.indices
        if type(axis) is not int or not 0 <= axis < (65536 if text else 1_000_000):
            return False
        position = banks.index(value.bank)
        extents[position] = max(extents[position], axis + 1)
        return True

    def read(value):
        return (type(value) is int or cell(value)
                or len(params) == 2 and type(value) is Slot and value == params[1].dest)

    def text_atom(value):
        return type(value) is Literal or cell(value)

    def integer_cell(value):
        if type(value) is not Slot or len(value.indices) != 1:
            return False
        if not pair and len(params) == 2 and type(params[1].dest) is Slot and value == params[1].dest:
            return True  # Existing by-value scalar, not a second borrow.
        bank, (axis,) = value
        return (bank in ('FLAG', 'TFLAG', 'GLOBAL', 'ITEM', 'RESULT') and type(axis) is int and 0 <= axis < 1_000_000
                and (symbols is None or symbols.macro_names is not None and bank not in symbols.macro_names
                     and bank not in symbols.reserved and bank not in symbols.private and bank not in symbols.shared
                     and bank not in symbols.constant_keys and bank.casefold() not in symbols.methods
                     and axis < symbols.sum_sizes.get(bank, 0)))

    def master_guard(value):
        # A resolved column (including CSV names), never a computed axis.
        # MASTER stays live. Neither the actor nor the column is a REF read.
        if not pair or type(value) is not Expr or value.op != '!=' or len(value.args) != 2:
            return False
        left, right = value.args
        if (type(left) is not Slot or left.bank != 'CFLAG' or len(left.indices) != 2
                or left.indices[0] != 'MASTER' or type(left.indices[1]) is not int or type(right) is not int):
            return False
        column = left.indices[1]
        return (0 <= column < 1_000_000 and (symbols is None or symbols.macro_names is not None
                and column < symbols.sum_sizes.get('CFLAG', 0)
                and all(name not in symbols.private and name not in symbols.shared and name not in symbols.reserved
                        and name not in symbols.macro_names and name not in symbols.constant_keys
                        and name.casefold() not in symbols.methods for name in ('CFLAG', 'MASTER'))))

    def public_cell(value, *, live_actor=False):
        # No private, shared or computed subscript. Unlike a table column, a
        # character ID is not bounded by VariableSize; Slot binds it live.
        if type(value) is not Slot:
            return False
        bank, axes = value
        names = (bank,)
        if bank in ('CFLAG', 'TALENT') and len(axes) == 2:
            actor, column = axes
            if live_actor and actor in ('MASTER', 'TARGET', 'PLAYER', 'ASSI'):
                names += (actor,)
            elif type(actor) is not int or not 0 <= actor <= 2147483647:
                return False
        elif bank in ('LOCAL', 'ARG', *LETTER_BANKS) and len(axes) == 1:
            column, = axes
        else:
            return False
        return (type(column) is int and 0 <= column < 1_000_000
                and (symbols is None or symbols.macro_names is not None
                     and column < symbols.sum_sizes.get(bank, 0)
                     and all(name not in symbols.private and name not in symbols.shared and name not in symbols.reserved
                             and name not in symbols.macro_names and name not in symbols.constant_keys
                             and name.casefold() not in symbols.methods for name in names)))

    def root_cell(value):
        if public_cell(value):
            return True
        if (type(value) is not Slot or len(value.indices) != 1 or symbols is None
                or not symbols.native or not symbols.headers_known or symbols.macro_names is None):
            return False
        bank, (axis,) = value
        # Session has checked declaration uniqueness across the package. A
        # reservation alone is not a declaration or evidence of its length.
        decl = symbols.shared.get(bank)
        key = bank.upper()
        return (decl is not None and decl.name == bank and decl.kind == 'int'
                and not decl.chara and decl.second is None and decl.const_values is None
                and type(axis) is int and 0 <= axis < decl.size <= 65536
                and key in symbols.reserved and key not in symbols.private and bank not in banks
                and key not in symbols.macro_names and key not in symbols.constant_keys
                and bank.casefold() not in symbols.methods)

    def guard(value, *, compound=False):
        if type(value) is Slot:
            return integer_cell(value) or compound and public_cell(value, live_actor=True)
        if compound and type(value) is Builtin:
            # Already signature-checked by _builtin. Only scalar integer leaves;
            # no callbacks, REF arguments, random operands or omitted arguments.
            return (value.name in PURE_BUILTINS and not is_text(value) and 1 <= len(value.args) <= 256
                    and all(type(a) is int or integer_cell(a) or public_cell(a, live_actor=True) for a in value.args))
        if type(value) is not Expr or len(value.args) != 2:
            return False
        left, right = value.args
        if value.op == '||':
            # Inspect both branches for capacity, but emit the original lazy tree.
            return guard(left, compound=compound) and guard(right, compound=compound)
        if value.op not in ('==', '!='):
            return False
        if type(right) is int:
            return integer_cell(left) or compound and public_cell(left, live_actor=True)
        return any(type(a) is SharedTextSlot for a in value.args) and all(map(text_atom, value.args))

    def text_form(value):
        # Validate every hole before binding any caller. Both roots may alias,
        # so keep the Format intact for SP_SET rather than splitting the write.
        return (type(value) is str or pair and type(value) is Format
                and 1 <= len(value.fragments) <= 65536
                and all(type(part) in (str, int) or text_atom(part) for part in value.fragments))

    wrote = False
    depth = 0
    for index, op in enumerate(ops):
        v = op.value
        if op.kind == 'return' and index and index == len(ops) - 1 and (type(v) is int if text else read(v)):
            continue
        if text:
            # Snapshot the enclosing depth. ELSE/ELSEIF stay in the same IF.
            root_if = depth == 0 and op.kind == 'if'
            if op.kind in ('if', 'if-flag'):
                depth += 1
            elif op.kind == 'end':
                depth -= 1
            # SIF also lowers to if/if-flag ... end. The compact payload is
            # a live FLAG index, not an integer condition or a REF extent.
            if op.kind == 'if-flag':
                # lower() supplies the frozen size (zero if unknown); bind()
                # only recounts REF extents on units already accepted by lower().
                if (type(v) is not int or not 0 <= v <= 2147483647
                        or symbols is not None and v >= symbols.sum_sizes.get('FLAG', 0)):
                    return ()
                continue
            if op.kind in ('if', 'elseif'):
                # Branch structure is checked by lower(). Count reads in *all*
                # arms, including a condition whose cell is never written.
                if root_if and pair:
                    if root_cell(v) or (type(v) is Expr and v.op in ('==', '!=') and len(v.args) == 2
                                        and type(v.args[1]) is int and root_cell(v.args[0])):
                        continue
                # SIF is represented as IF / one write / END, including in drafts.
                compound = (root_if and index + 2 < len(ops) and ops[index + 1].kind == 'text-store'
                            and ops[index + 2].kind == 'end' and type(v) is Expr and v.op == '||'
                            and len(v.args) == 2 and type(v.args[0]) is Expr and type(v.args[1]) is Builtin)
                if not guard(v, compound=compound) and (not root_if or not master_guard(v) and _writer_predicate(op, params) is None):
                    return ()
                continue
            if op.kind in ('else', 'end') and v is None:
                continue
            if (op.kind == 'text-store' and cell(v.dest) and text_form(v.value)
                    or pair and op.kind == 'string-store' and cell(v.dest) and cell(v.value)):
                wrote = True
                continue
            return ()
        if op.kind != 'store' or not cell(v.dest):
            return ()
        if v.operator == '=' and read(v.value):
            continue
        if v.operator not in ('+=', '-=') or type(v.value) is not int or v.value < 0:
            return ()
    return tuple(extents) if ops and (not text or wrote) else ()


def _ref_guard(op: Op, params: tuple[Parameter, ...]) -> Method | None:
    """Only IF !predicate(TOINT(vector:index)), using the removal index itself."""
    test = op.value
    if (len(params) != 3 or op.kind != 'if' or not isinstance(test, Expr)
            or test.op != '!' or len(test.args) != 1):
        return None
    call = test.args[0]
    if type(call) is not Method or len(call.args) != 1:
        return None
    cell = SharedTextSlot(params[0].dest.bank, (Index(params[1].dest),))
    return call if call.args[0] == Builtin('TOINT', (cell,)) else None


def _ref_integer_body(ops: list[Op], params: tuple[Parameter, ...], private) -> bool:
    """Close the two integer REF roles locally. bind proves the target of each edge."""
    helper = len(params) == 3
    vector = params[0].dest.bank
    owned = {d.name: d.size for d in private if isinstance(d, Private) and not d.const and not d.dynamic}
    if (len(owned) + len(params) - 1 != len(private)
            or helper and any(isinstance(d, Private) and d.initial for d in private)):
        return False
    sites = []

    def readable(value, condition=False):
        if type(value) is int:
            return True
        if isinstance(value, Index):
            return readable(value.value)
        if type(value) is Slot:
            if helper and value == params[2].dest:
                return True
            if value.bank not in owned or len(value.indices) != 1:
                return False
            axis, = value.indices
            index = axis.value if isinstance(axis, Index) else axis
            if type(index) is int:
                return 0 <= index < owned[value.bank]
            return readable(index)
        if isinstance(value, Expr):
            return all(readable(arg, condition) for arg in value.args)
        if isinstance(value, Builtin) and value.name in ('TOINT', 'STRLENS'):
            cell, = value.args
            # ff3ce7e VariableParser supplies ZeroTerm for an omitted 1D axis.
            # Only these scalar consumers read cell zero; forwarding still needs
            # the bare vector identity and its separately certified call edge.
            if type(cell) is BareTextSlot:
                return cell.bank == vector and cell.indices == (0,)
            return (type(cell) is SharedTextSlot and cell.bank == vector and len(cell.indices) == 1
                    and readable(cell.indices[0]))
        if not helper and isinstance(value, RandomRange):
            return value.low == 0 and readable(value.high)
        if not helper and condition and type(value) is Method and len(value.args) == 3:
            array, index, counter = value.args
            # The host assembles every reader, even one with no incoming calls.
            if type(index) is int and not 0 <= index < 65536:
                return False
            if (type(array) is BareTextSlot and array.bank == vector and readable(index)
                    and type(counter) is BareSlot and counter == params[1].dest):
                sites.append(value.name)
                return True
        return False

    removed = traced = False
    for i, op in enumerate(ops):
        value = op.value
        if not helper and op.kind in ('debug-format', 'debug-format-line'):
            if (traced or not isinstance(value, Format) or len(value.fragments) != 4
                    or sum(type(v) is str for v in value.fragments) != 2
                    or not all(type(v) is str or type(v) is Slot and stable_index(v) and readable(v)
                               for v in value.fragments)):
                return False
            traced = True
        elif helper and _ref_guard(op, params) is not None:
            if i + 1 == len(ops) or ops[i + 1].kind != 'remove-array':
                return False
        elif op.kind in ('if', 'elseif', 'return-method'):
            before = len(sites)
            if not readable(value, op.kind == 'if') or len(sites) > before + 1:
                return False
        elif helper and op.kind == 'remove-array':
            if (removed or value != RemoveArray(vector, params[1].dest, 1)
                    or i + 1 == len(ops) or ops[i + 1].kind != 'store'
                    or ops[i + 1].value != Store(params[2].dest, 1, '-=')):
                return False
            removed = True
        elif op.kind == 'store':
            if helper:
                # The remove branch above has already checked this exact decrement.
                if not i or ops[i - 1].kind != 'remove-array':
                    return False
            elif value.dest.bank not in owned or not readable(value.dest) or not readable(value.value):
                return False
        elif not helper and op.kind == 'for':
            if not all(map(readable, value)):
                return False
        elif not helper and op.kind in ('next', 'break', 'continue'):
            continue
        elif not helper and op.kind == 'clear-array' and value in owned:
            continue
        elif not helper and op.kind == 'fill' and value.bank in owned and readable(value.value):
            continue
        elif op.kind not in ('else', 'end'):
            return False
    return removed if helper else len(sites) == 2 and sites[0] == sites[1]


# Preserve bare-name evidence until declarations distinguish REF from cell zero.
_NativeParam = tuple[str, int, int | Literal | None, bool]


_DEFAULT_PLUS = re.compile(r'[ \t]*\+[ \t]*(?=")')


def _text_default(value: str, author: bool) -> Literal:
    # ErbLoader.setLabelsArg accepts only a restructured SingleTerm. PlusStrStr
    # folds quoted literals; do not evaluate forms, variables or calls here.
    parts = []
    start = 0
    while True:
        end = _quoted_end(value, start)
        parts.append(_unquote(value[start:end]))
        if end == len(value):
            return Literal(''.join(parts))
        plus = _DEFAULT_PLUS.match(value, end)
        if author or not plus or len(parts) >= 64:  # 127 tokens; drafts use a single literal.
            raise Invalid('parameter-default')
        start = plus.end()


def _native_header(tail: str, author: bool, symbols: Symbols) -> tuple[_NativeParam, ...]:
    """Keep the original order and spelling until the declaration block closes."""
    items = arguments(tail) if author else _source_arguments(tail)
    if not all(items):  # ErbLoader uses isDefine: no omitted declaration.
        raise Invalid('missing-argument')
    if not 1 <= len(items) <= 256:
        raise Invalid('arity')
    # Only a required argument: entry assigns the real global cell, never ARG.
    if items in (('TARGET',), ('PLAYER',)) and symbols.headers_known and items[0] not in symbols.reserved:
        return ((items[0], 0, None, True),)
    slots = set()
    result = []
    reserved = PRIVATE_RESERVED | BUILTINS | SYSTEM_VARIABLES
    for item in items:
        target, sep, source = item.partition('=')
        match = re.fullmatch(r'([^\W\d]\w*)(?::([0-9]+))?', target.strip())
        if not match or (author and match[1] not in ('ARG', 'ARGS') and bool(sep) != bool(match[2])):
            raise Unsupported('signature')
        digits = match[2] or '0'
        if len(digits) > 19 or (author and not NUMBER.fullmatch(digits)) or int(digits) > 65535:
            raise Invalid('parameter-index')
        bank, index = match[1], int(digits)
        key = bank.casefold().upper()
        if bank not in ('ARG', 'ARGS'):
            if (len(items) > 17 or key in reserved or bank.upper() in reserved
                    or bank.casefold() in symbols.methods or bank.casefold() != bank.lower()):
                raise Unsupported('signature')
        if key in symbols.reserved or bank.upper() in symbols.reserved:
            raise Unsupported('signature')
        if (key, index) in slots:
            raise Invalid('duplicate-parameter')
        slots.add((key, index))
        value = source.strip()
        if not sep:
            default = None
        elif integer_literal(value):
            default = int(value)
        elif QUOTED.fullmatch(value):
            default = Literal(value[1:-1])
        elif not author and (number := _source_call_integer(value)) is not None:
            # ErbLoader.setLabelsArg requires a typed SingleTerm, never a live actual.
            if number >= 2**63:
                raise Invalid('parameter-default')
            default = number
        elif value.startswith('"'):
            # bind_parameter checks the declared type and rejects defaults on REF.
            default = _text_default(value, author)
        else:
            default = symbols.constant(value)
            if default is None:
                raise Invalid('parameter-default')
        result.append((bank, index, default, not sep and match[2] is None))
    return tuple(result)


def _private_header(tail: str, author: bool, symbols: Symbols) -> tuple[tuple[Parameter, ...], tuple[str, ...]]:
    """Only the canonical draft spells out private index zero and its default."""
    if not tail.startswith('(') or not tail.endswith(')'):
        raise Unsupported('signature')
    items = arguments(tail)
    prefix = ()
    if len(items) > 1:
        if 'ARGS' in symbols.reserved or not re.fullmatch(r'ARGS(?::0)?(?:[ \t]*=[ \t]*"")?', items[0]):
            raise Unsupported('signature')
        prefix = (Parameter(Slot('ARGS', (0,)), Literal('')),)
        items = items[1:]
    if not 1 <= len(items) <= 16:
        raise Unsupported('signature')
    suffix = r':0[ \t]*=[ \t]*0' if author else ''
    names = []
    for item in items:
        match = re.fullmatch(r'([^\W\d]\w*)' + suffix, item)
        if (not match or match[1].upper() in PRIVATE_RESERVED | BUILTINS
                or match[1].casefold().upper() in PRIVATE_RESERVED | BUILTINS
                or match[1].casefold() in symbols.methods):
            raise Unsupported('signature')
        names.append(match[1])
    if len({s.casefold() for s in names}) != len(names) or len({s.upper() for s in names}) != len(names):
        raise Unsupported('duplicate-parameter')
    return prefix, tuple(names)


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

    # Scope is file-local during compilation, and cleared at every header.
    symbols = replace(symbols, private={}, private_text={}, const_text=set(), const_int=set(),
                      private_parameters=(), local_sizes={}) if symbols is not None else Symbols()
    private: list[Private | PrivateText | PrivateMatrix | PrivateRef] = []
    pure_body = True
    style_slots: set[str] = set()
    # Unit-local IR name -> declaration spelling. Symbols.private alone
    # cannot distinguish static storage from a DYNAMIC frame.
    price_limits: dict[str, str] = {}
    method: Span | None = None
    returns = None
    units: list[Unit] = []
    header = Span(1, offset, offset)
    name = source_name = ''
    params: tuple[Parameter, ...] = ()
    pending: tuple[str, ...] = ()
    signature: tuple[_NativeParam, ...] = ()
    lengths = symbols.local_sizes
    frozen_sum_sizes = symbols.sum_sizes
    tcvar_owners: set[str] = set()  # Exact spellings of this unit's private integer vectors.
    ops: list[Op] = []
    errors: dict[str, Issue] = {}
    blocks: list[Block] = []
    skip: Span | None = None
    single: Span | None = None
    transfer: Span | None = None
    data_block: _PrintData | None = None

    def reject(code: str, at: Span, state: State = State.BLOCKED) -> None:
        if code not in errors or state > errors[code].state:
            errors[code] = Issue(code, at, state)
            ops.clear()

    def bind_parameter() -> None:
        nonlocal pending, params, signature
        if signature:
            specs, signature = signature, ()
            names, pending = pending, ()
            if specs[0][0] in ('TARGET', 'PLAYER'):
                # Only a static ordinary CALL may enter a PLAYER procedure (checked by bind).
                player_proc = (specs[0][0] == 'PLAYER' and method is None and returns is None
                               and name not in SYSTEM and not SYSTEM_NUMBER.fullmatch(name))
                if private or lengths or (returns != 'int' and not player_proc):
                    reject('signature', header)
                    return
                params = (Parameter(Slot(specs[0][0], (0,)), None),)
                return
            declared = {d.name: d for d in private}
            refs = {d.name: d for d in private if isinstance(d, PrivateRef)}
            # A vector's cell zero also needs the fixed-cell gate. The host binds
            # each destination independently; _native_header deduplicates (bank, index).
            indexed = any(isinstance(d := declared.get(bank), Private) and d.size > 1 for bank in names)
            if indexed and (refs or not 2 <= len(specs) <= 17 or len(names) != len(specs)
                            or any(not isinstance(declared.get(bank), Private) or bank.upper() in HOST_FUNCTIONS
                                   or len(bank) > 512 for bank in names)):
                reject('signature', header, State.BLOCKED if author else State.LEGACY)
                return
            if refs:
                if returns is None and len(refs) == 2:
                    valid = (name not in SYSTEM and not SYSTEM_NUMBER.fullmatch(name)
                             and len(private) == len(specs) == 2 and all(d.text for d in refs.values())
                             and {p[0] for p in specs} == set(refs))
                elif returns is None:
                    valid = (name not in SYSTEM and not SYSTEM_NUMBER.fullmatch(name)
                             and len(refs) == 1 and len(specs) in (1, 2)
                             and specs[0][0] in refs
                             and len(private) == len(names)
                             and (len(specs) == 1 or (specs[1][1] == 0 and specs[1][2] in (None, 0)
                                  and (specs[1][0] == 'ARG' or isinstance(declared.get(specs[1][0]), Private)))))
                elif returns == 'str':
                    valid = len(refs) == len(specs)
                else:
                    # Only (text REF, integer) -> (text REF, integer, integer REF).
                    valid = (returns == 'int' and len(specs) in (2, 3) and len(refs) == len(specs) - 1
                             and specs[0][0] in refs and refs[specs[0][0]].text
                             and isinstance(declared.get(specs[1][0]), Private)
                             and (len(specs) == 2 or specs[2][0] in refs and not refs[specs[2][0]].text))
                if not valid or any(not bare for bank, _, _, bare in specs if bank in refs):
                    reject('ref-signature', header)
                    return
            bound = []
            for bank, index, default, bare in specs:
                if bank in refs:
                    dest = (SharedTextSlot if refs[bank].text else Slot)(bank, (0,))
                    bound.append(Parameter(dest, None))
                    continue
                if bank in ('ARG', 'ARGS'):
                    text = bank == 'ARGS'
                    dest = Slot(bank, (index,))
                else:
                    decl = declared.get(bank)
                    text = isinstance(decl, PrivateText)
                    if ((author and bare) or not isinstance(decl, (Private, PrivateText))
                            or (decl.size != 1 and not indexed) or index >= decl.size
                            or decl.initial or decl.const or (not text and decl.dynamic)):
                        reject('signature', header, State.BLOCKED if author else State.LEGACY)
                        return
                    dest = (SharedTextSlot if text else Slot)(bank, (index,))
                if default is None:
                    default = Literal('') if text else 0
                if isinstance(default, Literal) != text:
                    reject('parameter-default', header)
                    return
                bound.append(Parameter(dest, default))
            symbols.private_parameters = names
            params = tuple(bound)
            return
        if not pending:
            return
        # Close the header once, even if the first statement subsequently fails.
        targets, pending = pending, ()
        scalar = {d.name for d in private if isinstance(d, Private) and d.size == 1 and not d.dynamic and not d.initial}
        folded = {target.casefold() for target in targets}
        allowed = not method or (symbols.native and returns == 'int' and not params and len(targets) == 1)
        if (allowed and not errors and scalar.issuperset(targets)
                and not any(key.casefold() in folded for key in symbols.reserved)):
            symbols.private_parameters = targets
            params += tuple(Parameter(slot(target, symbols), 0) for target in targets)
        else:
            reject('signature', header, State.BLOCKED if author else State.LEGACY)

    def ref_helper() -> bool:
        # bind_parameter already proved the types; finish still has to prove
        # the ordered remove/decrement pair before either operation can escape.
        return returns == 'int' and len(params) == 3 and params[0].default is params[2].default is None

    def case_transfers(stop: int) -> list[Op] | None:
        # Native constant GOTO resumes after its dollar line. Keep the CASE
        # separators, selectors and all source positions exactly where they are.
        if (not symbols.native or method or name in EVENTS or not symbols.headers_known
                or symbols.macro_names is None or any(isinstance(d, PrivateRef) for d in private)):
            return None
        point, jump = ('case-point', 'case-goto') if author else ('local-label', 'local-goto')
        points, edges, rows, arms = [], [], {}, []
        depth = 0
        if_paths = {}
        cases, paths = [], {}
        for i, op in enumerate(ops):
            k = op.kind
            if k in (point, jump):
                if (op.at.line in rows or len(rows) >= 256
                        or op.value.upper() in symbols.macro_names or len(op.value) > 512
                        or not re.fullmatch(r'[A-Za-z0-9_\u3040-\u30ff\u3400-\u9fff]+', op.value)):
                    return None
                if_paths[i] = tuple(arms)
                paths[i] = tuple(cases)
                rows[op.at.line] = op
                if k == point:
                    if i + 1 >= len(ops) or ops[i + 1].kind in (point, 'case', 'end-select', 'else', 'elseif', 'end'):
                        return None
                    points.append((i, op.value, depth))
                else:
                    edges.append((i, op.value))
            elif (k in LOOPS or k.upper() in LOOP_END or k in ('break', 'continue', 'forward', 'default',
                    'local-anchor', 'local-label', 'local-goto', 'catch', 'end-catch', 'placeholder', 'fallthrough')
                    or k.startswith(('try', 'debug-', 'restart-'))):
                return None
            elif k == 'select':
                depth += 1
                cases.append(i)
            elif k == 'case':
                cases[-1] = i
            elif k == 'end-select':
                cases.pop()
                depth -= 1
            elif k in ('if', 'if-flag'):
                arms.append(i)
            elif k in ('elseif', 'else'):
                arms[-1] = i
            elif k == 'end':
                arms.pop()
        if len(points) != 2 or not edges:
            return None
        (a, inner, deep), (b, outer, shallow) = points
        if inner.upper() == outer.upper() or inner.casefold() == outer.casefold():
            return None
        mixed = (deep > shallow and edges[0][0] < a < b < edges[-1][0]
                 and all(target == (outer if pc < b else inner) for pc, target in edges))
        if not mixed:
            # Only outward CASE exits. Strict crossing iff
            # an earlier edge to a precedes a later edge to b on one side.
            if not (edges[-1][0] < a or b < edges[0][0]):
                return None
            seen = crossed = False
            for pc, target in edges:
                if target == inner:
                    dest = a
                    seen = True
                elif target == outer:
                    dest = b
                    crossed |= seen
                else:
                    return None
                if paths[pc][:len(paths[dest])] != paths[dest]:
                    return None
            if not crossed:
                return None
        # Both crossing proofs above bind every edge to one exact point.
        # IF/ELSEIF/ELSE PCs identify arms, not just nesting depth. Only a
        # forward edge may shed IF scopes; a retry must keep the whole path.
        for pc, target in edges:
            dest = a if target == inner else b
            source_if, dest_if = if_paths[pc], if_paths[dest]
            if source_if != dest_if and (pc > dest or source_if[:len(dest_if)] != dest_if):
                return None
        for n, raw in enumerate(physical_lines[header.line:stop], header.line + 1):
            line = raw.removesuffix('\r').strip(' \t')
            if '[[' in raw or ';!;' in raw or ';#;' in raw or line.lstrip().startswith(('[', '{', '}')):
                return None
            edge = rows.pop(n, None)
            if edge is None:
                if line.lstrip().upper().startswith(('$', 'GOTO', 'TRYGOTO', 'TRYCGOTO', '选择定点', '选择转往')):
                    return None
                continue
            prefix = (r'选择定点[ \t]+' if author else r'\$[ \t]*') if edge.kind == point else (
                r'选择转往[ \t]+' if author else r'GOTO[ \t]+')
            if not re.fullmatch(prefix + re.escape(edge.value), strip_comment(line).rstrip(' \t')):
                return None
        if rows:
            return None
        kinds = {point: 'case-point', jump: 'case-goto'}
        return _bounded_structure([op._replace(kind=kinds[op.kind]) if op.kind in kinds else op for op in ops])

    def anchored_retry(stop: int) -> list[Op] | None:
        # Called only for a complete non-REF procedure with two labels. No
        # original loop: the only DO in its draft must be the generated retry.
        labels = [i for i, o in enumerate(ops) if o.kind == 'local-label']
        a, b = (ops[i].value for i in labels)
        if (a.upper() == b.upper() or a.casefold() == b.casefold()
                or any(word.upper() in symbols.macro_names or len(word) > 512
                       or not re.fullmatch(r'[A-Za-z0-9_\u3040-\u30ff\u3400-\u9fff]+', word)
                       for word in (a, b))):
            return None
        depth = 0
        jump = None
        result = ops.copy()
        for i, op in enumerate(ops):
            kind = op.kind
            if (kind in ('forward', 'select') or kind.startswith(('try', 'debug-', 'restart-'))
                    or kind in LOOPS and not (author and kind == 'do')):
                return None
            if kind in ('if', 'if-flag'):
                depth += 1
            elif kind == 'end':
                depth -= 1
            elif kind == 'local-label':
                if depth:
                    return None
                result[i] = op._replace(kind='local-anchor')
            elif kind == 'local-goto':
                if jump is not None or author:
                    return None
                jump = op
        if author:
            # Both labels are inert. Only the structured DO owns the edge.
            shape = [(i, o) for i, o in enumerate(ops) if o.kind in ('do', 'continue', 'break', 'loop')]
            if ([o.kind for _, o in shape] != ['do', 'continue', 'break', 'loop']
                    or shape[0][0] - 1 not in labels or shape[-2][0] + 1 != shape[-1][0]
                    or shape[-1][1].value != 1):
                return None
            return result
        if jump is None or jump.value not in (a, b):
            return None
        target = labels[0 if jump.value == a else 1]
        if ops[target].at.line >= jump.at.line:
            return None
        # Every physical transfer must be the exact one seen in IR. Exclude
        # conditional text, renames, joins, list/FORM lookups and skipped rows.
        for number, row in enumerate(physical_lines[header.line:stop], header.line + 1):
            text = row.removesuffix('\r').strip(' \t')
            if ('[[' in row or ';!;' in row or ';#;' in row
                    or text.lstrip().upper().startswith(('[', '{', '}', 'TRYGOTO', 'TRYCGOTO'))):
                return None
            if number == jump.at.line:
                if not re.fullmatch(r'GOTO[ \t]+' + jump.value, text):
                    return None
            elif text.lstrip().upper().startswith('GOTO'):
                return None
        # Retain the named line before DO, including its original span. Only
        # the synthetic copy is consumed by the existing retry proof.
        result.insert(target + 1, ops[target])
        return _structure_retries(result, native=True)

    def unused_anchor(stop: int) -> list[Op] | None:
        # Establish the full source inventory before retaining any unused
        # label. A draft has only the retained labels and structured edges.
        labels = {}
        refs = set()
        rows = {}
        depth = 0
        for i, op in enumerate(ops):
            kind = op.kind
            if kind == 'forward' or kind.startswith(('try', 'debug-', 'restart-')):
                return None
            if kind in LOOPS or kind in ('if', 'if-flag', 'select'):
                depth += 1
            elif kind.upper() in LOOP_END or kind in ('end', 'end-select'):
                depth -= 1
            elif kind in ('local-label', 'local-goto'):
                if op.at.line in rows:
                    return None
                rows[op.at.line] = op
                if kind == 'local-goto':
                    refs.add(op.value)
                else:
                    if (op.value in labels or op.value.upper() in symbols.macro_names or len(op.value) > 512
                            or not re.fullmatch(r'[A-Za-z0-9_\u3040-\u30ff\u3400-\u9fff]+', op.value)):
                        return None
                    labels[op.value] = i, depth
        if ((author and refs) or (not author and not refs) or not refs <= labels.keys()
                or not 1 <= len(labels) - len(refs) <= 4
                or len(set(map(str.upper, labels))) != len(labels)
                or len(set(map(str.casefold, labels))) != len(labels)):
            return None
        spare = labels.keys() - refs
        guarded = any(labels[key][1] for key in spare)
        if author and not guarded:
            return None
        if not guarded and (len(spare) != 1 or len(rows) == 3 and not any(d for _, d in labels.values())):
            return None
        # Require a bijection with physical transfers, not merely a set
        # difference on a view after skipping, joining or replacing rows.
        for n, raw in enumerate(physical_lines[header.line:stop], header.line + 1):
            line = raw.removesuffix('\r').strip(' \t')
            if '[[' in raw or ';!;' in raw or ';#;' in raw or line.lstrip().startswith(('[', '{', '}')):
                return None
            edge = rows.pop(n, None)
            if edge is None:
                if line.lstrip().upper().startswith(('$', 'GOTO', 'TRYGOTO', 'TRYCGOTO')):
                    return None
            else:
                prefix = r'局部标记[ \t]+' if author else r'\$[ \t]*' if edge.kind == 'local-label' else r'GOTO[ \t]+'
                if not re.fullmatch(prefix + re.escape(edge.value), line):
                    return None
        if rows:
            return None

        if guarded:
            # Only unused labels become inert. Keep their PCs and spans; the
            # existing proof still has to bind every remaining edge exactly.
            body = ops.copy()
            for key in spare:
                i, _ = labels[key]
                body[i] = body[i]._replace(kind='local-anchor')
            if not author:
                body = _local_regions(body, symbols)
            if body is None or not any(o.kind in ('break', 'continue') and o.value == 'do' for o in body):
                return None
            # A generated DO can surround an arm, but cannot stand in for it.
            # Reject loop-only anchors, SELECT, and more than one root label.
            stack = []
            roots = 0
            for op in body:
                kind = op.kind
                if kind in LOOPS or kind in ('if', 'if-flag', 'select'):
                    stack.append(kind)
                elif kind.upper() in LOOP_END or kind in ('end', 'end-select'):
                    stack.pop()
                elif kind == 'local-anchor':
                    if not stack:
                        roots += 1
                    elif 'select' in stack or not any(k in ('if', 'if-flag') for k in stack):
                        return None
            return body if roots <= 1 and roots < len(spare) else None

        anchor, level = labels[next(iter(spare))]
        # Cut at the first used endpoint. Do not leave its arm or loop;
        # close every child block enclosing the final edge. In particular,
        # an outer WHILE remains outside the proof, and any BREAK/CONTINUE
        # that would be captured by a generated DO fails the existing proof.
        edges = [i for i, op in enumerate(ops) if op.kind in ('local-label', 'local-goto') and i != anchor]
        start, last = edges[0], edges[-1]
        for end in range(start, len(ops)):
            kind = ops[end].kind
            if end == anchor:
                return None
            if kind in LOOPS or kind in ('if', 'if-flag', 'select'):
                level += 1
            elif kind.upper() in LOOP_END or kind in ('end', 'end-select'):
                level -= 1
                if level < 0:
                    return None
            elif not level and kind in ('else', 'elseif', 'case', 'default'):
                return None
            if end >= last and not level:
                region = ops[start:end + 1]
                body = _structure_retries(region, native=True)
                if body is None:
                    return None
                result = ops.copy()
                result[anchor] = ops[anchor]._replace(kind='local-anchor')
                result[start:end + 1] = body
                return _bounded_structure(result)
        return None

    def isolated_anchor(stop: int) -> list[Op] | None:
        # Only a fully parsed procedure can prove absence of references. The
        # host resolves even GOTOFORM and TRYGOTOLIST under CurrentLabel.
        # Do not infer absence from a partial IR or a filtered source region.
        if (len(ops) < 2 or not symbols.headers_known or symbols.macro_names is None
                or any(isinstance(d, PrivateRef) for d in private)):
            return None
        if author and (guarded := unused_anchor(stop)) is not None:
            return guarded
        if sum(o.kind == 'local-label' for o in ops) == 2:
            pair = anchored_retry(stop)
            if pair is not None or author:
                return pair
        if not author and any(o.kind == 'local-goto' for o in ops):
            return unused_anchor(stop)
        index = None
        depth = 0
        for i, op in enumerate(ops):
            kind = op.kind
            if (kind in ('local-goto', 'forward') or kind.startswith(('debug-', 'try', 'restart-'))):
                return None
            if kind in LOOPS or kind in ('if', 'if-flag', 'select'):
                depth += 1
            elif kind.upper() in LOOP_END or kind in ('end', 'end-select'):
                depth -= 1
            elif kind == 'local-label':
                if index is not None or depth:
                    return None
                index = i
        if index is None or depth:
            return None
        label = ops[index]
        if (label.value.upper() in symbols.macro_names or len(label.value) > 512
                or any(ord(c) > 0xffff or not (c.isalpha() or c.isdecimal() or c == '_') for c in label.value)):
            return None
        if not author:
            for row in physical_lines[header.line:stop]:
                head = row.lstrip(' \t\u3000').upper()
                if (head.startswith(('[', '{', '}', 'GOTO', 'TRYGOTO', 'TRYCGOTO'))
                        or '[[' in row or ';!;' in row or ';#;' in row):
                    return None
        result = ops.copy()
        result[index] = label._replace(kind='local-anchor')
        return result

    def debug_after_guard(stop: int) -> list[Op] | None:
        # A root debug section is a cut only when the entire local edge was
        # closed before it. Neither debug mode may feed a different SIF body.
        if symbols.macro_names is None or any(isinstance(d, PrivateRef) for d in private):
            return None
        start = next(i for i, op in enumerate(ops) if op.kind == 'debug-if')
        prefix, tail = ops[:start], ops[start:]
        if (len(tail) < 4 or tail[1].kind not in ('text', 'format')
                or tail[2].kind != 'newline' or tail[3].kind != 'debug-end'
                or [o.at.line - tail[0].at.line for o in tail[:4]] != [0, 1, 1, 2]):
            return None
        if (any(o.kind in LOOPS or o.kind.startswith(('try', 'restart-')) for o in ops)
                or any(o.kind.startswith('debug-') for o in prefix)
                or any(o.kind.startswith(('local-', 'debug-')) for o in tail[4:])):
            return None
        labels = [o for o in prefix if o.kind == 'local-label']
        jumps = [o for o in prefix if o.kind == 'local-goto']
        if (len(labels) != 1 or len(jumps) != 1 or labels[0].value != jumps[0].value
                or labels[0].value.upper() in symbols.macro_names):
            return None
        for n, row in enumerate(physical_lines[header.line:stop], header.line + 1):
            text = row.removesuffix('\r').strip(' \t')
            if n == tail[0].at.line + 1:
                if not text.startswith(('PRINTL ', 'PRINTFORML ')):
                    return None
            elif n not in (tail[0].at.line, tail[3].at.line) and text.startswith(('[', '{', '}')):
                return None
            if '[[' in row or ';#;' in row or ';!;' in row:
                return None
        # No forward opcode may coexist with debug-if, including in drafts.
        # Keep the guard and suffix outside the generated ELSE or DO region.
        region = _guarded_skip(prefix)
        return _bounded_structure(region + tail) if region is not None else None

    def finish(stop: int) -> None:
        nonlocal single, transfer, data_block
        if (transfer or any(op.kind in RESTART_WORDS for op in ops)) and (
                guard := next((op for op in ops if op.kind == 'debug-sif'), None)):
            reject('debug-sif-transfer', guard.at)
        if data_block:
            reject('unclosed-print-data', data_block.start)
            data_block = None
        bind_parameter()
        # Keep the package signature and its own defaults. Never supply the
        # compatibility handler's implicit TARGET or retry a mismatched call.
        if (symbols.native and method and name in FALLEN_DEFAULTS
                and (returns != 'int' or len(params) > 1 or any(type(p.default) is not int for p in params))):
            reject('method-policy', method)
        if single:
            reject('dangling-sif', single)
        if skip:
            reject('skip-boundary', skip)
        if blocks:
            reject('unclosed-' + blocks[0].kind, blocks[0].at)
        # RESTART jumps to the parent label in the current frame. The site check
        # excludes live loops; closed loops re-enter through their own headers.
        restart = next((o for o in ops if o.kind in RESTART_WORDS), None) if returns != 'int' else None
        if restart and any(o.kind.startswith(('try', 'debug-')) for o in ops):
            reject('restart-context', restart.at)
        # Check the entire numbered entry before any local edge can be rewritten.
        if restart and SYSTEM_NUMBER.fullmatch(name) and (transfer or any(o.kind in LOOPS for o in ops)):
            reject('restart-context', restart.at)
        return_kind = 'return-text-method' if returns == 'str' else 'return-method'
        if transfer:
            structured = None
            if method:
                # ff3ce7e GOTO is METHOD_SAFE; the native forward opcode is not.
                if not errors and not any(isinstance(d, PrivateRef) for d in private):
                    structured = _method_guarded_skip(ops, return_kind)
            elif author and not errors and any(op.kind in ('case-point', 'case-goto') for op in ops):
                structured = case_transfers(stop)
            elif (not errors and symbols.native and not author and not restart
                  and any(op.kind == 'debug-if' for op in ops)):
                structured = debug_after_guard(stop)
            elif not errors and not any(op.kind in ('debug-if', 'restart-method') for op in ops):
                if symbols.native:
                    structured = _forward_ops(ops)
                # Only verified native forward edges may coexist with RESTART.
                # Never surround it with a synthesized retry or exit loop.
                if structured is None and not author and not restart:
                    structured = _structure_retries(ops, native=symbols.native)
                    if structured is None and symbols.native:
                        structured = _structure_exit(ops)
                        if structured is None:
                            structured = _retry_with_exit(ops)
                        if structured is None:
                            structured = _guarded_skip(ops)
                        if structured is None:
                            structured = _ancestor_retry(ops)
                        if structured is None:
                            structured = _ancestor_exit(ops)
                        if structured is None:
                            structured = _paired_if_guards(ops)
                if structured is None and symbols.native and not restart:
                    structured = isolated_anchor(stop)
                    if structured is None and not author:
                        structured = _local_regions(ops, symbols)
                        if structured is None:
                            structured = case_transfers(stop)
            if structured is None:
                reject('unsupported-transfer', transfer)
            else:
                ops[:] = structured
            transfer = None
        empty_candidate = pure_body and not author and not ops and not errors
        if not ops and not errors and not (method and symbols.native):
            # Process.ScriptProc ends an ordinary function at the next label or EOF.
            if name and not author and not method and name not in SYSTEM and not SYSTEM_NUMBER.fullmatch(name):
                ops.append(Op('fallthrough', 0, header))
            else:
                reject('empty', header)
        if ops and ops[0].kind == 'fallthrough' and len(ops) != 1:
            reject('invalid-fallthrough', ops[0].at)
        if ops and ops[0].kind == 'placeholder' and len(ops) != 1:
            reject('invalid-placeholder', ops[0].at)
        adapted_return = False
        if method and not errors and (not ops or ops[-1].kind != return_kind):
            if symbols.native:
                # The loader requires a typed structural tail even after THROW.
                # Never replace THROW with a return or count it as a normal return.
                # A native adaptation, not a claim about historical fallthrough.
                adapted_return = not _returns_on_all_branches(ops)
                ops.append(Op(return_kind, Literal('') if returns == 'str' else 0, ops[-1].at if ops else method))
            else:
                reject('method-fallthrough', method)
        if not errors and any(isinstance(d, PrivateRef) for d in private):
            if (not params or lengths or not (
                    not method and returns is None and _writer_extent(ops, params, symbols=symbols)
                    or returns == 'str' and all(p.default is None for p in params) and _ref_debug_body(ops, private)
                    or returns == 'int' and _ref_integer_body(ops, params, private))):
                reject('ref-body', header)
        units.append(Unit(name, header, tuple(ops), tuple(errors.values()), params, tuple(private), method,
                          source_name, returns, empty_candidate, adapted_return,
                          lengths.get('#LOCALSIZE'), lengths.get('#LOCALSSIZE')))
        lengths.clear()
        tcvar_owners.clear()
        symbols.sum_sizes = frozen_sum_sizes
        symbols.private.clear()
        symbols.private_text.clear()
        symbols.const_text.clear()
        symbols.const_int.clear()
        symbols.private_parameters = ()
        style_slots.clear()
        price_limits.clear()
        private.clear()
        single = None
        blocks.clear()
        ops.clear()
        errors.clear()

    def debug_test(cond: Operand) -> bool:
        return (isinstance(cond, Expr) and cond.op == '==' and len(cond.args) == 2
                and all(type(v) is Slot and not is_text(v) and v.bank != 'NO'
                        and len(v.indices) == 1 and type(v.indices[0]) is int
                        and symbols.private.get(v.bank.upper(), 0) is not None for v in cond.args))

    def statement(line: str, at: Span, *, debug_statement: bool = False, paired: bool = False) -> None:
        nonlocal single, method, transfer, returns, data_block
        parts = re.split(r'[ \t]', line, maxsplit=1)
        token, arg = parts[0], parts[1] if len(parts) == 2 else ''
        key = AUTHOR.get(token, '') if author else token.upper()
        if blocks and blocks[-1].kind == 'empty-debug':
            if key != '[ENDIF]' or arg.strip():
                raise Invalid('debug-boundary')
            blocks.pop()
            return
        if data_block:
            completed = data_block.consume(key, arg, symbols, author)
            if completed is not None:
                if not errors:
                    ops.append(completed)
                data_block = None
            return
        if symbols.native and key in ('#LOCALSIZE', '#LOCALSSIZE'):
            number = arg.strip()
            if (name in EVENTS or ops or single or blocks or key in lengths or not NUMBER.fullmatch(number)
                    or not 1 <= int(number) <= 65536):
                raise Invalid('local-size')
            lengths[key] = int(number)
            return
        if key in ('#DIM', '#FUNCTION') or (symbols.native and key in ('#FUNCTIONS', '#DIMS')):
            if ops or single or blocks:
                raise Invalid('late-declaration')
            if key in ('#FUNCTION', '#FUNCTIONS'):
                if arg.strip() or method or name in SYSTEM or SYSTEM_NUMBER.fullmatch(name):
                    raise Invalid('method-header')
                method = at
                returns = 'str' if key == '#FUNCTIONS' else 'int'
                if ((returns == 'str') != (name in symbols.text_methods)
                        or name not in symbols.methods or name.upper() in symbols.reserved or not symbols.headers_known
                        or (symbols.native and not NAME.fullmatch(source_name))):
                    reject('method-policy', at)
                return
            text_decl = key == '#DIMS'
            left, sep, initial = arg.partition('=') if symbols.native else (arg, '', '')
            left = left.strip(' \t')
            if symbols.native and (ref := re.fullmatch(r'(?ai:REF)[ \t]+([^\W\d]\w*)(?:[ \t]*,[ \t]*0)?', left)):
                # ff3ce7e: omitted size and a single ,0 both yield a rank-one
                # reference. Neither declares storage or a default element.
                spelling = ref[1]
                bank = spelling.upper()
                if (sep or spelling not in pending or len(spelling) > 512 or not symbols.headers_known
                        or bank in symbols.private or bank in HOST_FUNCTIONS or spelling.casefold().upper() in HOST_FUNCTIONS
                        or bank in symbols.reserved or spelling in symbols.shared or bank in symbols.macros):
                    raise Invalid('ref-declaration')
                symbols.private[bank] = None
                if text_decl:
                    symbols.private_text[bank] = spelling
                private.append(PrivateRef(spelling, text_decl, at))
                return
            const = symbols.native and bool(re.match(r'CONST[ \t]+', left, re.I | re.ASCII))
            if const:
                if not sep:
                    raise Invalid('private-const-initial')
                left = left.split(None, 1)[1]
            second = None
            if symbols.native and not text_decl and not sep and left.count(',') == 2:
                head, first, last = left.split(',')
                # Both axes must resolve independently, without allocating storage
                # or evaluating script expressions during import.
                other = _private_dimension(f'{head},{last}', symbols)
                if not other or not other[3]:
                    raise Invalid('matrix-size')
                second = int(other[3])
                left = f'{head},{first}'
            dim = _private_dimension(left, symbols)
            if not dim:
                reject('directive', at, State.BLOCKED if author else State.LEGACY)
                return
            bank = dim[2].upper()
            size = int(dim[3] or '1')
            if (size > 1_000_000 or bank in RESERVED or bank in symbols.reserved
                    or bank in symbols.private or not symbols.headers_known
                    or (pending and (bank in SYSTEM_VARIABLES or dim[2].casefold().upper() in SYSTEM_VARIABLES))):
                raise Invalid('private-declaration')
            dynamic = (dim[1] or '').upper() == 'DYNAMIC'
            if const and not text_decl and (dim[1] or bank in HOST_FUNCTIONS or dim[2].casefold().upper() in HOST_FUNCTIONS):
                raise Invalid('private-const-declaration')
            if text_decl:
                # A uniquely bound string method may own its exact namesake
                # lookup table. Parenthesized calls remain distinct from slots.
                own_table = (const and not dim[1] and returns == 'str' and dim[2] == source_name
                             and name in symbols.text_methods and name in symbols.methods)
                if (bank in SYSTEM_VARIABLES | PRIVATE_RESERVED | BUILTINS
                        or (dim[2].casefold() in symbols.methods and not own_table)
                        or len(dim[2]) > 512 or (dynamic and sep)):
                    raise Invalid('private-text-declaration')
                values = arguments(',' + initial) if sep else ()
                if not all(QUOTED.fullmatch(item) for item in values):
                    raise Unsupported('private-text-initial')
                size = int(dim[3]) if dim[3] else max(1, len(values))
                if not len(values) <= size <= 65536 or (const and (dynamic or len(values) != size)):
                    raise Invalid('private-text-size')
                if const:
                    symbols.const_text.add(dim[2])
                symbols.private_text[bank] = dim[2]
                symbols.private[bank] = size
                private.append(PrivateText(dim[2], size, dynamic, at, tuple(v[1:-1] for v in values), const))
                return
            spelling = bank_name(dim[2], pending)
            if (symbols.native and second is None and not const
                    and bank not in SYSTEM_VARIABLES | PRIVATE_RESERVED | HOST_FUNCTIONS
                    and dim[2].casefold().upper() not in SYSTEM_VARIABLES | PRIVATE_RESERVED | HOST_FUNCTIONS):
                tcvar_owners.add(dim[2])
            if second is not None:
                if (dynamic or size * second > 1_000_000 or bank in SYSTEM_VARIABLES | PRIVATE_RESERVED | BUILTINS
                        or dim[2].casefold() in symbols.methods or len(spelling) > 512):
                    raise Invalid('private-matrix')
                symbols.private[bank] = (size, second)
                private.append(PrivateMatrix(spelling, size, False, at, second))
                return
            numbers: list[int] = []
            if sep:
                if (bank in SYSTEM_VARIABLES | PRIVATE_RESERVED | BUILTINS
                        or dim[2].casefold() in symbols.methods or len(spelling) > 512):
                    raise Invalid('private-declaration')
                items = arguments(',' + initial)
                size = size if dim[3] else len(items)
                if not 1 <= len(items) <= size <= 1_000_000 or (const and len(items) != size):
                    raise Invalid('private-size')
                for item in items:
                    number = _static_integer(item, symbols)
                    if number is None:
                        raise Unsupported('private-initial')
                    numbers.append(number)
            symbols.private[bank] = size
            private.append(Private(spelling, size, dynamic, at, tuple(numbers), const))
            if (symbols.native and not dynamic and not const and bank not in SYSTEM_VARIABLES | PRIVATE_RESERVED | HOST_FUNCTIONS
                    and dim[2].casefold().upper() not in SYSTEM_VARIABLES | PRIVATE_RESERVED | HOST_FUNCTIONS):
                price_limits[spelling] = dim[2]
            if const:
                symbols.const_int.add(bank)
            if (size == 1 and not dynamic and bank not in SYSTEM_VARIABLES | BUILTINS
                    and dim[2].casefold().upper() not in SYSTEM_VARIABLES | BUILTINS):
                style_slots.add(dim[2])
            return
        bind_parameter()
        output = TEXT.get(key)
        if method and (key in ('CALL', 'JUMP', 'TRYCALL', 'TRYJUMP', 'RETURN', 'WAIT', 'INPUT', 'INPUTS')
                       or key in ('SAVEDATA', 'LOADDATA', 'QUIT', 'TWAIT') or key in FORM_TRANSFERS or key in CATCH_FLOW
                       or output in ('pause-line', 'default-pause-line')):
            raise Invalid('unsafe-method')
        top = blocks[-1] if blocks else None
        # ff3ce7e evaluates SELECTCASE once even without a normal CASE.
        if (top and top.kind == 'select' and not top.has_case and key != 'CASE'
                and not (symbols.native and key in ('CASEELSE', 'ENDSELECT'))):
            raise Invalid('missing-case')
        if single and key in FLOW:
            raise Invalid('partial-sif')
        if symbols.native and key in ('[IF_DEBUG]', '[ENDIF]'):
            # A preprocessor section cannot split a SIF, an arm, a data list,
            # a declaration or a local jump. Keep a distinct runtime guard.
            if single or arg.strip():
                raise Invalid('debug-boundary')
            if transfer:
                # Defer only standalone, physical root markers to the proof
                # in finish. No synthetic ;#; guard or branch may enter here.
                if (author or method or debug_statement or errors
                        or physical_lines[at.line - 1].removesuffix('\r').strip(' \t') != key
                        or (bool(blocks) if key == '[IF_DEBUG]' else len(blocks) != 1 or top.kind != 'debug')):
                    raise Invalid('debug-boundary')
            if key == '[IF_DEBUG]':
                # A comment-only section in an IF arm emits no operations in
                # either mode. Reject any statement before the closing marker.
                if not author and returns == 'int' and blocks and all(b.kind == 'if' for b in blocks):
                    blocks.append(Block('empty-debug', at))
                    return
                # In a single IF arm only the paired expansion or its exact draft may enter.
                pair_arm = len(blocks) == 1 and top.kind == 'if' and not method and (paired or author)
                if blocks and not pair_arm:
                    if len(blocks) != 1 or top.kind != 'select' or not top.has_case:
                        raise Invalid('debug-boundary')
                    if not (debug_statement or author):
                        # An explicit guard may surround one physical CALL in this
                        # arm. Inspect boundaries only: lower all three lines in
                        # place, preserving spans, argument checks and target binding.
                        i = at.line - 1
                        if (method or i + 2 >= len(physical_lines)
                                or physical_lines[i].removesuffix('\r').strip(' \t') != '[IF_DEBUG]'
                                or physical_lines[i + 2].removesuffix('\r').strip(' \t') != '[ENDIF]'):
                            raise Invalid('debug-boundary')
                        body = physical_lines[i + 1].removesuffix('\r').strip(' \t')
                        if ('[[' in body or ';' in body or not re.match(r'(?ai:CALL)[ \t]+', body)):
                            raise Invalid('debug-boundary')
                blocks.append(Block('debug', at))
                kind = 'debug-if'
            else:
                if not top or top.kind != 'debug':
                    raise Invalid('debug-boundary')
                if author and not errors and len(blocks) == 2 and blocks[0].kind == 'if':
                    # The draft contains guard, test, one line, END and guard close.
                    row = ops[-5:]
                    if (len(row) != 5 or row[0].at != top.at or row[2].kind not in ('text', 'format')
                            or [o.kind for o in row] != ['debug-if', 'if', row[2].kind, 'newline', 'end']
                            or not debug_test(row[1].value) or at.line != top.at.line + 4
                            or [o.at.line - top.at.line for o in row] != [0, 1, 2, 2, 3]):
                        raise Invalid('debug-boundary')
                blocks.pop()
                kind = 'debug-end'
            if not errors:
                ops.append(Op(kind, None, at))
            return
        if symbols.native and key in VALUE_OUTPUT:
            if method and key == 'PRINTVW':
                raise Invalid('unsafe-method')
            if not errors:
                ops.append(Op(VALUE_OUTPUT[key], _print_values(arg, symbols), at))
            return
        if symbols.native and key in DATA_OUTPUT:
            if method or single:
                raise Unsupported('print-data-header')
            target = arg.strip(' \t')
            dest = _write_slot(target, symbols) if target else None
            data_block = _PrintData(DATA_OUTPUT[key], at, dest)
            return
        if symbols.native and (key in FORM_OUTPUT or key in RAW_OUTPUT):
            if not author and (key in RAW_OUTPUT or key in ('DEBUGPRINTFORM', 'DEBUGPRINTFORML')):
                # Unlike PRINT, PRINTPLAIN and debug output lack IS_PRINT and skip leading whitespace.
                # Native rules adopt ff3ce7e's SystemAllowFullSpace default.
                arg = arg.lstrip(' \t\u3000')
                if arg.startswith((';!;', ';#;')):
                    raise Unsupported('print-separator' if key == 'PRINTPLAIN' else 'debug-separator')
                if arg.startswith(';'):
                    arg = ''
            if method and key == 'PRINTFORMKW':
                raise Invalid('unsafe-method')
            if not errors:
                # Raw instructions never evaluate braces, percent fields or escapes.
                if key in RAW_OUTPUT:
                    ops.append(Op(RAW_OUTPUT[key], arg, at))
                else:
                    ops.append(Op(FORM_OUTPUT[key], formatted(arg, symbols, dialogue=not author), at))
            return
        if symbols.native and key in BUTTONS:
            items = arguments(',' + arg)
            if len(items) != 2:
                raise Invalid('button-arity')
            text, actual = items
            try:
                caption = call_value(text, symbols)
            except Unsupported as exc:
                # Keep padding on the button itself. Never discard an expression
                # following the quoted form or retry a rejected value operand.
                if (key != 'PRINTBUTTON' or exc.args != ('string-form',) or not text.startswith('@"')
                        or _quoted_end(text, 0) != len(text)):
                    raise
                caption = formatted(text[2:-1], symbols)
                if (not isinstance(caption, Format) or len(caption.fragments) > 16
                        or not any(isinstance(part, PaddedInteger) for part in caption.fragments)):
                    raise
            else:
                if not is_text(caption):
                    raise Invalid('button-caption')
            value = call_value(actual, symbols)
            if not errors:
                ops.append(Op(BUTTONS[key], Button(caption, value), at))
            return
        if output:
            if 'FORM' in key:
                try:
                    value = formatted(arg, symbols, dialogue=not author,
                                      ordinary=key in ('PRINTFORM', 'PRINTFORML', 'PRINTFORMW'))
                except Unsupported:
                    if output in DEFAULT_OUTPUT or output == 'plain-format':
                        raise Unsupported('unsupported-output')
                    reject('format', at, State.BLOCKED if author else State.LEGACY)
                    return
            else:
                value = arg
            if not errors:
                if output in DEFAULT_OUTPUT or output == 'plain-format':
                    ops.append(Op(output, value, at))
                    return
                ops.append(Op('format' if isinstance(value, Format) else 'text', value, at))
                if output != 'text':
                    ops.append(Op('newline', None, at))
                if output == 'pause-line':
                    ops.append(Op('wait', None, at))
            return

        if symbols.native and (not author or key == 'SET'):
            text_set = _text_assignment(arg if author else line, symbols)
            if text_set:
                bank, indices, operator, rhs = text_set.groups()
                pair = not method and _text_pair(params)
                writer = (not method and params and type(params[0].dest) is SharedTextSlot
                          and (bank == params[0].dest.bank or pair and bank == params[1].dest.bank)
                          and symbols.private.get(bank.upper(), 0) is None
                          and re.fullmatch(r':[0-9]{1,19}', indices))
                # Only one complete live cell, no padding, escapes, callbacks or extra text.
                # SP_SET trims outer literal whitespace; drafts spell this as an expression.
                source = None
                if pair and writer and (operator == "'=" or operator == '=' and not author):
                    pattern = r'(\w+):[0-9]{1,19}'
                    source = re.fullmatch('%' + pattern + '%' if operator == '=' else pattern, rhs.strip(' \t'))
                    if source and source[1] not in (params[0].dest.bank, params[1].dest.bank):
                        raise Invalid('ref-read')
                if writer and (operator == '=' or source):
                    cell = bank + indices
                    target = slot(cell if author else _writer_operand(cell, bank), symbols, string=True)
                else:
                    target = _text_target(bank, indices, symbols)
                if source:
                    cell = source[0].strip('%')
                    value = slot(cell if author else _writer_operand(cell, source[1]), symbols, string=True)
                    kind = 'string-store'
                elif operator == '=':
                    # ERB treats the rest of the physical line as a form (even ';').
                    # Drafts consume one separator; all other spaces are significant.
                    value = formatted(rhs.removeprefix(' ') if author else rhs, symbols, trim=not author)
                    kind = 'text-store'
                else:
                    text = rhs.strip(' \t')
                    # SET array evaluates the RHS before copying only the supplied
                    # cells. Expansion is equivalent only for independent literals
                    # and a fixed, in-bounds private destination (no live indices).
                    if (operator == "'=" and text.startswith('"') and ',' in text
                            and bank.upper() in symbols.private_text and len(target.indices) == 1
                            and type(target.indices[0]) is int and not author):
                        items = arguments(',' + text)
                        if len(items) > 1:
                            start = target.indices[0]
                            size = symbols.private[bank.upper()]
                            if (type(size) is not int or start + len(items) > size
                                    or not all(QUOTED.fullmatch(item) for item in items)):
                                raise Unsupported('text-list')
                            if not errors:
                                for i, item in enumerate(items, start):
                                    dest = SharedTextSlot(target.bank, (i,))
                                    ops.append(Op('string-store', TextStore(dest, Literal(item[1:-1])), at))
                            return
                    try:
                        value = call_value(text, symbols)
                    except Unsupported as exc:
                        if (exc.args != ('string-form',) or operator != "'=" or not text.startswith('@"')
                                or target.indices != (0,) or bank.upper() not in symbols.private_text
                                or symbols.private.get(bank.upper()) != 1):
                            raise
                        value = _padded_assignment(text, symbols)
                        kind = 'text-store'
                    else:
                        if not is_text(value):
                            raise Invalid('expected-string')
                        kind = 'append-text' if operator == '+=' else 'string-store'
                if not errors:
                    ops.append(Op(kind, TextStore(target, value), at))
                return

        arg = arg.strip(' \t')
        exact_target = None
        if symbols.native and key in ('CATCH', 'ENDCATCH'):
            if not top or top.kind != 'try-catch' or arg or top.fallback != (key == 'ENDCATCH'):
                raise Invalid('catch-boundary')
            if key == 'CATCH':
                top.fallback = True
            else:
                blocks.pop()
            if not errors:
                ops.append(Op('catch' if key == 'CATCH' else 'end-catch', None, at))
            return
        catching = symbols.native and key in ('TRYCCALLFORM', 'TRYCJUMPFORM')
        if key in FORM_TRANSFERS or catching:
            fixed = None if author or catching else fixed_target(arg)
            if not fixed:
                if symbols.native and (key in ('CALLFORM', 'TRYCALLFORM') or catching) and arg:
                    try:
                        form, tail = _form_parts(arg, symbols)
                    except Unsupported:
                        form = None
                    if form is not None:
                        kind = 'try-catch-form' if catching else 'try-form'
                        parts = form.fragments
                        if (key == 'CALLFORM' and not tail and len(parts) == 3
                                and isinstance(parts[0], str) and NAME.fullmatch(parts[0])
                                and parts[1] == Slot('SELECTCOM', (0,)) and isinstance(parts[2], str)):
                            kind = 'call-form'
                        elif key == 'TRYCJUMPFORM' or (key == 'CALLFORM' and (not tail or len(parts) > 2)):
                            # Jump success returns through the caller; only a miss enters CATCH.
                            prefix = form.fragments[0]
                            holes = [v for v in form.fragments if not isinstance(v, str)]
                            if (not isinstance(prefix, str) or not NAME.fullmatch(prefix)
                                    or not arg.startswith(prefix) or len(holes) < 2
                                    or not all(isinstance(v, Slot) and stable_index(v) for v in holes)
                                    or not any(map(is_text, holes)) or all(map(is_text, holes))):
                                raise Unsupported('dynamic')
                            kind = 'try-catch-jump-form' if catching else ('call-compound' if tail else 'call-form')
                        elif key == 'CALLFORM' and arg.startswith('%'):
                            # No fixed prefix: the first slot may supply any spelling.
                            if (len(parts) != 2 or not all(isinstance(v, Slot) and stable_index(v) for v in parts)
                                    or not is_text(parts[0]) or is_text(parts[1])):
                                raise Unsupported('dynamic')
                            kind = 'call-compound'
                        elif key == 'CALLFORM':
                            # Preserve the existing single-integer form with arguments.
                            if (len(parts) != 2 or not isinstance(parts[0], str)
                                    or not NAME.fullmatch(parts[0]) or not arg.startswith(parts[0] + '{')
                                    or is_text(parts[1])):
                                raise Unsupported('dynamic')
                            kind = 'call-form'
                        value = form
                        if tail:
                            items = arguments(tail)
                            if kind in ('call-compound', 'try-catch-jump-form'):
                                if not tail.startswith('(') or len(items) != (3 if kind == 'call-compound' else 1):
                                    raise Invalid('arity')
                            elif not 1 <= len(items) <= 256:
                                raise Invalid('arity')
                            value = FormCall(form, tuple(call_value(item, symbols) for item in items))
                            kind += '-args'
                        if catching:
                            blocks.append(Block('try-catch', at))
                        if not errors:
                            ops.append(Op(kind, value, at))
                        return
                reject('dynamic', at, State.LEGACY if arg and not author else State.BLOCKED)
                return
            exact_target, rest = fixed
            key = FORM_TRANSFERS[key]
            arg = exact_target + rest
        anchor = author and symbols.native and key == 'LOCAL_ANCHOR'
        case_edge = author and symbols.native and key in ('CASE_POINT', 'CASE_GOTO')
        if case_edge and method:
            raise Invalid('unsupported-transfer')
        if case_edge or anchor or not author and (key == 'GOTO' or line.startswith('$')):
            if anchor and (method or transfer and not physical_lines[transfer.line - 1].lstrip(' \t').startswith('局部标记')
                           or blocks and not (len(blocks) == 1 and blocks[0].kind == 'do'
                                              or any(b.kind == 'if' for b in blocks))):
                raise Invalid('unsupported-transfer')
            label = anchor or (case_edge and key == 'CASE_POINT') or line.startswith('$')
            target = line[1:] if line.startswith('$') else arg
            if label and symbols.native:
                # LogicalLineParser passes the remainder after '$' to Analyse.
                target = target.lstrip(' \t')
            if method:
                # Only a single native SIF GOTO from and to the empty stack.
                # No unguarded jump, backward edge, second jump or arm crossing.
                if (not symbols.native or blocks or (label and not transfer)
                        or not label and (not single or transfer)):
                    raise Invalid('unsupported-transfer')
            if ((label and single) or not symbols.headers_known
                    or not re.fullmatch(r'[^\W\d]\w*', target, 0 if symbols.native else re.ASCII)
                    or target.upper() in symbols.reserved or target.upper() in symbols.private):
                raise Invalid('unsupported-transfer')
            transfer = transfer or at
            if case_edge:
                op = Op('case-point' if label else 'case-goto', target, at)
            else:
                op = Op('local-label' if label else 'local-goto', target, at)
        elif author and symbols.native and key == 'FORWARD':
            if method or not NUMBER.fullmatch(arg) or len(arg) > 9:
                raise Invalid('unsupported-transfer')
            transfer = transfer or at
            op = Op('forward', int(arg), at)
        elif author and symbols.native and key == 'PLACEHOLDER':
            if (arg or method or params or private or ops or blocks or single or name in SYSTEM
                    or SYSTEM_NUMBER.fullmatch(name)):
                raise Invalid('invalid-placeholder')
            op = Op('placeholder', None, at)
        elif key in ('IF', 'SIF', 'ELSEIF'):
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
                    if symbols.native and not author and '==' in arg and '0' in arg:
                        arg = _decimal_guard(arg, symbols)
                    if key == 'SIF' or author and key == 'IF':
                        cond = price_read(arg, symbols, comparison=True, author=author, private_limits=price_limits)
                    else:
                        cond = expression(arg, symbols, author_condition=author)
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
                if kind == 'select':
                    top.has_case = True
                op = Op('else' if kind == 'if' else 'default', None, at)
        elif key == 'SELECTCASE':
            selection = Block('select', at)
            blocks.append(selection)
            selector = expression(arg, symbols, actual=True)
            selection.text_selector = is_text(selector)
            op = Op('select', selector, at)
        elif key == 'CASE':
            if not top or top.kind != 'select' or top.fallback:
                raise Invalid('branch')
            top.has_case = True
            op = Op('case', case_values(arg, top.text_selector, symbols, author=author), at)
        elif author and key == 'FALLTHROUGH':
            if arg or method or ops or blocks or single or name in SYSTEM or SYSTEM_NUMBER.fullmatch(name):
                raise Invalid('invalid-fallthrough')
            op = Op('fallthrough', 0, at)
        elif key in ('FOR', 'REPEAT'):
            loop = counted(key, arg, symbols)
            if any(b.counter == loop.counter for b in blocks):
                raise Invalid('nested-counter')
            blocks.append(Block(key.lower(), at, counter=loop.counter))
            op = Op(key.lower(), loop, at)
        elif key == 'WHILE' or (key == 'DO' and not arg):
            blocks.append(Block(key.lower(), at))
            op = Op(key.lower(), expression(arg, symbols) if key == 'WHILE' else None, at)
        elif key in LOOP_END:
            if not top or top.kind != LOOP_END[key] or (key != 'LOOP' and arg):
                raise Invalid('loop-boundary')
            blocks.pop()
            op = Op(key.lower(), expression(arg, symbols) if key == 'LOOP' else None, at)
        elif key in ('BREAK', 'CONTINUE') and not arg:
            enclosing = next((b for b in reversed(blocks) if b.kind in LOOPS), None)
            if not enclosing:
                raise Invalid('outside-loop')
            # Even BREAK advances a counted loop. Keep the nearest loop kind explicit.
            op = Op(key.lower(), enclosing.kind, at)
        elif key in ('SETCOLOR', 'FONTSTYLE') and arg.removesuffix(':0') in style_slots:
            # Only an exact declaration spelling, optionally followed by literal index zero.
            op = Op('foreground' if key == 'SETCOLOR' else 'font-style', slot(arg, symbols), at)
        elif key in ('SETCOLOR', 'SETBGCOLOR'):
            value = symbols.constant(arg) if symbols.native else None
            if value is not None:
                value = color(str(value), native=True)
            elif symbols.native and ('(' in arg or re.fullmatch(r'[^\W\d]\w*(?::\w+)*', arg)
                                     or key == 'SETCOLOR' and '?' in arg):
                value = expression(arg, symbols)
                if not (isinstance(value, (Builtin, StyleRead, Method, Slot)) or
                        key == 'SETCOLOR' and not method and type(value) is Choice
                        and _foreground_choice(value, symbols)):
                    raise Unsupported('color-value')
            else:
                value = color(arg, native=symbols.native, background=key == 'SETBGCOLOR')
            op = Op('foreground' if key == 'SETCOLOR' else 'background', value, at)
        elif key == 'FONTSTYLE' or (key == 'FONTREGULAR' and not arg):
            # Replacement uses just the low four bits. Negative constants warn;
            # do not fold arbitrary expressions or erase their effects.
            mask = arg or '0'
            if not NUMBER.fullmatch(mask) or int(mask) >= 2**63:
                raise Unsupported('font-style')
            op = Op('font-style', int(mask) & 15, at)
        elif key in ('FONTBOLD', 'FONTITALIC') and not arg:
            # These modify the current style, which may come from a caller.
            op = Op('add-bold' if key == 'FONTBOLD' else 'add-italic', None, at)
        elif symbols.native and key == 'REDRAW':
            op = Op('redraw', expression(arg, symbols), at)
        elif symbols.native and key == 'SKIPDISP':
            op = Op('skip-display', expression(arg, symbols), at)
        elif key == 'CLEARLINE':
            op = Op('clear-lines', expression(arg, symbols), at)
        elif key == 'DRAWLINE' and not arg:
            op = Op('separator-line', None, at)
        elif key == 'DRAWLINEFORM':
            # A custom bar includes its newline. Its width remains a host decision.
            if (not arg or not arg.isprintable() or not line.endswith(arg)
                    or any(c in arg for c in ';\\%{}')):
                raise Unsupported('bar-pattern')
            op = Op('custom-bar', formatted(arg, symbols), at)
        elif key == 'SAVEDATA':
            number, comma, text = arg.partition(',')
            number, text = number.rstrip(' \t'), text.lstrip(' \t')
            # ff3ce7e reads 00..09 as decimal. Keep the same ten literal slots and
            # a single quoted note; never decode a newline or evaluate a title term.
            if not comma or not re.fullmatch('0?[0-9]' if symbols.native else '[0-9]', number):
                raise Invalid('save-operands')
            if QUOTED.fullmatch(text):
                note = text[1:-1]
            elif symbols.native and re.fullmatch(r'"(?:[^"\\\r\n]|\\["\\sSt])*"', text):
                note = _unquote(text)
            else:
                raise Invalid('save-operands')
            op = Op('save', (int(number), note), at)
        elif key == 'LOADDATA':
            if not re.fullmatch('[0-9]', arg):
                raise Invalid('load-slot')
            op = Op('load', int(arg), at)
        elif key in ('INPUT', 'INPUTS') and not arg:
            # WaitInput without a default, not ReadAnyKey or an eager RESULT store.
            op = Op('input-int' if key == 'INPUT' else 'input-text', None, at)
        elif symbols.native and key == 'TIMES':
            fields = arguments(',' + arg)
            if len(fields) != 2:
                raise Invalid('arity')
            target, factor = fields
            # Leave conversion and rounding to the host, including trailing zeros.
            if not re.fullmatch(r'-?(?:0|[1-9][0-9]{0,14})\.[0-9]{1,15}', factor):
                raise Unsupported('times-factor')
            op = Op('times', (_write_slot(target, symbols), factor), at)
        elif symbols.native and key == 'POWER':
            fields = arguments(',' + arg)
            if len(fields) != 3:
                raise Invalid('arity')
            dest = _write_slot(fields[0], symbols)
            op = Op('power', (dest, expression(fields[1], symbols), expression(fields[2], symbols)), at)
        elif symbols.native and token in ('GETFONT', 'GETSTYLE', 'GETDEFCOLOR'):
            # METHOD_Instruction reads the live display term before writing cell zero.
            if arg:
                raise Invalid('arity')
            bank = 'RESULTS' if key == 'GETFONT' else 'RESULT'
            if (not symbols.headers_known or key not in symbols.builtins or key.casefold() in symbols.methods
                    or any(k in symbols.reserved or k in symbols.private or k in symbols.shared for k in (key, bank))):
                raise Unsupported('builtin-shadow')
            dest = Slot(bank, (0,))
            value = StyleRead(key) if key == 'GETSTYLE' else _builtin(key, (), symbols)
            if key == 'GETFONT':
                op = Op('string-store', TextStore(dest, value), at)
            else:
                op = Op('store', Store(dest, value), at)
        elif symbols.native and key in ('GETBIT', 'GETCOLOR'):
            # METHOD_Instruction evaluates the projected method, then writes RESULT:0.
            if (not symbols.headers_known or key not in symbols.builtins
                    or any(k in symbols.reserved or k in symbols.private for k in (key, 'RESULT'))):
                raise Unsupported('builtin-shadow')
            if key == 'GETCOLOR':
                if arg:
                    raise Invalid('arity')
                value = StyleRead(key)
            else:
                fields = arguments(',' + arg)
                if len(fields) != 2:
                    raise Invalid('arity')
                args = expression(fields[0], symbols), _bit_position(fields[1], symbols)
                value = _builtin(key, args, symbols)
            op = Op('store', Store(Slot('RESULT', (0,)), value), at)
        elif key in ('SETBIT', 'CLEARBIT', 'INVERTBIT'):
            target, *fields = arguments(',' + arg)
            dest = _write_slot(target, symbols)
            if not fields:
                raise Unsupported('bit-position')
            # Read and write the destination for EACH bit, in order, even for duplicates.
            op = Op(key.lower(), BitWrite(dest, tuple(_bit_position(v, symbols) for v in fields)), at)
        elif key == 'RESETBGCOLOR' and not arg:
            op = Op('reset-background', None, at)
        elif symbols.native and key == 'BEGIN':
            # STR consumes the entire remaining line, including semicolons.
            # Never reinterpret a stripped comment, rename or expression as a scene.
            if method:
                raise Invalid('unsafe-method')
            original = physical_lines[at.line - 1].removesuffix('\r').lstrip(' \t')
            if (arg not in BEGIN_ENTRIES or not author and not re.fullmatch(
                    r'BEGIN[ \t]+' + arg, original)):
                raise Unsupported('begin-scene')
            op = Op('begin', arg, at)
        elif symbols.native and key == 'QUIT' and not arg:
            op = Op('quit', None, at)
        elif symbols.native and key in ('GETTIME', 'RESET_STAIN', 'CVARSET', 'TINPUT'):
            if (not symbols.headers_known or symbols.macro_names is None or key in symbols.reserved
                    or key in symbols.macro_names or key in symbols.private or not author and token != key):
                raise Unsupported('command-shadow')
            if key == 'GETTIME':
                if arg:
                    raise Invalid('arity')
                # A single host clock sample writes both RESULT and RESULTS.
                op = Op('get-time', None, at)
            elif key == 'RESET_STAIN':
                if (arg not in ARRAYS or arg in symbols.reserved or arg in symbols.private
                        or arg in symbols.macro_names or arg in symbols.shared):
                    raise Unsupported('stain-actor')
                op = Op('reset-stain', slot(arg, symbols), at)
            elif key == 'CVARSET':
                fields = arguments(',' + arg)
                if (len(fields) != 3 or fields[0] not in CHAR_ARRAYS or symbols.system_no_target is not False
                        or any(k in symbols.reserved or k in symbols.private or k in symbols.shared
                               or k in symbols.macro_names for k in (fields[0], 'TARGET', 'GETNUM'))
                        or not NUMBER.fullmatch(fields[2]) or int(fields[2]) > 255):
                    raise Unsupported('character-column')
                dest = _write_slot(fields[0], symbols)
                column = expression(fields[1], symbols)
                if not (isinstance(column, GetNum) and column.bank == dest.bank and isinstance(column.key, Literal)):
                    raise Unsupported('character-column')
                # Keep TARGET:0 and the live lookup; the host checks the index after testing CHARANUM.
                op = Op('character-column', (dest, column, int(fields[2])), at)
            else:
                if method:
                    raise Invalid('unsafe-method')
                fields = arguments(',' + arg)
                if len(fields) != 3 or any(not NUMBER.fullmatch(s) or int(s) > cap
                                           for s, cap in zip(fields, (0xffffff, 255, 255))):
                    raise Unsupported('timed-input')
                op = Op('timed-input', tuple(map(int, fields)), at)
        elif symbols.native and key == 'TWAIT':
            fields = arguments(',' + arg)
            if (len(fields) != 2 or not NUMBER.fullmatch(fields[0]) or int(fields[0]) > 2147483647
                    or fields[1] not in ('0', '1')):
                raise Invalid('timed-wait')
            op = Op('timed-wait', (int(fields[0]), int(fields[1])), at)
        elif key == 'WAIT' and not arg:
            op = Op('wait', None, at)
        elif key == 'RESETCOLOR' and not arg:
            op = Op('reset-foreground', None, at)
        elif symbols.native and key == 'THROW':
            op = Op('throw', formatted(arg, symbols) if arg else '', at)
        elif symbols.native and key in ('SETFONT', 'PRINTS', 'PRINTSL', 'PRINTSW'):
            if method and key == 'PRINTSW':
                raise Invalid('unsafe-method')
            # SETFONT alone resets the configured font via an empty string.
            operand = Literal('') if key == 'SETFONT' and not arg.strip(' \t') else call_value(arg, symbols)
            if not is_text(operand):
                raise Invalid('expected-string')
            kind = {'SETFONT': 'set-font', 'PRINTS': 'print-string', 'PRINTSL': 'print-string-line',
                    'PRINTSW': 'print-string-wait'}[key]
            op = Op(kind, operand, at)
        elif symbols.native and key == 'SWAP':
            items = arguments(',' + arg)
            if len(items) != 2:
                raise Invalid('swap-arity')
            # Resolve both cells before either is written, just as SP_SWAPVAR does.
            cells = []
            for item in items:
                bank = item.partition(':')[0]
                shared = symbols.shared.get(bank)
                if not symbols.headers_known or not shared and bank.upper() in symbols.reserved:
                    raise Unsupported('swap-target')
                text = shared.kind == 'str' if shared else bank.upper() in TEXT_BANKS or bank.upper() in symbols.private_text
                cells.append(_write_slot(item, symbols, string=text))
            if is_text(cells[0]) != is_text(cells[1]):
                raise Invalid('swap-type')
            op = Op('swap-text' if is_text(cells[0]) else 'swap-int', tuple(cells), at)
        elif symbols.native and key == 'REPLACE':
            # The projected METHOD writes RESULTS:0, never a caller-selected destination.
            if (not symbols.headers_known or key not in symbols.builtins or key.casefold() in symbols.methods
                    or any(k in symbols.reserved or k in symbols.private for k in (key, 'RESULTS'))):
                raise Unsupported('builtin-shadow')
            items = arguments(',' + arg)
            if len(items) != 3:
                raise Invalid('arity')
            args = tuple(call_value(item, symbols) for item in items)
            op = Op('replace-result', _builtin(key, args, symbols), at)
        elif symbols.native and key == 'SPLIT':
            items = arguments(',' + arg)
            if len(items) not in (3, 4):
                raise Invalid('split-arity')
            text, delimiter = (call_value(item, symbols) for item in items[:2])
            dest, kind = _array(items[2], symbols, write=True)
            if kind != 'str' or not is_text(text) or not is_text(delimiter):
                raise Invalid('split-type')
            count = _write_slot(items[3], symbols) if len(items) == 4 else None
            op = Op('split-text', SplitText(text, delimiter, dest, count), at)
        elif symbols.native and key == 'ARRAYCOPY':
            items = arguments(',' + arg)
            if len(items) != 2 or not all(QUOTED.fullmatch(item) for item in items):
                raise Unsupported('copy-array')
            source, kind = _array(items[0][1:-1], symbols)
            dest, other = _array(items[1][1:-1], symbols, write=True)
            if kind != other:
                raise Invalid('copy-type')
            src = symbols.shared.get(source)
            dst = symbols.shared.get(dest)
            if ((src and src.second) or (dst and dst.second)) and (
                    not src or not dst or (src.size, src.second) != (dst.size, dst.second)):
                raise Invalid('copy-shape')
            op = Op('copy-array', CopyArray(source, dest), at)
        elif symbols.native and key == 'CALLFORMF':
            op = Op('call-form-method', _form_method(arg, symbols), at)
        elif symbols.native and key == 'ARRAYREMOVE':
            items = arguments(',' + arg)
            if len(items) != 3:
                raise Invalid('remove-arity')
            if ref_helper() and items[0] == params[0].dest.bank:
                bank = items[0]
            else:
                bank, _ = _writable_vector(items[0], symbols)
            start, count = (expression(v, symbols) for v in items[1:])
            op = Op('remove-array', RemoveArray(bank, start, count), at)
        elif symbols.native and key == 'CALLF':
            # SP_CALLF takes a literal name with no tail, a comma list, or parentheses.
            # Validate the comma boundary before using the ordinary method expression:
            # an unmatched ')' may not close our synthetic argument list.
            if not author and (head := NAME.match(arg)):
                tail = arg[head.end():].lstrip(' \t')
                if not tail or tail.startswith(','):
                    # Keep separators intact: ReduceArguments checks EOL before
                    # parsing a term, so 7, supplies one argument but 7,, supplies two.
                    items = arguments(tail, holes=True, allow_trailing=True)
                    arg = head[0] + '(' + ','.join(items) + ')'
            if not re.fullmatch(r'[^\W\d]\w*[ \t]*\(.*\)', arg):
                raise Unsupported('call-method')
            value = expression(arg, symbols, actual=True, callf=not author)
            if not isinstance(value, Method):
                raise Invalid('call-method')
            op = Op('call-method', value, at)
        elif symbols.native and (key == 'VARSET' or author and key == 'CLEAR_TEXT') and arg in ('LOCALS', 'ARGS'):
            if arg in symbols.reserved or not symbols.headers_known:
                raise Unsupported('fill-target')
            op = Op('clear-text', arg, at)
        elif (symbols.native and (key == 'VARSET' or author and key == 'CLEAR_ARRAY')
              and (arg in symbols.shared or arg.upper() in symbols.private)):
            dest, _ = _array(arg, symbols, write=True)
            op = Op('clear-array', dest, at)
        elif symbols.native and key == 'VARSET' and arg in TEXT_BANKS - {'CSTR'}:
            # SP_VAR_SET supplies an empty string for a bare string vector.
            bank, kind = _writable_vector(arg, symbols)
            if kind != 'str':
                raise Invalid('fill-type')
            op = Op('fill', Fill(bank, Literal('')), at)
        elif symbols.native and key == 'VARSET' and arg.partition(',')[0].count(':') >= 2:
            op = Op('fill-row', _row_fill(arg, symbols), at)
        elif symbols.native and key == 'VARSET' and ',' in arg:
            items = arguments(',' + arg)
            if len(items) != 2:
                raise Unsupported('fill-range')
            bank, kind = _writable_vector(items[0], symbols)
            rhs = call_value(items[1], symbols)
            if is_text(rhs) != (kind == 'str'):
                raise Invalid('fill-type')
            op = Op('fill', Fill(bank, rhs), at)
        elif key == 'VARSET':
            bank, sep, rhs = arg.partition(',')
            bank = bank_name(bank.strip(' \t'), symbols.private_parameters)
            if bank.upper() in symbols.const_int:
                raise Invalid('const-write')
            if bank.upper() in symbols.private_text or (bank not in ARRAYS and bank.upper() not in symbols.private):
                raise Unsupported('fill-target')
            op = Op('fill', Fill(bank, expression(rhs, symbols) if sep else 0), at)
        elif symbols.native and key == 'RESTART':
            kind = ('restart-method' if returns == 'int' else
                    'restart-text-method' if returns == 'str' else 'restart-procedure')
            # SELECT evaluates its selector on entry; an active arm holds no
            # loop counter or catch state. Keep the integer method gate intact.
            if SYSTEM_NUMBER.fullmatch(name) and (
                    method or returns is not None or params or not blocks or any(b.kind != 'if' for b in blocks)):
                raise Invalid('restart-context')
            if (arg.strip() or (transfer and method)
                    or any(b.kind != 'if' and not (returns != 'int' and b.kind == 'select' and b.has_case)
                           for b in blocks)
                    or author and token != RESTART_WORDS[kind]
                    or returns != 'int' and (not name or name in SYSTEM
                                             or any(isinstance(d, PrivateRef) for d in private))):
                raise Invalid('restart-context')
            op = Op(kind, None, at)
        elif key == 'RETURNF':
            if not method:
                raise Invalid('not-method')
            if symbols.native and not arg:
                arg = '""' if returns == 'str' else '0'
            if returns == 'str':
                result = call_value(arg, symbols)
                if not is_text(result):
                    raise Invalid('return-type')
                op = Op('return-text-method', result, at)
            else:
                # Accept the host's 24-bit hex literals in color-returning methods.
                result = (int(arg, 16) if symbols.native and re.fullmatch(r'0[xX][0-9a-fA-F]{1,6}', arg)
                          else expression(arg, symbols, return_root=True))
                op = Op('return-method', result, at)
        elif key in ('RETURN', 'CALL', 'JUMP') or (
                (author or exact_target or symbols.native) and key in ('TRYCALL', 'TRYJUMP')):
            try:
                if key == 'RETURN':
                    if not arg or integer_literal(arg):
                        op = Op('return', int(arg or '0'), at)
                    elif symbols.native and ',' in arg and len(items := arguments(',' + arg)) > 1:
                        # Keep a single instruction: all values precede any RESULT writes.
                        if len(items) > 256:
                            raise Invalid('arity')
                        values = tuple(expression(item, symbols) for item in items)
                        if any(calls(values)):
                            raise Unsupported('return-method-argument')
                        op = Op('return-values', values, at)
                    else:
                        op = Op('return', expression(arg, symbols), at)
                else:
                    match = (_PROCEDURE_NAME if symbols.native else NAME).match(arg)
                    if not match:
                        raise Invalid('call-name')
                    direct = symbols.native and not author and key == 'CALL' and exact_target is None
                    parse_actual = _direct_call_value if direct else call_value
                    tail = arg[match.end():]
                    items = _source_arguments(tail) if direct else arguments(tail, holes=symbols.native)
                    first_form = symbols.native and key in ('CALL', 'TRYCALL') and exact_target is None
                    args = tuple(expression(item, symbols, actual=True, call_head=True)
                                 if first_form and not i and item.startswith('@"') and '{' in item
                                 else parse_actual(item, symbols) if item else None
                                 for i, item in enumerate(items))
                    if key == 'TRYCALL' and args and isinstance(args[0], Format):
                        # Static TRY only. Keep the package's exact, mandatory target;
                        # never synthesize a no-op or a dynamic lookup for a miss.
                        parts = args[0].fragments
                        if (not any(isinstance(p, PaddedInteger) for p in parts)
                                or any(isinstance(p, Slot) and p.bank == 'ITEMPRICE' for p in parts)
                                or any(calls(args[1:]))):
                            raise Unsupported('string-form')
                    if (symbols.native and key == 'CALL' and exact_target is None and args
                            and type(args[0]) in (Slot, SharedTextSlot) and args[0].bank.upper() in symbols.private
                            and NAME.fullmatch(items[0])):
                        if (len(args) == 2 and all(type(a) is SharedTextSlot for a in args)
                                and NAME.fullmatch(items[1]) and args[1].bank.upper() in symbols.private):
                            args = BareTextPair(args)
                        else:
                            args = BareFirst(args)  # Retain spelling evidence until the target is known.
                    if not author and key in ('TRYCALL', 'TRYJUMP'):
                        # As for a constant TRYFORM, require an exact closed
                        # package target. Missing targets are not no-ops here.
                        exact_target = match[0]
                    op = Op(key.lower(), Call(match[0].casefold(), args), at, exact_target)
            except Unsupported as exc:
                reject('operands-' + str(exc), at, State.BLOCKED if author or key.endswith('JUMP') else State.LEGACY)
                return
        elif not author and line.startswith(('#', '[')):
            reject('directive', at, State.LEGACY)
            return
        elif (symbols.native and (not author or key == 'SET') and '|=' in line
              and (mask := _OR_UPDATE.fullmatch(arg if author else line))):
            dest = _write_slot(mask[1], symbols, update='|=')
            rhs = expression(mask[2], symbols)
            if len(dest.indices) == 2:
                dest = _character_cell(dest)
            elif len(dest.indices) != 1 or isinstance(dest.indices[0], KeywordIndex):
                raise Unsupported('update-index')
            # SET can resolve a live axis again after the RHS. Bind it once only
            # when the RHS cannot change it. Preserve STAIN's existing contract.
            if dest.bank != 'STAIN' and not all(type(i) is int for i in dest.indices) and not stable_index(rhs):
                raise Unsupported('update-index')
            op = Op('character-update', Store(dest, rhs, '|='), at)
        else:
            statement_text = arg if author else line
            if (symbols.native and (not author or key == 'SET') and '(' in statement_text
                    and statement_text.partition(':')[0] in symbols.shared
                    and (indexed := _INDEXED_STORE.fullmatch(statement_text))
                    and indexed[3].partition('(')[0].casefold() in symbols.methods):
                store = _indexed_store(indexed, symbols)
                if not errors:
                    ops.append(Op('indexed-store', store, at))
                return
            assign = ASSIGN.fullmatch(statement_text)
            if not assign and symbols.native:
                assign = _MASK_UPDATE.fullmatch(statement_text)
            if (not assign and symbols.native and (not author or key == 'SET')
                    and (tcvar := _TCVAR_STORE.fullmatch(statement_text))):
                store = _tcvar_store(tcvar, symbols)
                if not errors:
                    ops.append(Op('store', store, at))
                return
            step = STEP.fullmatch(statement_text)
            if (not assign and not step) or (author and key != 'SET'):
                raise Invalid(classify(line))
            if (ref_helper() and (step or assign)[1] in (params[2].dest.bank, params[2].dest.render())
                    # SP_SET folds both literal forms to AddConst(-1). The REF body
                    # gate still requires the immediately preceding single removal.
                    and (step and step[2] == '--' or assign and assign[2] == '-=' and assign[3].strip() == '1'
                         or not author and assign and (assign[2], assign[3].strip(' \t')) in (('+=', '-1'), ('-=', '(1)')))):
                dest, operator, rhs = params[2].dest, '-=', 1
            elif (not method and params and params[0].default is None
                  and symbols.private.get(params[0].dest.bank.upper(), 0) is None
                  and (step or assign)[1].partition(':')[0] == params[0].dest.bank):
                # No general REF lvalue capability. finish seals the entire writer body.
                target = (step or assign)[1]
                vector = params[0].dest.bank
                dest = slot(target if author else _writer_operand(target, vector), symbols)
                if step:
                    operator, rhs = step[2][0] + '=', 1
                else:
                    source = assign[3] if author else _writer_operand(assign[3].strip(' \t'), vector)
                    operator, rhs = assign[2], expression(source, symbols)
            elif step:
                dest, operator, rhs = _write_slot(step[1], symbols), step[2][0] + '=', 1
            elif assign:
                target, operator, source = assign.groups()
                if symbols.native and not author and operator == '=':
                    target = _digit_cell(target, symbols)
                    source = _digit_cell(source, symbols)
                dest = _write_slot(target, symbols, update=operator, tcvar_owners=tcvar_owners)
                if operator == '+=' and dest == Slot('MONEY', (0,)):
                    rhs = price_read(source, symbols, comparison=False)
                else:
                    rhs = expression(source, symbols)
            else:
                raise Invalid('assignment')
            kind = 'store'
            if symbols.native and operator in ('|=', '&=', '^='):
                if dest.bank != 'STAIN' or operator == '|=':
                    raise Unsupported('character-mask')
                dest = _character_cell(dest)
                kind = 'character-update'
            elif symbols.native and dest.bank == 'EXP' and operator in ('+=', '-=') and not stable_index(dest):
                # Bind the target once, including method axes even for an AddConst RHS.
                dest = _character_cell(dest)
                kind = 'character-update'
            elif operator != '=' and any(isinstance(i, (str, Index, KeywordIndex)) for i in dest.indices):
                # ff3ce7e ArgumentBuilder:1001-1020. AddConst evaluates indices
                # once; a binary update can read them again after the RHS.
                add_const = operator in ('+=', '-=') and isinstance(rhs, int) and rhs >= 0
                if not add_const and not (symbols.native and stable_index(dest) and stable_index(rhs)):
                    if not symbols.native or dest.bank not in ('SOURCE', 'BASE', 'CFLAG', 'EXP') or operator not in ('+=', '-='):
                        raise Unsupported('update-index')
                    dest = _character_cell(dest)
                    if not all(type(i) is int for i in dest.indices):
                        kind = 'character-update'
            op = Op(kind, Store(dest, rhs, operator), at)
        if not errors:
            ops.append(op)

    # EraStreamReader.ReadEnabledLine appends the raw physical line plus
    # one space, even for blank lines and the final line. Strip only the
    # command indentation after joining, never the print argument.
    joined: list[str] = []
    opening: Span | None = None
    physical_lines = text.split('\n')
    elide_through = 0
    marked_debug: Block | None = None
    for number, physical in enumerate(physical_lines, 1):
        stop = offset + len(physical.encode('utf-8'))
        at = Span(number, offset, stop - int(physical.endswith('\r')))
        offset = stop + 1
        raw_line = physical.removesuffix('\r')
        line = raw_line.lstrip(' \t')
        if '\r' in line or '\x00' in line:
            reject('control', at)
            continue
        if number <= elide_through or not line and opening is None:
            continue
        # ff3ce7e EraStreamReader.ReadEnabledLine and LexicalAnalyzer.SkipWhiteSpace:
        # ;#; enables exactly this physical line in debug, not the lines until ENDIF.
        # Guard a whole tree only when every executable line has that same prefix.
        # Keep the original Span and use the normal IF/CASE stack, including ELSEIF.
        if marked_debug is not None:
            if line.startswith(';') and not line.startswith((';!;', ';#;')) and '[[' not in line:
                continue
            if not line.startswith(';#;'):
                reject('conditional-comment', at)
                marked_debug = None  # Still process a possible new function header.
        if symbols.native and not author and not skip:
            # A three-line, single-print macro guard is not an IF_DEBUG guard.
            # Preserve physical offsets and never erase a label, join or nested arm.
            if (opening is None and name and not (blocks or data_block or single or transfer)
                    and line.startswith('[IF ') and number + 2 <= len(physical_lines)
                    and symbols.headers_known and symbols.macro_names is not None
                    and (guard := re.fullmatch(r'\[IF +([A-Z][A-Z0-9_]*)\][ \t]*', line))
                    and guard[1] not in symbols.macro_names
                    and physical_lines[number + 1].removesuffix('\r').strip(' \t') == '[ENDIF]'):
                body = physical_lines[number].removesuffix('\r').lstrip(' \t')
                if body.startswith('PRINTFORML ') and '[[' not in body and '\r' not in body and '\x00' not in body:
                    elide_through = number + 2
                    continue
            if opening is not None:
                if line.startswith('@') and not line.startswith('@"'):
                    reject('join-boundary', opening)
                    opening = None
                    joined.clear()
                elif line.rstrip(' \t') == '}':
                    at = Span(opening.line, opening.start, at.stop)
                    opening = None
                    line = ''.join(joined).lstrip(' \t')
                    joined.clear()
                    # Require both axes in source (before implicit TARGET insertion).
                    # Reuse statement() below, then check the single lowered store.
                    if (not re.match(r'(?:SIF|PRINTFORML|CALLF?)[ \t]', line, re.ASCII | re.I)
                            and not (line.startswith('CFLAG:') and not data_block
                                     and not any(c in line for c in ';[]{}"\\')
                                     and (store := ASSIGN.fullmatch(line)) and store[2] in ('=', '+=', '-=')
                                     and '(' in store[1]
                                     and re.fullmatch(r'CFLAG(?::(?:\w+|' + _PAREN + r')){2}', store[1]))):
                        reject('unsupported-join', at)
                        continue
                    # Only complete parenthesized calls; pass the joined line
                    # through the same argument parser as a physical statement.
                    joined_call = line[:4].upper() == 'CALL'
                    if ((line[:3].upper() == 'SIF' or joined_call) and ';' in line
                            or joined_call and ('\\' in line or not re.fullmatch(
                                r'(?ai:CALLF?)[ \t]+[^\W\d]\w*[ \t]*\(.*\)[ \t]*', line))):
                        reject('join-boundary', at)
                        continue
                else:
                    if line.startswith(('}', '[', '#', '$')) or line.rstrip(' \t') == '{' or '[[' in line:
                        reject('join-boundary', at)
                    joined.append(raw_line + ' ')
                    continue
            elif line.rstrip(' \t') == '{':
                opening = at
                continue
        # Only SIF itself is conditional on debug mode. The next physical statement
        # remains present in both modes; never consume a second line as a comment.
        if symbols.native and marked_debug is None and (line.startswith('调试单若') if author else line.startswith(';#;')):
            guard = re.fullmatch(r'调试单若[ \t]+(.+)' if author else r';#;[ \t]*(?ai:SIF)[ \t]+([^;]+)', line)
            if guard:
                pure_body = False
                if (not name or single or skip or transfer or data_block or opening or not symbols.headers_known
                        or any(b.kind != 'if' and not (b.kind == 'select' and b.has_case) for b in blocks)):
                    reject('debug-sif-boundary', at)
                    continue
                bind_parameter()
                try:
                    cond = expression(guard[1].strip(' \t'), symbols)
                    if not debug_test(cond):
                        raise Invalid('debug-sif-condition')
                    if not errors:
                        ops.append(Op('debug-sif', cond, at))
                        single = at
                except (Invalid, Unsupported) as exc:
                    reject(str(exc), at)
                continue
        if not author:
            # SkipWhiteSpace at the command head is not part of the raw argument.
            if (symbols.native and name and not skip and not data_block and at.line == number
                    and line.startswith((';#;', ';!;'))):
                body = line[3:].lstrip(' \t')
                word = re.split(r'[ \t]', body, maxsplit=1)[0]
                head = word.upper() if word.isascii() else ''
                printing = head in TEXT or head in FORM_OUTPUT or head in RAW_OUTPUT or head in VALUE_OUTPUT
                branch = head in ('IF', 'SIF', 'ELSEIF', 'ELSE', 'ENDIF', 'SELECTCASE', 'CASE', 'CASEELSE', 'ENDSELECT')
                action = (printing or branch or head in ('CALL', 'CALLF', 'RETURN', 'RETURNF')
                          or ASSIGN.fullmatch(body) or STEP.fullmatch(body))
                if line.startswith(';!;'):
                    # Always enabled. Numeric branch keys still need the normal rename proof.
                    if (action or head == 'GOTO') and (branch or '[[' not in body):
                        line = body
                elif marked_debug is not None or head in ('IF', 'SELECTCASE') and not method:
                    if (not action or '[[' in body or len(blocks) >= 255 and head in ('IF', 'SELECTCASE', 'SIF')):
                        reject('conditional-comment', at)
                        continue
                    if marked_debug is None:
                        try:
                            statement('[IF_DEBUG]', at, debug_statement=True)
                        except (Invalid, Unsupported) as exc:
                            reject(str(exc), at)
                            continue
                        marked_debug = blocks[-1]
                    line = body
                elif (single and not method and not transfer and ops
                      # The pending test already requires an IF or an active CASE.
                      and (not blocks or len(blocks) == 1 and head == 'PRINTFORML')
                      and ops[-1].kind == 'debug-sif' and single.line + 1 == number
                      and head in ('PRINT', 'PRINTL', 'PRINTFORM', 'PRINTFORML') and '[[' not in body):
                    # Both physical lines disappear outside debug. Nest the already
                    # checked test inside the runtime guard, including any newline.
                    # An unmarked SIF must never be paired with a debug-only body.
                    test = ops.pop()
                    single = None
                    try:
                        statement('[IF_DEBUG]', test.at, debug_statement=True, paired=True)
                        ops.append(Op('if', test.value, test.at))
                        try:
                            statement(body, at)
                        finally:
                            if not errors:
                                ops.append(Op('end', None, test.at))
                            statement('[ENDIF]', at)
                    except (Invalid, Unsupported) as exc:
                        reject(str(exc), at)
                    continue
                elif not single and not transfer and '[[' not in body and (printing or head == 'CALLF' and ';' not in body):
                    pure_body = False
                    try:
                        statement('[IF_DEBUG]', at, debug_statement=True)
                        try:
                            statement(body if printing else body.rstrip(' \t'), at)
                        finally:
                            statement('[ENDIF]', at)
                    except (Invalid, Unsupported) as exc:
                        reject(str(exc), at)
                    continue
            # Analyse skips ;!; between tokens. Never glue operators or digits,
            # consume a command separator, or rewrite a string, form or debug tail.
            if (symbols.native and name and not skip and not data_block and at.line == number
                    and ';!;' in line and re.match(r'(?ai:IF|SIF|ELSEIF|SELECTCASE|CASE)[ \t]', line)
                    and not any(c in line for c in ('"', '\\', '[', ']', ';#;'))):
                spaced = line.replace(';!;', ' ')
                if ';' not in spaced:
                    line = spaced
            # The candidate preserves everything after the first raw PRINT separator.
            if '[[' in line:
                # ReadEnabledLine drops a complete comment before SKIP or DATA
                # handling. A later marker cannot reopen a discarded physical line.
                if (symbols.native and line.startswith(';')
                        and not line.startswith((';!;', ';#;', ';[[', ';![[', ';#[['))):
                    continue
                line = resolve_conditional_renames(line, symbols)
                if '[[' in line or ']]' in line:
                    reject('rename', at)
                    continue
            # DRAWLINEFORM consumes the rest of the physical line as a format too.
            command = re.split(r'[ \t]', line, maxsplit=1)[0].upper()
            text_set = _text_assignment(line, symbols) if symbols.native else None
            if (command not in TEXT and command != 'DRAWLINEFORM'
                    and not (symbols.native and (command == 'THROW' or command in RAW_OUTPUT or command in FORM_OUTPUT or command in VALUE_OUTPUT))
                    and not (data_block and command in ('DATA', 'DATAFORM'))
                    and not (text_set and text_set[3] == '=')):
                if ';' in command and command.partition(';')[0] in PRINT_SEPARATORS:
                    reject('print-separator', at)
                    continue
                if ';!;' in line or ';#;' in line:
                    reject('conditional-comment', at)
                    continue
                # The host consumes one command separator before lexing comments.
                # A space before ';' has already served as that separator.
                if (command.startswith(('INPUT;', 'INPUTS;', 'FONTSTYLE;', 'RETURN;', 'SAVEDATA;', 'LOADDATA;'))
                        or symbols.native and command.startswith(('CASEELSE;', 'ENDSELECT;', 'QUIT;', 'TWAIT;',
                                                                  'GETTIME;', 'CVARSET;', 'RESET_STAIN;', 'TINPUT;'))):
                    line = line.replace(';', ' ', 1)
                line = strip_comment(line).rstrip(' \t')
            marker = line if line.startswith('[') else ''
            if marker == '[SKIPSTART]':
                if any(block.kind in ('debug', 'empty-debug') for block in blocks):
                    reject('debug-boundary', at)
                pure_body = False
                if skip:
                    reject('nested-skip', at)
                skip = at
                continue
            if marker == '[SKIPEND]':
                if not skip:
                    reject('unexpected-skip', at)
                skip = None
                continue
            # ErbLoader evaluates disabled regions before ParseLabelLine. Inert
            # headers cannot terminate an active function or shadow a real label.
            if skip:
                # ErbLoader passes Disabled to EraStreamReader.ReadEnabledLine:
                # braces do not join lines here, but directives still run.
                if marker:
                    reject('complex-skip', at)
                continue
        if author and symbols.native and re.match(r';#;[ \t]*(?ai:SIF)\b', line):
            reject('debug-sif-author', at)
            continue
        if not line or line.startswith(';'):
            continue
        if (line.startswith('场景 ') if author else line.startswith('@')):
            crossed_debug = any(block.kind in ('debug', 'empty-debug') for block in blocks)
            if name or errors:
                finish(number - 1)
            if crossed_debug:
                reject('debug-boundary', at)
            signature = pending = ()
            header = at
            pure_body = True
            method = None
            returns = None
            params = ()
            label = (line[3:] if author else line[1:]).strip(' \t')
            match = (_PROCEDURE_NAME if symbols.native else NAME).match(label)
            source_name = match[0] if match else ''
            # Keep rejected declarations visible to package-wide name proofs.
            # Do not admit these wider host tokens into expression syntax.
            if symbols.native and not author and (full := _PACKAGE_HEAD.match(line)) and full[1] != source_name:
                source_name = full[1]
                match = None
            name = source_name.casefold()
            if not match or '＆' in source_name and (
                    len(source_name) > 512 or source_name.lower() != name or len(name) != len(source_name)
                    or any(ord(c) > 0xffff or not (c.isalpha() or c.isdecimal() or c in '_＆') for c in source_name)):
                reject('header', at)
            elif match.end() != len(label):
                try:
                    if name in EVENTS:
                        raise Invalid('event-signature')
                    tail = label[match.end():]
                    if symbols.native and name not in SYSTEM and not SYSTEM_NUMBER.fullmatch(name):
                        try:
                            params = parameters(tail)
                        except (Invalid, Unsupported):
                            signature = _native_header(tail, author, symbols)
                            pending = tuple(bank for bank, _, _, _ in signature if bank not in ('ARG', 'ARGS'))
                    else:
                        try:
                            params = parameters(tail)
                        except Unsupported:
                            if name in SYSTEM or SYSTEM_NUMBER.fullmatch(name):
                                raise
                            params, pending = _private_header(tail.strip(' \t'), author, symbols)
                    if symbols.native and (len(params) > 256 or any(p.dest.indices[0] > 65535 for p in params)):
                        raise Invalid('parameter-limit')
                    if symbols.native and 'ARG' in frozen_sum_sizes:
                        # VariableLocal keeps max(default, ArgLength). Scope any growth
                        # to this label, never mutate the session's frozen CSV evidence.
                        high = max((p.dest.indices[0] for p in params if p.dest.bank == 'ARG'), default=-1)
                        if signature:
                            high = max((idx for bank, idx, _, _ in signature if bank == 'ARG'), default=high)
                        if high >= frozen_sum_sizes['ARG']:
                            symbols.sum_sizes = {**frozen_sum_sizes, 'ARG': high + 1}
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
        pure_body = False
        closing = single
        guarded = closing and ops and ops[-1].kind == 'debug-sif'
        before = len(ops)
        try:
            statement(line, at)
            if (not errors and at.line != number and line.startswith('CFLAG:')
                    and (len(ops) != before + 1 or not _joined_cflag_store(ops[-1], symbols))):
                reject('unsupported-join', at)
            if marked_debug is not None and blocks and blocks[-1] is marked_debug:
                statement('[ENDIF]', at)
                marked_debug = None
        except (Invalid, Unsupported) as exc:
            reject(str(exc), at)
        if closing:
            if guarded and not errors:
                # PRINT[L]/PRINTFORM[L] normally split the newline off. Native SIF
                # skips just one instruction, so keep the L form atomic here.
                if (len(ops) == before + 2 and ops[-2].kind in ('text', 'format')
                        and ops[-1].kind == 'newline'):
                    ops[before:] = [Op('sif-line', ops[-2].value, at)]
                if (at.line != closing.line + 1 or number != at.line or len(ops) != before + 1
                        or ops[-1].kind not in _DEBUG_SIF_BODY):
                    reject('debug-sif-body', closing)
            elif not errors:
                ops.append(Op('end', None, closing))
            single = None
    if opening is not None:
        reject('unclosed-join', opening)
    finish(len(physical_lines))
    return tuple(units)
