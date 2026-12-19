"""N01 private front ends. No evaluator, code execution or source rewriting."""
from __future__ import annotations

import re
from codecs import BOM_UTF8
from dataclasses import dataclass, field, replace
from enum import IntEnum
from typing import NamedTuple

from .transfer_rules import CATCH_STARTS, LOCAL_KINDS, LOOP_PAIRS, RESTART_SCOPES, bind_local, local_key
from .ref_rules import CELL_NAME, COMMAND_SELECTORS, LOCAL_BORROWS, ORDERED_ARITY, ROLE_PARAMETERS, TEXT_DEFAULT_RANGES
from .dispatch_rules import OFFSET_BANKS, REQUIRED_FORMS
from .timed_input import TIMED_INPUTS, parse_timed_input
from .core_actions import CORE_ACTIONS, FORM_COMMANDS, parse_core_action
from .builtin_rules import RESULT_QUERIES
from .expression_rules import BIT_OFFSET, INTEGER_ACTIONS, LIST_BANKS, POSTFIX_AXES
from .symbol_rules import MASK_COUNT
from .format_rules import MISSING_DISPLAY
from .preprocess_rules import (DEBUG_ACTIONS, EVENT_PREFIX, INDEXED_DISPLAY, JOIN_DECL, JOIN_EXPRESSION, JOIN_FORM_CALL,
                               JOIN_TEXT, QUOTED_HEAD)
from .control_rules import (COUNT_ARITHMETIC, COUNT_COMPARISONS, COUNT_EXTREMA, COUNT_EXTRA_EXTENTS,
                            COUNT_FIXED_BANKS, CR_PAIRS, CR_STORE, DEBUG_ARM_BODY, LOGICAL, ORDERED_SCENES)
from .output_rules import COLOR_QUERIES, DISPLAY_OWNERS, OUTPUT, SECOND_FORMAT, VALUE_FORMAT
from .store_rules import LIST_BUILTINS, LIST_OPERATORS, PRIVATE_CELL, ROW_RANKS, UPDATE_OPERATORS, ordered_assignment
from .array_rules import (HOST_SHORT_RANGE, ORDERED_VECTOR_RANGES, FillShape, declared_kind,
                          fill_shape, ref_rank, vector_capacity)
from .symbols import BUILTINS, FALLEN_DEFAULTS, HOST_FUNCTIONS, LETTER_BANKS, PURE_BUILTINS, Symbols, _IDENTIFIER, _PACKAGE_HEAD, canonical_key
from .terms import (ARRAYS, CHAR_ARRAYS, NAMES, READONLY, STRINGS, Builtin, Call, Counted, Fill, Format, Invalid, Method, StyleRead,
                    Button, Choice, CopyArray, DataGroups, Draw, Expr, FormCall, FormMethod, GetNum, Index, KeywordIndex, Literal, NAME, NUMBER, Operand, Parameter,
                    BareActuals, PostIncrementIndex, BareFirst, BareSlot, BareTextSlot, PaddedInteger, QUOTED, RandomIndex, RandomRange, RemoveArray, SharedTextSlot, Slot, SplitText, Store,
                    TextMethod, _builtin, _conditional_parts, _const_vector_axis, _index_shadowed, _quoted_end, _unquote, PaddedText, price_read, direct_int_cell,
                    TEXT_BANKS, TOKEN, TextStore, Unsupported, stable_index, tcvar_text_destination,
                    arguments, bank_name, calls, dynamic_name, expression, formatted, integer_literal, ordered_bound,
                    has_unresolved_rename, interpolation_end, is_text, parameters, render, resolve_conditional_renames, slot, strip_comment)

IR_VERSION = 66
COMPILER = 'n01.77'


# IdentifierDictionary.IsEventLabelName is an exact list, not a prefix test.
EVENTS = frozenset('eventfirst eventtrain eventshop eventbuy eventcom eventturnend eventcomend '
                   'eventend eventload before_throw before_error'.split())
SYSTEM = EVENTS | frozenset('show_status show_usercom usercom source_check calltrainend show_juel '
                            'show_ablup_select userablup show_shop saveinfo usershop title_loadgame '
                            'system_autosave system_title system_loadend'.split())
SYSTEM_NUMBER = re.compile(r'(?:com|com_able|ablup)[0-9]+')
# Single-entry scenes and the legacy ABLUP dispatch. Ordered scenes use ORDERED_SCENES.
BEGIN_ENTRIES = {'TITLE': 'SYSTEM_TITLE', 'FIRST': 'EVENTFIRST',
                 'AFTERTRAIN': 'EVENTEND', 'TURNEND': 'EVENTTURNEND',
                 'ABLUP': 'SHOW_JUEL'}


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
    rank: int = 1


class DebugCase(NamedTuple):
    value: int


class CaseTest(NamedTuple):
    operator: str
    value: int | Slot | Expr

    def __str__(self) -> str:
        return f'IS {self.operator} {render(self.value)}'


class BitWrite(NamedTuple):
    dest: Slot
    bits: tuple[Operand, ...]


class PostGuard(NamedTuple):
    dest: Slot
    equals: int | None


CaseValue = int | Inclusive | CaseTest | Literal | GetNum | Slot | Method | Expr | Choice | DebugCase


class RowFill(NamedTuple):
    dest: Slot
    value: Operand
    start: Operand | None
    end: Operand | None


class Op(NamedTuple):
    kind: str
    value: str | Operand | Store | TextStore | SplitText | CopyArray | Button | DataGroups | tuple[Format | str, ...] | Fill | RowFill | Counted | Call | FormCall | FormMethod | Format | BitWrite | PostGuard | tuple[int, str] | tuple[CaseValue, ...] | tuple[Slot, Operand, Operand] | tuple[Slot, str] | tuple[Operand, ...] | None
    at: Span
    # Source binding constraint, not part of the canonical author operation.
    exact_target: str | None = None
    # Linked TRY winners and positional actions; None means this is not a routed site.
    routes: tuple[tuple[str, tuple[str, ...] | None], ...] | None = None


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
    # Non-executable lexical evidence. A later rejection must not erase
    # a parsed literal caller from the callback domain of another unit.
    prefix_calls: tuple[Op, ...] = ()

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
COLUMN_OUTPUT = {'PRINTLC': 'format-lc'}
AUTHOR.update({word: command for command, (_, _, word) in OUTPUT.items()})
AUTHOR.update({word: command for command, (_, word) in VALUE_FORMAT.items()})
AUTHOR[INDEXED_DISPLAY[1]] = 'INDEXED_DISPLAY'
AUTHOR.update({word: command for command, (_, word) in INTEGER_ACTIONS.items()})
BUTTONS = {'PRINTBUTTON': 'button', 'PRINTBUTTONC': 'button-c', 'PRINTBUTTONLC': 'button-lc'}
DATA_OUTPUT = {'PRINTDATA': 'data-groups', 'PRINTDATAL': 'data-groups-line', 'PRINTDATAW': 'data-groups-wait',
               'PRINTDATAD': 'data-groups-d', 'PRINTDATADL': 'data-groups-d-line', 'PRINTDATADW': 'data-groups-d-wait'}
VALUE_OUTPUT = {'PRINTV': 'print-values', 'PRINTVL': 'print-values-line', 'PRINTVW': 'print-values-wait'}
# A semicolon immediately after an opcode can be a command separator.
# Reject it before strip_comment can turn an operand or raw body into a blank.
PRINT_SEPARATORS = (OUTPUT.keys() | SECOND_FORMAT.keys() | TEXT.keys() | RAW_OUTPUT.keys() | FORM_OUTPUT.keys() | COLUMN_OUTPUT.keys() | BUTTONS.keys() | DATA_OUTPUT.keys() | VALUE_OUTPUT.keys()
                    | {'STRDATA', 'DATA', 'DATAFORM', 'DATALIST', 'ENDLIST', 'ENDDATA', 'SKIPDISP', 'REDRAW', 'TRYCALLFORM', 'TRYCCALLFORM',
                       'TRYCJUMPFORM'})
OUTPUT_WORDS = {kind: '排版插值' + command[9:] for command, kind in FORM_OUTPUT.items()}
OUTPUT_WORDS.update({'debug-format': '调试插值', 'debug-format-line': '调试插值行', 'reuse-line': '复用末行',
                     'button': '按钮', 'button-c': '按钮C', 'button-lc': '按钮LC',
                     'data-groups': '随机输出', 'data-groups-line': '随机输出行', 'data-groups-wait': '随机输出等待',
                     'data-groups-d': '原色随机输出', 'data-groups-d-line': '原色随机输出行', 'data-groups-d-wait': '原色随机输出等待'})
AUTHOR.update({OUTPUT_WORDS[kind]: command for command, kind in (FORM_OUTPUT | BUTTONS | DATA_OUTPUT).items()})
AUTHOR['正则替换至结果'] = 'REPLACE'
AUTHOR['写整数列'] = 'INTEGER_LIST_STORE'
AUTHOR.update({'调试取值': 'CASE', '调试开始': '[IF_DEBUG]', '调试结束': '[ENDIF]', '重绘': 'REDRAW', '求幂写入': 'POWER', '倍率写入': 'TIMES'})
RESTART_WORDS = {'restart-method': '重启方法', 'restart-procedure': '重启过程',
                 'restart-text-method': '重启字符串方法'}
AUTHOR['局部标记'] = 'LOCAL_ANCHOR'
OUTPUT_WORDS['string-data-groups'] = '随机写串'
AUTHOR.update({'随机写串': 'STRDATA', '输出网页': 'HTML_PRINT', '创建精灵': 'SPRITECREATE',
               '释放精灵': 'SPRITEDISPOSE', '绘制精灵': 'GDRAWSPRITE', '限幅': 'LIMIT',
               '数组排序': 'ARRAYSORT', '联动排序': 'ARRAYMSORT', '重试定点': 'RETRY_POINT', '重试转往': 'RETRY_EDGE',
               **{word: marker for marker, (_, word) in EVENT_PREFIX.items()}, '原生定点': 'NATIVE_POINT', '原生转往': 'NATIVE_EDGE',
               '添加角色': 'ADDCHARA', '等候任意键': 'WAITANYKEY', '对齐': 'ALIGNMENT', '转储随机': 'DUMPRAND',
               '强制等候': 'FORCEWAIT'})
AUTHOR.update({'选择定点': 'CASE_POINT', '选择转往': 'CASE_GOTO'})
AUTHOR.update(dict.fromkeys(RESTART_WORDS.values(), 'RESTART'))
AUTHOR.update({'候选组': 'DATALIST', '结束候选组': 'ENDLIST', '原文候选': 'DATA'})
FORM_TRANSFERS = {'CALLFORM': 'CALL', 'JUMPFORM': 'JUMP',
                  'TRYCALLFORM': 'TRYCALL', 'TRYJUMPFORM': 'TRYJUMP'}
AUTHOR.update({'插值调用': 'CALLFORM', '插值执行方法': 'CALLFORMF', '移除数组段': 'ARRAYREMOVE', '抛错': 'THROW',
               '尝试调用': 'TRYCALL', '尝试转入': 'TRYJUMP', '尝试插值调用': 'TRYCALLFORM',
               '原名尝试调用': 'TRY_ORIGINAL_NAME',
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


LOOP_END = {word.upper(): kind for word, kind in LOOP_PAIRS.items()}
LOOPS = frozenset(LOOP_END.values())
# These TRY forms are plain calls. Other try/debug/restart kinds remain
# control boundaries for local label proofs.
_SAFE_TRY_CALLS = frozenset({'trycall', 'try-form', 'try-form-args', 'try-original-name'})


# Each admitted body emits exactly one non-partial host instruction.
_DEBUG_SIF_BODY = frozenset({'store', 'string-store', 'text-store', 'append-text', 'call', 'call-method',
                             'text', 'format', 'sif-line', 'print-string', 'print-string-line'})
CATCH_OPS = CATCH_STARTS
CATCH_FLOW = {'TRYCCALLFORM', 'TRYCJUMPFORM', 'CATCH', 'ENDCATCH'}
FLOW = CATCH_FLOW | {'FOR', 'REPEAT', 'WHILE', 'DO', *LOOP_END, 'IF', 'ELSE', 'ELSEIF', 'ENDIF', 'SIF', 'SELECTCASE', 'CASE', 'CASEELSE', 'ENDSELECT'}
# Bound nesting for lvalues. Each alternative consumes either a parenthesized
# atom or a single non-parenthesis, so malformed input cannot split runs many ways.
_PAREN = r'\([^()\r\n]*\)'
for _level in range(7):
    _PAREN = r'\((?:[^()\r\n]|' + _PAREN + r')*\)'
_SUBS = r'(?::(?:\w+|' + _PAREN + r'))*'
_ORDERED_ASSIGN = ordered_assignment(_PAREN)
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
AUTHOR.update({word: command for command, (_, word) in TIMED_INPUTS.items()})
AUTHOR.update({word: command for command, (_, word) in CORE_ACTIONS.items()})
AUTHOR.update({word: command for command, (_, word) in FORM_COMMANDS.items()})
AUTHOR.update({'读取时间': 'GETTIME', '重置污渍': 'RESET_STAIN', '全员写列': 'CVARSET',
               '创建图像': 'GCREATE', '回收图像': 'GDISPOSE', '动画间隔': 'SETANIMETIMER', '插值长度': 'STRLENFORM',
               '读取毫秒': 'GETMILLISECOND', '移位数组': 'ARRAYSHIFT', '移除角色': 'DELCHARA'})


@dataclass
class Block:
    kind: str
    at: Span
    fallback: bool = False
    has_case: bool = False
    counter: Slot | None = None
    text_selector: bool | None = None  # None until the selector has parsed successfully.
    debug_case_end: int | None = None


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
                arg = arg.lstrip(' \t\u3000' if symbols.engine_ordered else ' \t')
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


def _bit_position(text: str, symbols: Symbols, *, write=False) -> Operand:
    # Keep the strict dialect decimal-only. Native slots stay live: SETBIT
    # reads each position after the preceding write, even for repeated slots.
    if NUMBER.fullmatch(text) and int(text) <= 63:
        return int(text)
    if symbols.native and symbols.headers_known:
        value = expression(text, symbols)
        if type(value) is int and 0 <= value <= 63:
            return value
        if isinstance(value, Slot) and stable_index(value) and not is_text(value):
            return value
        live = write and symbols.engine_ordered
        if live and type(value) is Draw and value.modulo is None and 1 <= value.bound <= 64:
            return value
        if (type(value) is Expr and value.op in BIT_OFFSET and (live or value.op == '%')
                and len(value.args) == 2 and type(value.args[0]) is Slot and not is_text(value.args[0])
                and stable_index(value.args[0]) and type(value.args[1]) is int):
            minimum, maximum = BIT_OFFSET[value.op]
            if minimum <= value.args[1] <= maximum:
                return value
    raise Unsupported('bit-position')


def _private_dimension(left: str, symbols: Symbols) -> re.Match[str] | None:
    dim = DECL.fullmatch(left)
    if not dim and symbols.engine_ordered:
        dim = re.fullmatch(r'(?:(STATIC|DYNAMIC)[ \t]+)?(' + PRIVATE_CELL + r')(?:[ \t]*,[ \t]*([1-9][0-9]{0,6}))?', left, re.I)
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
    scale = 1
    if symbols.engine_ordered and (product := re.fullmatch(r'([1-9][0-9]{0,6})[ \t]*\*[ \t]*(.+)', extent)):
        scale, extent = int(product[1]), product[2]
    match = re.fullmatch(r'([^\W\d]\w*)(?:[ \t]*\+[ \t]*(0|[1-9][0-9]{0,6}))?', extent)
    if not match:
        return None
    # HeaderFileLoader substitutes #DEFINE text before the declaration is read,
    # so a proven numeric macro supplies the same extent as a proven constant.
    base = symbols.constant(match[1])
    if base is None and symbols.engine_ordered and (macro := symbols.macro(match[1])) is not None:
        base = macro.number
    if base is None:
        return None
    size = scale * base + int(match[2] or 0)
    return DECL.fullmatch(f'{name},{size}') if 1 <= size <= 1_000_000 else None


def _case_bound(token: str, symbols: Symbols) -> Operand:
    if (symbols.native and symbols.engine_ordered and symbols.headers_known
            and (pair := re.fullmatch(r'(0|[1-9][0-9]{0,18})[ \t]*(\|\||&&)[ \t]*(0|[1-9][0-9]{0,18})', token))):
        left, right = int(pair[1]), int(pair[3])
        if max(left, right) < 2**63:
            return int((all if pair[2] == '&&' else any)((left, right)))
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

    try:
        value = expression(token, symbols)
    except Invalid:
        raise Unsupported('case-value') from None
    except Unsupported as exc:
        if exc.args == ('random-policy',):
            raise Unsupported('case-value') from None
        raise
    def fold(node):
        if type(node) is int:
            return node if -(2**63) <= node < 2**63 else None
        if type(node) is not Expr or node.op not in ('+', '-', '*'):
            return None
        args = [fold(arg) for arg in node.args]
        if any(arg is None for arg in args):
            return None
        if len(args) == 1:
            result = args[0] if node.op == '+' else -args[0]
        elif len(args) == 2:
            left, right = args
            result = {'+': left + right, '-': left - right, '*': left * right}[node.op]
        else:
            return None
        return result if -(2**63) <= result < 2**63 else None

    if constant_tree(value):
        folded = fold(value)
        if folded is None:
            raise Unsupported('case-value')
        return folded
    return value


def _case_side(value: Operand) -> bool:
    if type(value) is int:
        return True
    if isinstance(value, Slot):
        return (not is_text(value) and 1 <= len(value.indices) <= 2
                and all((type(i) is int and 0 <= i <= 2147483647)
                        or type(i) is str
                        or isinstance(i, Index) and _case_arithmetic(i.value)
                        for i in value.indices))
    if isinstance(value, (Method, GetNum)):
        return not is_text(value)
    if isinstance(value, Draw):
        return (value.modulo is None and type(value.bound) is int
                and 0 < value.bound <= 2147483647)
    if isinstance(value, RandomIndex):
        return type(value.bound) is int and 0 < value.bound <= 2147483647
    if isinstance(value, RandomRange):
        return (type(value.low) is int and type(value.high) is int
                and 0 <= value.low < value.high <= 2147483647)
    if isinstance(value, Choice):
        return _case_choice(value)
    if isinstance(value, Expr):
        return value.op in ('+', '-', '*', '/', '%') and all(map(_case_side, value.args))
    return False


def _case_bool_atom(value: Operand) -> bool:
    return (type(value) is int
            or type(value) is Expr and value.op == '-' and len(value.args) == 1
            and type(value.args[0]) is int)


def _case_condition(value: Operand, *, ordered=False) -> bool:
    if not isinstance(value, Expr) or len(value.args) != 2:
        return False
    if value.op in LOGICAL:
        def atom(arg):
            if ordered and type(arg) is Expr and arg.op == '!' and len(arg.args) == 1:
                inner = arg.args[0]
                return (type(inner) is Slot and _case_side(inner)
                        or type(inner) is Expr and inner.op in LOGICAL and _case_condition(inner, ordered=True))
            return (_case_bool_atom(arg) or ordered and type(arg) is Slot and _case_side(arg)
                    or _case_condition(arg, ordered=ordered))
        return all(map(atom, value.args))
    if value.op not in ('==', '!=', '<', '>', '<=', '>='):
        return False
    return all(_case_side(arg) for arg in value.args) and any(type(arg) is not int for arg in value.args)


def _case_choice(value: Choice, *, ordered=False) -> bool:
    test = value.test
    if not (type(test) is Expr and test.op in ('==', '!=') and len(test.args) == 2
            and (all(map(_case_bool_atom, (value.yes, value.no))) if ordered
                 else type(value.yes) is int and type(value.no) is int)):
        return False
    cell, number = test.args
    return (type(cell) is Slot and not is_text(cell) and stable_index(cell)
            and (type(number) is int or type(number) is Expr and number.op == '-'
                 and len(number.args) == 1 and type(number.args[0]) is int))


def _case_normal_value(value: Operand) -> bool:
    if type(value) is int:
        return True
    if isinstance(value, (GetNum, Method)):
        return not is_text(value)
    if isinstance(value, Choice):
        return _case_choice(value)
    if isinstance(value, Expr):
        if value.op in ('&&', '||', '==', '!=', '<', '>', '<=', '>='):
            return _case_condition(value)
        return (value.op in ('+', '-', '*', '/', '%')
                and all(type(arg) is int or _case_normal_value(arg) for arg in value.args))
    return False


def _case_arithmetic(value: Operand) -> bool:
    # An integer result alone is insufficient: comparisons, calls and draws
    # must not sneak into an IS bound, including through a computed subscript.
    if isinstance(value, Slot):
        return not is_text(value) and all(isinstance(i, (int, str)) or
                                          isinstance(i, Index) and _case_arithmetic(i.value) for i in value.indices)
    if isinstance(value, Expr):
        return value.op in ('+', '-', '*', '/', '%') and all(map(_case_arithmetic, value.args))
    if isinstance(value, Choice):
        return _case_choice(value)
    return type(value) is int


def _case_comparison(item: str, symbols: Symbols, *, author: bool) -> Expr | None:
    # Native CASE accepts a live boolean expression. Keep numeric CASE fields
    # strict enough that ordinary arithmetic and RAND OR-chains stay rejected.
    if (not symbols.native or not symbols.headers_known or symbols.macro_names is None
            or re.match(r'(?i:IS)\b', item.strip())):
        return None
    try:
        value = expression(item, symbols, author_condition=author)
    except (Invalid, Unsupported):
        return None
    # Legacy cell-to-cell CASE comparisons require two fixed addresses.
    # Reject here rather than retrying the same expression as a normal value.
    if (not symbols.engine_ordered and isinstance(value, Expr) and value.op in ('==', '!=', '<', '>', '<=', '>=')
            and all(isinstance(arg, Slot) for arg in value.args)
            and any(type(axis) is not int for arg in value.args for axis in arg.indices)):
        raise Unsupported('case-value')
    return value if isinstance(value, Expr) and _case_condition(value) else None


def case_values(arg: str, text: bool | None, symbols: Symbols, *, author: bool = False) -> tuple[CaseValue, ...]:
    ordered = symbols.native and symbols.engine_ordered and symbols.headers_known and symbols.macro_names is not None
    values: list[CaseValue] = []
    # ReduceCaseExpressions stops at EOL after consuming the last separator.
    if symbols.native:
        arg = arg.removesuffix(',')
    for item in arguments(',' + arg):
        if text:
            if ordered and not item.startswith('"'):
                term = expression(item, symbols, actual=True)
                if type(term) is not TextMethod:
                    raise Unsupported('case-value')
                values.append(term)
                continue
            # Exact equality only. Native string escapes are decoded once.
            if not re.fullmatch(r'"(?:[^"\\\r\n]|\\[^\r\n])*"', item):
                raise Unsupported('case-value')
            values.append(Literal(_unquote(item)))
            continue
        if (text is False and symbols.native and not author
                and (logical := re.fullmatch(r'(0|[1-9][0-9]{0,18})[ \t]*\|\|[ \t]*(0|[1-9][0-9]{0,18})', item))):
            left, right = map(int, logical.groups())
            if left <= 2**63 - 1 and right <= 2**63 - 1:
                values.append(int(bool(left) or bool(right)))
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
        if text is False and symbols.native and not re.match(r'(?i:IS)\b', item):
            try:
                expression_value = expression(item, symbols, author_condition=author)
            except (Invalid, Unsupported):
                expression_value = None
            if (type(expression_value) is Slot and not is_text(expression_value)
                    and (ordered or expression_value.bank not in symbols.shared)
                    and stable_index(expression_value)):
                values.append(expression_value)
                continue
            if ordered and type(expression_value) is Choice and _case_choice(expression_value, ordered=True):
                values.append(expression_value)
                continue
            if (isinstance(expression_value, Expr) and _case_condition(expression_value, ordered=ordered)
                    and not re.search(r'(?<![\w.])0[0-9]+', item)):
                values.append(expression_value)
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
                # Only author drafts may spell out linked defaults.
                if term.args and not ordered and (not author or not all(
                        isinstance(a, (int, Literal)) or (isinstance(a, Expr) and a.op == '-'
                        and len(a.args) == 1 and type(a.args[0]) is int) for a in term.args)):
                    raise Unsupported('case-value')
                if not _case_normal_value(term):
                    raise Unsupported('case-value')
            elif not isinstance(term, GetNum) and not _case_normal_value(term):
                raise Unsupported('case-value')
            values.append(term)
            continue
        match = re.fullmatch(r'(?i:IS)[ \t]*(==|!=|<=|>=|<|>|&(?!&))[ \t]*(.+)', item)
        if match and match[1] == '&' and not (ordered and text is False):
            raise Unsupported('case-value')
        bound = _static_integer(match[2] if match else item, symbols)
        if bound is None:
            if not symbols.native:
                raise Unsupported('case-value')
            if match:
                try:
                    bound = expression(match[2], symbols)
                except Invalid:
                    raise Unsupported('case-value') from None
                except Unsupported as exc:
                    if exc.args == ('random-policy',):
                        raise Unsupported('case-value') from None
                    raise
                if not _case_arithmetic(bound):
                    raise Unsupported('case-value')
            else:
                bound = _case_bound(item, symbols)
                if type(bound) is not int and not _case_normal_value(bound):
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


def _bare_ordered_actual(item: str, symbols: Symbols, private, parse) -> tuple[Operand, bool]:
    """Ordered CALL keeps bare array identities; matrices use zero markers."""
    text = item.strip(' \t')
    if not NAME.fullmatch(text):
        return parse(item, symbols), False
    key = canonical_key(text)
    if key not in symbols.private:
        value = parse(item, symbols)
        return value, (key in LOCAL_BORROWS and not symbols.has_shared(key) and isinstance(value, Slot)
                       and value.bank == key and value.indices == (0,))
    canonical = symbols.private_text[key] if key in symbols.private_text else bank_name(text, symbols.private_parameters, ordered=True)
    declaration = next((d for d in private if d.name == canonical), None)
    if declaration is None:
        return parse(item, symbols), False
    if (isinstance(declaration, PrivateMatrix)
            or isinstance(declaration, PrivateRef) and declaration.rank == 2):
        return Slot(canonical, (0, 0)), True
    value = parse(item, symbols)
    if type(value) is BareTextSlot and isinstance(declaration, PrivateRef) and declaration.text:
        # BareActuals carries the identity until binding. Value positions read cell zero.
        return SharedTextSlot(value.bank, value.indices), True
    if type(value) in (Slot, SharedTextSlot) and canonical_key(value.bank) in symbols.private:
        return value, True
    return value, False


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


def _required_form(parts, tail, symbols, private):
    def role(part):
        if isinstance(part, str) and NAME.fullmatch(part):
            return 'name'
        if isinstance(part, Slot) and part.indices == (0,):
            if part.bank in COMMAND_SELECTORS and not _index_shadowed(part.bank, symbols):
                return 'selector'
            if part.bank == 'ARGS' and not _index_shadowed('ARGS', symbols):
                return 'args'
            for decl in private:
                if decl.name == part.bank and type(decl) in (Private, PrivateText) and not decl.const and decl.size == 1:
                    return 'callback' if type(decl) is PrivateText else 'private-int'
        if type(part) is Expr and part.op == '+' and len(part.args) == 2:
            base, cell = part.args
            if (type(base) is int and type(cell) is Slot and cell.bank in OFFSET_BANKS
                    and not _index_shadowed(cell.bank, symbols) and len(cell.indices) == 1
                    and type(cell.indices[0]) is int):
                return 'offset'
        return None

    return REQUIRED_FORMS.get((tuple(map(role, parts)), bool(tail)))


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


def _count_term(value, symbols: Symbols, *, stride=False) -> bool:
    # Live operands are evaluated by SpForNextArgment, never by this predicate.
    if type(value) is int:
        return 0 <= value < 2**63
    if type(value) is Slot:
        return (value.bank in COUNT_FIXED_BANKS and not (stride and value.bank in CHAR_ARRAYS)
                and not _index_shadowed(value.bank, symbols)
                and all(type(i) is int and 0 <= i <= 2147483647 for i in value.indices))
    if type(value) is Expr:
        return (len(value.args) == 2 and (value.op in COUNT_ARITHMETIC
                or not stride and value.op in COUNT_COMPARISONS)
                and all(_count_term(a, symbols, stride=stride) for a in value.args))
    if stride:
        return False
    if type(value) is Builtin and value.name in COUNT_EXTREMA:
        return len(value.args) >= 2 and all(_count_term(a, symbols) for a in value.args)
    return (type(value) is Method and all(type(a) is Literal or _case_bool_atom(a) for a in value.args)
            or type(value) is Draw and value.modulo is None and 0 < value.bound < 2**63
            and not _index_shadowed('RAND', symbols))


def counted(key: str, arg: str, symbols: Symbols) -> Counted:
    ordered = symbols.native and symbols.engine_ordered and symbols.headers_known and symbols.macro_names is not None
    if key == 'REPEAT':
        count = expression(arg, symbols)
        bare = arg in ('ARG', 'LOCAL')
        extreme = type(count) is Builtin and count.name in COUNT_EXTREMA
        if ordered:
            if _index_shadowed('COUNT', symbols):
                raise Unsupported('repeat-bound')
            if ((type(count) in (Expr, Slot) or extreme and not all(type(n) is int for n in count.args))
                    and _count_term(count, symbols)):
                return Counted(Slot('COUNT', (0,)), 0, count, 1)
        if bare or extreme:
            source = arg if bare else count.name
            if (not symbols.native or not symbols.headers_known
                    or any(k in symbols.reserved or k in symbols.private or k in symbols.shared
                           or k in symbols.macros or k in symbols.constants or k in symbols.constant_keys
                           or k.casefold() in symbols.methods or k in (symbols.macro_names or ())
                           for k in (source, 'COUNT'))):
                raise Unsupported('repeat-bound')
            if bare:
                if type(count) is not Slot or count != Slot(arg, (0,)):
                    raise Unsupported('repeat-bound')
                arg += ':0'
            else:
                # The host accepts a positive integer, never a live MAX/MIN node.
                if not all(type(n) is int and 0 < n < 2**63 for n in count.args):
                    raise Unsupported('repeat-bound')
                count = max(count.args) if count.name == 'MAX' else min(count.args)
        # Keep a direct local cell live until REPEAT has reset COUNT:0.
        if type(count) is Slot and symbols.native and symbols.headers_known:
            if (not re.fullmatch(r'(?:ARG|LOCAL)[ \t]*:[ \t]*[0-9]+', arg)
                    or count.bank not in ('ARG', 'LOCAL') or len(count.indices) != 1 or type(count.indices[0]) is not int
                    or any(name in symbols.reserved or name in symbols.private or name in symbols.shared
                           or name in symbols.macros or name in symbols.constants for name in (count.bank, 'COUNT'))):
                raise Unsupported('repeat-bound')
        elif (symbols.native and symbols.engine_ordered and type(count) is Builtin
              and count.name == 'VARSIZE' and len(count.args) == 1 and type(count.args[0]) is Literal
              and count.args[0].text in CHAR_ARRAYS | COUNT_EXTRA_EXTENTS
              and not _index_shadowed(count.args[0].text, symbols)):
            pass  # The native REPEAT samples the declared column count once.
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
    elif ordered and type(step) is Expr and _count_term(step, symbols, stride=True):
        if not any(type(a) is Slot for a in step.args):
            raise Unsupported('for-step')
    elif type(step) is not int or not 0 < abs(step) < 2**63:
        raise Unsupported('for-step')
    return Counted(dest, expression(fields[1], symbols), expression(fields[2], symbols), step)


def _foreground_choice(value: Choice, symbols: Symbols) -> bool:
    # One packed operand, not a component list. Leave both arms lazy.
    test = value.test
    return (symbols.headers_known and type(test) is Expr and test.op == '==' and len(test.args) == 2
            and (direct_int_cell(test.args[0], symbols) or symbols.engine_ordered
                 and type(test.args[0]) is Builtin and test.args[0].name in COLOR_QUERIES
                 and not test.args[0].args)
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


def _ordered_output(key: str, arg: str, symbols: Symbols, author: bool, at: Span) -> Op:
    if key in SECOND_FORMAT:
        if key in VALUE_FORMAT and re.match(r'[^\W\d]\w*[ \t]*\(', arg.strip()):
            method = call_value(arg.strip(), symbols)
            if type(method) is not TextMethod or len(method.args) != 1:
                raise Unsupported('unsupported-output')
            cell, = method.args
            if not (direct_int_cell(cell, symbols) or type(cell) is Slot and cell.bank == 'CFLAG'
                    and len(cell.indices) == 2 and cell.indices[0] in DISPLAY_OWNERS
                    and type(cell.indices[1]) is int and 0 <= cell.indices[1] <= 2147483647):
                raise Unsupported('unsupported-output')
            return Op(VALUE_FORMAT[key][0], method, at)
        # Static templates are fully bound here. SINGLE only accepts joined literals.
        literal = QUOTED.pattern
        if not re.fullmatch(literal + r'(?:[ \t]*\+[ \t]*' + literal + ')*', arg.strip(' \t')):
            raise Unsupported('unsupported-output')
        chunks = QUOTED.findall(arg)
        if key == 'PRINTSINGLEFORMS' and len(chunks) < 2:
            raise Unsupported('unsupported-output')
        form = formatted(''.join(piece[1:-1] for piece in chunks), symbols, dialogue=True)
        return Op(SECOND_FORMAT[key] if isinstance(form, Format) or key != 'PRINTFORMS' else 'text', form, at)
    kind, layout, _ = OUTPUT[key]
    if layout == 'void':
        if arg.strip(' \t'):
            raise Invalid('arity')
        if key == 'CURRENTREDRAW':
            if (not symbols.headers_known or symbols.macro_names is None or key not in symbols.builtins
                    or key.casefold() in symbols.methods or key in symbols.macro_names
                    or any(k in symbols.reserved or k in symbols.private or symbols.has_shared(k)
                           for k in (key, 'RESULT'))):
                raise Unsupported('method-instruction-shadow')
        return Op(kind, None, at)
    if layout == 'raw':
        if key == 'CUSTOMDRAWLINE':
            if not author:
                arg = arg.lstrip(' \t\u3000')
            if not arg or arg.startswith(';'):
                raise Unsupported('bar-pattern')
        return Op(kind, arg, at)
    if layout == 'form':
        return Op(kind, formatted(arg, symbols, dialogue=not author), at)
    if layout == 'text':
        value = call_value(arg, symbols)
        if not is_text(value):
            raise Invalid('expected-string')
        return Op(kind, value, at)
    return Op(kind, _output_integers(arg, symbols, layout == 'triple'), at)


def _output_integers(arg: str, symbols: Symbols, triple: bool):
    fields = arguments(',' + arg)
    if len(fields) != (3 if triple else 1):
        raise Invalid('arity')
    values = tuple(expression(field, symbols) for field in fields)
    if any(is_text(v) for v in values):
        raise Invalid('expected-integer')
    return values if triple else values[0]


def classify(line: str) -> str:
    """Fixed vocabulary only; these are still BLOCKED, not compatibility hits."""
    key = line.upper().split(' ', 1)[0]
    if key.startswith(('PRINT', 'DATA', 'ENDDATA')):
        return 'unsupported-output'
    if '=' in line:
        return 'unsupported-store'
    if key.startswith(('FOR', 'NEXT', 'REPEAT', 'REND', 'WHILE', 'WEND', 'DO', 'LOOP')):
        return 'unsupported-loop'
    if key.startswith(('JUMP', 'TRY', 'GOTO', '$', 'RETURNF')):
        return 'unsupported-transfer'
    if key == 'GCREATE':
        return 'gcreate'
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
                or (kind.startswith('try') and kind not in _SAFE_TRY_CALLS)
                or kind.startswith(('debug-', 'restart-'))):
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
    active = []  # (exclusive stop, label PC, loop depth at region start)
    loop_stack = []
    for i in range(len(ops) + 1):
        while active and active[-1][0] == i:
            stop, label, base = active[-1]
            if len(loop_stack) != base:
                return None
            active.pop()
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
                active.append((stop, label, len(loop_stack)))
                result.append(Op('do', None, op.at))
        kind = op.kind
        if kind in LOOPS:
            # Legacy forward joins may skip a closed FOR under a guard, not
            # jump unconditionally across loops or bypass a REPEAT counter.
            if not symbols.engine_ordered and any(
                    stop == label and (kind != 'for' or ops[exits[label]].kind == 'local-goto')
                    for stop, label, _ in active):
                return None
            loop_stack.append(kind)
        elif kind.upper() in LOOP_END:
            if not loop_stack or loop_stack.pop() != LOOP_END[kind.upper()]:
                return None
            if active and len(loop_stack) < active[-1][2]:
                return None
        if active and kind in ('break', 'continue'):
            # An original transfer may only bind a loop opened inside this DO.
            if len(loop_stack) <= active[-1][2] or not loop_stack or loop_stack[-1] != op.value:
                return None
        if kind == 'local-goto':
            label = labels[op.value][0]
            if not active or active[-1][1] != label or len(loop_stack) != active[-1][2]:
                return None
            result.append(Op('break' if i < label else 'continue', 'do', op.at))
        elif kind != 'local-label':
            result.append(op)
    return _bounded_structure(result) if not active and not loop_stack else None


def _native_local(ops: list[Op], symbols: Symbols) -> list[Op] | None:
    """Emit only already-bound edges, without restructuring their branch or loop."""
    if not (symbols.native and symbols.engine_ordered and symbols.headers_known
            and any(op.kind in ('local-label', 'local-point') for op in ops)):
        return None
    if any(op.kind in ('forward', 'local-anchor', 'case-point', 'case-goto',
                       'local-retry-point', 'local-retry-edge', 'placeholder', 'fallthrough', 'debug-sif')
           or op.kind.startswith('try') and op.kind not in _SAFE_TRY_CALLS | CATCH_OPS
           for op in ops):
        return None
    return [op._replace(kind=LOCAL_KINDS[op.kind]) if op.kind in LOCAL_KINDS else op for op in ops]


def _local_retry(ops: list[Op], symbols: Symbols) -> list[Op] | None:
    """Preserve native GOTO/labels for same-arm retries and ancestor exits only."""
    if not symbols.native or not symbols.headers_known or symbols.macro_names is None:
        return None
    if not any(op.kind in ('local-label', 'local-goto') for op in ops):
        return None
    if any(op.kind in ('forward', 'local-anchor', 'case-point', 'case-goto', 'local-retry-point',
                       'local-retry-edge', 'placeholder', 'fallthrough', 'catch', 'end-catch')
           or (op.kind.startswith('try') and op.kind not in _SAFE_TRY_CALLS)
           or op.kind.startswith(('debug-', 'restart-')) for op in ops):
        return None

    parents: dict[int, tuple[int, int]] = {}
    labels: dict[str, tuple[int, int, str, tuple[int, ...]]] = {}
    jumps: list[tuple[int, int, str, tuple[int, ...]]] = []
    folded: set[str] = set()
    arm = -1
    loops: list[int] = []
    arm_at: dict[int, int] = {}
    for i, op in enumerate(ops):
        kind = op.kind
        arm_at[i] = arm
        if kind in LOOPS:
            loops.append(i)
        elif kind.upper() in LOOP_END:
            if not loops or ops[loops.pop()].kind != LOOP_END[kind.upper()]:
                return None
        if kind in ('if', 'if-flag', 'select'):
            parents[i] = (arm, i)
            arm = i
        elif kind in ('else', 'elseif', 'case', 'default'):
            if arm == -1:
                return None
            parents[i] = parents[arm]
            arm = i
        elif kind in ('end', 'end-select'):
            if arm == -1:
                return None
            arm, _ = parents[arm]
        elif kind == 'local-label':
            label = op.value
            if (label.upper() in symbols.macro_names or len(label) > 512
                    or any(ord(c) > 0xffff for c in label)
                    or not re.fullmatch(r'[A-Za-z0-9_＿\u3040-\u30ff\u3400-\u9fff]+', label)):
                return None
            key = label.casefold()
            if key in folded:
                return None
            folded.add(key)
            labels[key] = (i, arm, label, tuple(loops))
        elif kind == 'local-goto':
            jumps.append((i, arm, op.value, tuple(loops)))
    if arm != -1 or loops or not 1 <= len(labels) <= 32 or not 1 <= len(jumps) <= 32:
        return None
    if not {name.casefold() for _, _, name, _ in jumps} <= set(labels):
        return None

    def parent_arm(value: int) -> int:
        return parents[value][0] if value in parents else -1

    def arm_is_ancestor_or_self(ancestor: int, node: int) -> bool:
        while node != -1:
            if node == ancestor:
                return True
            node = parent_arm(node)
        return ancestor == -1

    for i, source_arm, raw_name, source_loops in jumps:
        label_index, target_arm, spelling, target_loops = labels[raw_name.casefold()]
        if raw_name != spelling or label_index + 1 >= len(ops) or ops[label_index + 1].kind == 'local-label':
            return None
        if source_loops != target_loops:
            return None
        if source_arm == target_arm:
            if not source_loops and i <= label_index:
                return None  # Root arm: only a backward retry.
        else:
            cur = source_arm
            while cur != target_arm and cur != -1:
                cur = parent_arm(cur)
            if cur != target_arm:
                return None  # target must be a strict ancestor arm
        low, high = sorted((i, label_index))
        for j in range(low, high + 1):
            kind = ops[j].kind
            if kind in LOOPS or kind.upper() in LOOP_END or kind in ('break', 'continue'):
                owner = arm_at.get(j, -1)
                if arm_is_ancestor_or_self(owner, source_arm) or arm_is_ancestor_or_self(owner, target_arm):
                    return None
                continue
            if (kind in ('forward', 'local-anchor', 'case-point', 'case-goto', 'placeholder', 'fallthrough',
                         'catch', 'end-catch')
                    or (kind.startswith('try') and kind not in _SAFE_TRY_CALLS)
                    or kind.startswith(('debug-', 'restart-'))):
                return None
    result = []
    for op in ops:
        if op.kind == 'local-label':
            canonical = labels[op.value.casefold()][2]
            result.append(op._replace(kind='local-retry-point', value=canonical))
        elif op.kind == 'local-goto':
            canonical = labels[op.value.casefold()][2]
            result.append(op._replace(kind='local-retry-edge', value=canonical))
        else:
            result.append(op)
    return result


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
        bank = canonical_key(match[1]) if symbols.engine_ordered else match[1]
        if bank == 'WINDOW_TITLE' and symbols.engine_ordered and not match[2] and match[3] == '=':
            return match
        if symbols.native and symbols.engine_ordered and bank in NAMES:
            if (match[2].startswith(':') and symbols.headers_known and symbols.macro_names is not None
                    and bank not in symbols.macro_names and bank not in symbols.private and bank not in symbols.reserved
                    and bank not in symbols.constant_keys and bank.casefold() not in symbols.methods
                    and not symbols.has_shared(bank)):
                return match
            return None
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
        decl = symbols.shared_decl(bank)
        if (bank.upper() in symbols.private_text or (bank.isascii() and bank.upper() in TEXT_BANKS)
                or (decl and decl.kind == 'str')):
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


def _live_axis(value: Operand) -> bool:
    # Bind only the outer call; SET controls the number and timing of reads.
    return (type(value) is Method and all(arg is None or stable_index(arg) for arg in value.args)
            or type(value) is GetNum and stable_index(value.key))


def _fixed_item_axis(dest: Slot, operator: str) -> bool:
    # A zero-argument selector is not a repeatable table lookup. The host
    # fixes this one cell before reading the private delta.
    return (dest.bank == 'ITEM' and operator == '+=' and len(dest.indices) == 1
            and type(dest.indices[0]) is Index and type(dest.indices[0].value) is Method
            and not dest.indices[0].value.args)


def _lookup_update_axis(method, symbols: Symbols) -> bool:
    # A repeated lookup takes one stable integer from a persistent table.
    # Do not grant a bare call-frame/borrowed cell as a repeated argument.
    if type(method) is not Method or len(method.args) != 1:
        return False
    cell = method.args[0]
    if type(cell) is not Slot or len(cell.indices) != 1 or is_text(cell):
        return False
    decl = symbols.shared_decl(cell.bank)
    return cell.bank == 'FLAG' or (decl is not None and decl.kind == 'int'
                                  and not decl.chara and decl.second is None)


def _write_slot(text: str, symbols: Symbols, *, string: bool = False, update: str | None = None,
                tcvar_owners: set[str] | None = None) -> Slot:
    keyword = (tcvar_text_destination(text, symbols, tcvar_owners)
               if tcvar_owners is not None and symbols.native and update == '=' and text.startswith('TCVAR:') else None)
    if keyword is not None:
        target = keyword
    elif '(' in text:
        if not symbols.native or not (re.fullmatch(r'\w+' + _SUBS, text)
                                      or symbols.engine_ordered and _ORDERED_ASSIGN.fullmatch(text + '=')):
            raise Unsupported('computed-target')
        target = expression(text, symbols, actual=True)
    else:
        target = slot(text, symbols, string=string)
    if not isinstance(target, Slot) or is_text(target) != string or target.bank in READONLY:
        raise Invalid('destination')
    if target.bank == 'EQUIPNAME' or target.bank in symbols.const_text or symbols.readonly_integer(target.bank):
        raise Invalid('const-write')
    if symbols.private.get(target.bank.upper(), 0) is None:
        int_vector = symbols.int_vector_bank
        ordered_ref = (symbols.native and symbols.engine_ordered
                       and target.bank.upper() in {name.upper() for name in symbols.private_parameters})
        if (int_vector is None or target.bank.upper() != int_vector.upper()) and not ordered_ref:
            raise Invalid('ref-write')
    for position, index in enumerate(target.indices):
        if isinstance(index, (Index, KeywordIndex)) and not stable_index(index.value):
            # Keep the established EXP update separate from single-evaluation SET.
            if not (symbols.native and (
                    update in ('+=', '-=') and target.bank == 'EXP'
                    and len(target.indices) == 2 and isinstance(index, Index) and _exp_axis(index.value)
                    or symbols.engine_ordered and not string and isinstance(index, Index)
                    and (update == '=' or _fixed_item_axis(target, update)
                         or update in UPDATE_OPERATORS and len(target.indices) == 1
                         and _lookup_update_axis(index.value, symbols))
                    and _live_axis(index.value) and all(type(i) is int for i in target.indices[:position])
                    and symbols.private.get(canonical_key(target.bank), 0) is not None
                    and (len(target.indices) == 1 or target.bank in CHAR_ARRAYS
                         or (decl := symbols.shared_decl(target.bank)) is not None and decl.chara))):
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


def _safe_random_expr(value) -> bool:
    if type(value) is int:
        return True
    if type(value) is Draw:
        return (value.modulo is None and type(value.bound) is int
                and 0 < value.bound <= 2147483647)
    if type(value) is RandomIndex:
        return type(value.bound) is int and 0 < value.bound <= 2147483647
    if type(value) is RandomRange:
        return (type(value.low) is int and type(value.high) is int
                and 0 <= value.low < value.high <= 2147483647)
    if type(value) is Expr:
        if value.op in ('+', '-') and len(value.args) == 1:
            return _safe_random_expr(value.args[0])
        return (value.op in ('+', '-', '*', '/', '%') and len(value.args) == 2
                and all(map(_safe_random_expr, value.args)))
    return False


def _local_only_index(value, symbols: Symbols) -> bool:
    if type(value) is int:
        return True
    if type(value) is str:
        return value in ('LOCAL', 'ARG')
    if isinstance(value, Index):
        return _local_only_index(value.value, symbols)
    if isinstance(value, Expr):
        return (value.op in ('+', '-', '*', '/', '%')
                and all(_local_only_index(arg, symbols) for arg in value.args))
    if isinstance(value, Slot) and not is_text(value):
        bank = value.bank.upper()
        return (bank in ('LOCAL', 'ARG') or bank in symbols.private) and all(
            _local_only_index(index, symbols) for index in value.indices)
    return False


def _integer_vector_capacity(dest: Slot, symbols: Symbols) -> int | None:
    if (type(dest) is not Slot or is_text(dest) or dest.indices != (0,)
            or not symbols.headers_known):
        return None
    bank = dest.bank
    if bank in symbols.shared:
        decl = symbols.shared[bank]
        if (decl.name == bank and decl.kind == 'int' and not decl.chara
                and decl.second is None and decl.const_values is None and decl.size >= 1):
            return decl.size
        return None
    key = bank.upper()
    if (key in symbols.private_text or key in symbols.const_int
            or symbols.readonly_integer(bank)):
        return None
    shape = symbols.private.get(key)
    return shape if type(shape) is int and shape >= 1 else None


def _integer_row_capacity(dest: Slot, symbols: Symbols) -> int | None:
    if (type(dest) is not Slot or is_text(dest) or not symbols.native
            or not symbols.headers_known or not symbols.engine_ordered
            or len(dest.indices) not in ROW_RANKS):
        return None
    decl = symbols.shared.get(dest.bank)
    if (decl is None or decl.name != dest.bank or decl.kind != 'int' or decl.chara
            or decl.second is None or (decl.third is not None) != (len(dest.indices) == 3)
            or decl.const_values is not None or decl.const_strings is not None
            or type(dest.indices[-1]) is not int or dest.indices[-1] != 0):
        return None
    return getattr(decl, ROW_RANKS[len(dest.indices)])


def _integer_list_target(dest: Slot, symbols: Symbols) -> tuple[Slot, int] | None:
    capacity = _integer_vector_capacity(dest, symbols)
    if capacity is not None:
        return Slot(dest.bank, (0,)), capacity
    capacity = _integer_row_capacity(dest, symbols)
    if capacity is not None:
        return dest, capacity
    return None


def _ordered_integer_list(dest, fields, symbols, lengths):
    # One SP_SET: evaluate the complete RHS before writing any element.
    if not symbols.headers_known or symbols.macro_names is None:
        raise Unsupported('integer-list')
    target = _integer_list_target(dest, symbols)
    if dest.bank in LIST_BANKS and len(dest.indices) == 1 and type(dest.indices[0]) is int:
        key = LIST_BANKS[dest.bank]
        capacity = lengths.get(key, symbols.sum_sizes.get(dest.bank))
        if (type(capacity) is not int or dest.bank in symbols.reserved or dest.bank in symbols.private
                or symbols.has_shared(dest.bank) or dest.bank in symbols.macro_names
                or dest.bank in symbols.macros or dest.bank in symbols.constant_keys
                or dest.bank.casefold() in symbols.methods):
            raise Unsupported('integer-list')
        target = dest, capacity - dest.indices[0]
    if target is None or not 2 <= len(fields) <= min(target[1], 65536):
        raise Unsupported('integer-list')
    values = tuple(fixed if (fixed := _static_integer(part, symbols)) is not None
                   else expression(part, symbols) for part in fields)
    if any(not (type(v) is int or type(v) is Slot and stable_index(v)
                or type(v) is Builtin and v.name in LIST_BUILTINS and stable_index(v)
                or type(v) is Expr and v.op in LIST_OPERATORS and len(v.args) == 2 and stable_index(v))
           for v in values):
        raise Unsupported('integer-list')
    return target[0], values


def _shared_random_update(dest: Slot, rhs: Operand, symbols: Symbols) -> bool:
    # SET evaluates the RHS once, then reads the destination index again for
    # the write. A scalar RAND draw is safe only for a declared native shared
    # integer vector whose index has no side effects.
    if not (symbols.native and symbols.headers_known and symbols.macro_names is not None
            and symbols.compati_rand is False and type(dest) is Slot and len(dest.indices) == 1):
        return False
    if not _safe_random_expr(rhs):
        return False
    decl = symbols.shared.get(dest.bank)
    if not (decl is not None and decl.name == dest.bank and decl.kind == 'int'
            and decl.size > 0 and not decl.chara and decl.second is None
            and decl.const_values is None):
        return False
    return stable_index(dest) and not any(calls(dest))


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
        if type(axis) is Index:
            # A header offset plus one fully indexed character cell stays live.
            expr = axis.value
            if (symbols.engine_ordered and pos == 1 and type(expr) is Expr and expr.op == '+'
                    and len(expr.args) == 2 and type(expr.args[0]) is int and 0 <= expr.args[0] < size
                    and type(cell := expr.args[1]) is Slot and cell.bank == 'CFLAG'
                    and len(cell.indices) == 2 and all(type(i) is int for i in cell.indices)
                    and cell.indices[0] == dest.indices[0] and 0 <= cell.indices[1] < size):
                live = True
                continue
            if _const_vector_axis(axis.value, symbols):
                live = True
                continue
            # Index(0) and a bare 0 are the same SingleTerm in the native loader.
            if type(axis.value) is not int:
                return False
            axis = axis.value
        if type(axis) is int:
            if not 0 <= axis < (size if pos else 2**31):
                return False
        elif type(axis) is not str or axis not in ARRAYS or axis in symbols.reserved or axis in symbols.macro_names:
            return False
    return live


def _list_bound_proven(condition, raw_index, count: int, size: int, symbols: Symbols) -> bool:
    """Only the rightmost effect-free comparison of the immediately preceding IF."""
    if type(condition) is not Expr:
        return False
    comparison = condition.args[1] if condition.op == '&&' and len(condition.args) == 2 else condition
    if type(comparison) is not Expr or comparison.op not in ('<=', '<', '>=', '>') or len(comparison.args) != 2:
        return False
    left, right = comparison.args
    if comparison.op in ('<=', '<'):
        target, bound = left, right
        bound = bound if comparison.op == '<=' else bound - 1 if type(bound) is int else None
    else:
        target, bound = right, left
        bound = bound if comparison.op == '>=' else bound - 1 if type(bound) is int else None
    value = raw_index.value if isinstance(raw_index, Index) else raw_index
    if (type(target) is not Slot or type(value) is not Slot or target != value
            or len(value.indices) != 1 or type(value.indices[0]) is not int or value.indices[0] != 0
            or is_text(value) or not stable_index(value) or symbols.readonly_integer(value.bank)):
        return False
    if type(bound) is not int or symbols.private.get(value.bank.upper()) != 1:
        return False
    return 0 <= bound and bound + count <= size


def _text_target(bank: str, indices: str, symbols: Symbols) -> Slot:
    if not symbols.headers_known or (not symbols.has_shared(bank) and bank.upper() in symbols.reserved):
        raise Unsupported('text-destination')
    return _write_slot(bank + indices, symbols, string=True)


def _fill_dest(head: str, symbols: Symbols) -> tuple[Slot, FillShape, str]:
    """Resolve one VARSET destination through the declared-family table."""
    bank = head.partition(':')[0]
    kind = declared_kind(bank, symbols)
    if (kind is None or not symbols.headers_known
            or canonical_key(bank) in symbols.reserved and symbols.shared_decl(bank) is None):
        raise Unsupported('fill-target')
    dest = _write_slot(head, symbols, string=kind == 'str')
    shape = fill_shape(dest, symbols)
    if (shape is None or shape.text != (kind == 'str')
            or shape.family == 'chara-row' and type(dest.indices[1]) is not int):
        raise Unsupported('fill-target')
    return dest, shape, kind


def _fill_default(kind: str) -> Operand:
    return Literal('') if kind == 'str' else 0


def _fill_whole(arg: str, symbols: Symbols) -> tuple[str, str | Fill | RowFill]:
    # VARSET with no value: SP_VAR_SET supplies 0/"" and rewrites the whole
    # bank. A character bank rewrites one row, so its implicit TARGET stays.
    dest, shape, kind = _fill_dest(arg.strip(' \t'), symbols)
    default = _fill_default(kind)
    if shape.whole == 'fill':
        if any(type(index) is not int for index in dest.indices):
            raise Unsupported('fill-target')  # Dropping a live axis would swallow its read.
        return 'fill', Fill(dest.bank, default)
    if shape.whole == 'fill-row':
        return 'fill-row', RowFill(dest, default, None, None)
    if shape.whole == 'clear-array':
        if any(type(index) is not int for index in dest.indices):
            raise Unsupported('fill-target')
        return 'clear-array', dest.bank
    raise Unsupported('fill-target')


def _fill_value(arg: str, symbols: Symbols) -> tuple[str, Fill | RowFill]:
    # VARSET target, value: the value binds to the declared element type.
    items = arguments(',' + arg)
    if len(items) != 2:
        raise Unsupported('fill-range')
    # A borrowed vector has no fixed capacity until the caller's frame is live.
    # Bind the whole bank to SP_VAR_SET, never a guessed range or an element.
    if symbols.engine_ordered and symbols.private.get(canonical_key(items[0]), 0) is None:
        bank, kind = _writable_vector(items[0], symbols)
        value = call_value(items[1], symbols)
        if is_text(value) != (kind == 'str'):
            raise Invalid('fill-type')
        return 'fill', Fill(bank, value)
    dest, shape, kind = _fill_dest(items[0].strip(' \t'), symbols)
    value = call_value(items[1], symbols)
    if is_text(value) != (kind == 'str'):
        raise Invalid('fill-type')
    if shape.value == 'fill':
        if any(type(index) is not int for index in dest.indices):
            raise Unsupported('fill-target')
        return 'fill', Fill(dest.bank, value)
    if shape.family == 'matrix':
        # _shared_matrix_clear already owns the only proved explicit zero form.
        raise Unsupported('fill-target')
    return 'fill-row', RowFill(dest, value, None, None)


def _fill_range(head: str, items: list[str], symbols: Symbols) -> RowFill:
    # VARSET target, value, start, end. SP_VAR_SET evaluates end, then start,
    # then the value and rewrites [start, end); the host keeps that order.
    dest, shape, kind = _fill_dest(head, symbols)
    if not shape.bounds:
        raise Unsupported('fill-range')
    value = call_value(items[1], symbols)
    if is_text(value) != (kind == 'str') or not stable_index(value):
        raise Invalid('fill-type')
    start, end = (expression(part, symbols) for part in items[2:4])
    if not all(stable_index(bound) for bound in (start, end)):
        raise Unsupported('fill-range')
    if shape.family != 'chara-row':
        shared = symbols.shared_decl(dest.bank)
        if (shape.family == 'host-vector' and dest.bank not in ORDERED_VECTOR_RANGES
                or not symbols.engine_ordered and (shared is None or shape.text)):
            raise Unsupported('fill-range')
        capacity = vector_capacity(dest, symbols, shape)
        if not capacity:
            raise Unsupported('fill-range')
        if type(start) is int and type(end) is int:
            if not 0 <= start < end <= capacity or end - start > 100000:
                raise Invalid('fill-range')
        elif not shape.text or any(type(n) is int and not 0 <= n <= capacity for n in (start, end)):
            raise Unsupported('fill-range')
    return RowFill(dest, value, start, end)


def _item_slot(name: str, symbols: Symbols) -> Slot:
    name = name.strip(' \t')
    if (symbols.engine_ordered and NAME.fullmatch(name) and type(symbols.private.get(canonical_key(name))) is int
            and canonical_key(name) not in symbols.private_text):
        dest = _write_slot('ITEM:' + name, symbols, update='-=')
        if dest.bank != 'ITEM' or len(dest.indices) != 1 or type(dest.indices[0]) is not Index:
            raise Unsupported('item-target')
        return dest
    if (not name or ':' in name or '\n' in name or '\r' in name or not symbols.headers_known
            or symbols.macro_names is None or name in symbols.reserved
            or name in symbols.macro_names or name in symbols.macros
            or (name.upper() in symbols.private and name.upper() not in symbols.private_text)
            or name in symbols.shared or name.casefold() in symbols.methods):
        raise Unsupported('item-target')
    if 'ITEM' in symbols.private or 'ITEM' in symbols.shared:
        raise Unsupported('item-target')
    if 'ITEM' in symbols.macro_names or 'ITEM' in symbols.macros or 'item' in symbols.methods:
        raise Unsupported('item-target')
    if name.upper() in ARRAYS and name.upper() not in READONLY:
        return _write_slot('ITEM:' + name, symbols, update='-=')
    key = name.upper()
    if (NAME.fullmatch(name) and key in symbols.private_text
            and symbols.private_text[key] == name and name not in symbols.const_text):
        text = slot(name, symbols, string=True)
        if isinstance(text, (Slot, SharedTextSlot)) and is_text(text):
            return Slot('ITEM', (KeywordIndex(text),))
        raise Unsupported('item-target')
    try:
        dest = slot('ITEM:' + name, symbols)
    except (Invalid, Unsupported):
        raise Unsupported('item-target') from None
    if (type(dest) is not Slot or is_text(dest) or len(dest.indices) != 1
            or type(dest.indices[0]) is not int):
        raise Unsupported('item-target')
    return dest


def _array(name: str, symbols: Symbols, *, write: bool = False) -> tuple[str, str]:
    if not symbols.headers_known or not NAME.fullmatch(name):
        raise Unsupported('array-name')
    if symbols.engine_ordered:
        name = symbols.private_text.get(canonical_key(name), name)
    if write and (name in symbols.const_text or symbols.readonly_integer(name)):
        raise Invalid('const-write')
    if (decl := symbols.shared_decl(name)) is not None:
        if decl.chara:
            raise Invalid('character-array')
        return decl.name, decl.kind
    bank = canonical_key(name) if symbols.engine_ordered else name.upper()
    int_vector = symbols.int_vector_bank
    ordered_ref = (symbols.native and symbols.engine_ordered
                   and any(canonical_key(param) == bank for param in symbols.private_parameters))
    if symbols.private.get(bank, 0) is None and not ordered_ref and (int_vector is None or bank != int_vector.upper()):
        raise Invalid('ref-array')
    if bank in symbols.private_text:
        if name != symbols.private_text[bank]:
            raise Invalid('private-spelling')
        return name, 'str'
    if bank in symbols.private:
        if isinstance(symbols.private[bank], tuple):
            raise Invalid('array-dimension')
        return bank_name(name, symbols.private_parameters, ordered=symbols.engine_ordered), 'int'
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


def _clear_array_target(name: str, symbols: Symbols) -> tuple[str, str]:
    if symbols.has_shared(name):
        return _array(name, symbols, write=True)
    bank = canonical_key(name) if symbols.engine_ordered else name.upper()
    if symbols.engine_ordered and type(symbols.private.get(bank)) is tuple:
        if not symbols.headers_known or not NAME.fullmatch(name):
            raise Unsupported('array-name')
        if name in symbols.const_text or symbols.readonly_integer(name):
            raise Invalid('const-write')
        return bank_name(name, symbols.private_parameters, ordered=symbols.engine_ordered), 'int'
    return _array(name, symbols, write=True)


def _shared_matrix_clear(arg: str, symbols: Symbols) -> str | Slot | None:
    """A fixed or simple scalar index has no side effects. Keep computed axes live."""
    if ',' not in arg:
        return None
    items = arguments(',' + arg)
    if len(items) != 2 or items[1].strip(' \t') != '0':
        return None
    head = items[0].strip(' \t')
    bank = head.partition(':')[0]
    decl = symbols.shared_decl(bank)
    if (not symbols.headers_known or decl is None or decl.kind != 'int' or decl.chara
            or decl.second is None or decl.third is not None or decl.const_values is not None or head == bank):
        return None
    try:
        target = _write_slot(head, symbols)
    except (Invalid, Unsupported):
        return None
    if type(target) is not Slot or is_text(target) or target.bank != decl.name:
        return None
    if all(type(i) is int or isinstance(i, Index) and type(i.value) is Slot and i.value.indices == (0,)
           and type(symbols.private.get(i.value.bank.upper())) is int for i in target.indices):
        return target.bank
    return target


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


def _integer_vector_method(params: tuple[Parameter, ...], private,
                           returns: str | None) -> bool:
    if returns != 'int' or len(params) != 2:
        return False
    refs = [d for d in private if isinstance(d, PrivateRef)]
    owned = [d for d in private if isinstance(d, Private)]
    if (len(refs) != 1 or refs[0].text or len(owned) + 1 != len(private)
            or any(d.dynamic or d.const for d in owned)):
        return False
    first, second = params
    if (type(first.dest) is not Slot or first.default is not None
            or first.dest.bank != refs[0].name or first.dest.indices != (0,)):
        return False
    if (type(second.dest) is not Slot or is_text(second.dest)
            or second.dest.indices != (0,) or type(second.default) is not int):
        return False
    match = [d for d in owned if d.name.upper() == second.dest.bank.upper()]
    return (len(match) == 1 and match[0].size == 1
            and not match[0].dynamic and not match[0].const)


def _integer_vector_body(ops: list[Op], params: tuple[Parameter, ...], private) -> bool:
    if not _integer_vector_method(params, private, 'int'):
        return False
    vector = params[0].dest.bank
    owned_names = {d.name.upper() for d in private if isinstance(d, Private)}

    def readable(value, condition: bool = False) -> bool:
        if type(value) is int:
            return True
        if isinstance(value, Index):
            return readable(value.value, condition)
        if isinstance(value, Slot):
            if is_text(value) or len(value.indices) != 1:
                return False
            bank = value.bank.upper()
            if bank != vector.upper() and bank != 'LOCAL' and bank not in owned_names:
                return False
            return readable(value.indices[0], condition)
        if isinstance(value, Expr):
            return (value.op in ('==', '!=', '<', '>', '<=', '>=', '&&', '||', '!',
                                 '+', '-', '*', '/', '%')
                    and 1 <= len(value.args) <= 2
                    and all(readable(arg, condition) for arg in value.args))
        if isinstance(value, Builtin):
            if value.name == 'SUMARRAY':
                if not 1 <= len(value.args) <= 3:
                    return False
                head = value.args[0]
                return (isinstance(head, Slot) and not is_text(head)
                        and head.bank.upper() == vector.upper() and len(head.indices) == 1
                        and readable(head.indices[0], condition)
                        and all(readable(arg, condition) for arg in value.args[1:]))
            if value.name in ('MAX', 'MIN') and len(value.args) == 2:
                return all(readable(arg, condition) for arg in value.args)
            if value.name == 'LIMIT' and len(value.args) == 3:
                return all(readable(arg, condition) for arg in value.args)
            if value.name == 'ABS' and len(value.args) == 1:
                return readable(value.args[0], condition)
            return False
        if isinstance(value, RandomRange):
            return value.low == 0 and readable(value.high, condition)
        return False

    def writable(value) -> bool:
        if type(value) is not Slot or is_text(value) or len(value.indices) != 1:
            return False
        bank = value.bank.upper()
        if bank != vector.upper() and bank != 'LOCAL' and bank not in owned_names:
            return False
        return readable(value.indices[0])

    def counter_ok(value) -> bool:
        return (type(value) is Slot and not is_text(value) and len(value.indices) == 1
                and value.bank.upper() != vector.upper()
                and (value.bank.upper() in owned_names or value.bank.upper() == 'LOCAL')
                and readable(value.indices[0]))

    blocks: list[str] = []
    has_return = False
    for op in ops:
        kind, value = op.kind, op.value
        if kind == 'fill':
            if (not isinstance(value, Fill)
                    or value.bank.upper() not in owned_names | {vector.upper()}
                    or not readable(value.value)):
                return False
        elif kind == 'clear-array':
            if type(value) is not str or value.upper() not in owned_names | {vector.upper()}:
                return False
        elif kind == 'store':
            if (not isinstance(value, Store) or value.operator not in ('=', '+=', '-=')
                    or not writable(value.dest) or not readable(value.value)):
                return False
        elif kind == 'for':
            if (not isinstance(value, Counted) or not counter_ok(value.counter)
                    or not readable(value.start) or not readable(value.limit)
                    or not readable(value.step)):
                return False
            blocks.append('for')
        elif kind == 'next':
            if not blocks or blocks[-1] != 'for':
                return False
            blocks.pop()
        elif kind == 'if':
            if not readable(value):
                return False
            blocks.append('if')
        elif kind in ('elseif', 'else'):
            if not blocks or blocks[-1] != 'if':
                return False
            if kind == 'elseif' and not readable(value):
                return False
        elif kind == 'end':
            if not blocks or blocks[-1] != 'if':
                return False
            blocks.pop()
        elif kind == 'return-method':
            if not readable(value):
                return False
            has_return = True
        else:
            return False
    return not blocks and has_return and ops[-1].kind == 'return-method'


def _ref_leaf_body(ops: list[Op], params: tuple[Parameter, ...], private) -> bool:
    """A single integer REF leaf: SELECTCASE on cell zero returning constants."""
    if (len(params) != 1 or params[0].default is not None
            or type(params[0].dest) is not Slot or params[0].dest.indices != (0,)
            or len(private) != 1 or not isinstance(private[0], PrivateRef)
            or private[0].text or private[0].name != params[0].dest.bank):
        return False
    bank = params[0].dest.bank
    if not ops or ops[0].kind != 'select' or ops[0].value != Slot(bank, (0,)):
        return False
    end = len(ops)
    if ops[-1].kind == 'return-method':
        if type(ops[-1].value) is not int or ops[-1].value != 0:
            return False
        end -= 1
    if end < 2 or ops[end - 1].kind != 'end-select':
        return False
    i = 1
    cases = default = False

    def constant(value) -> bool:
        if type(value) is int:
            return True
        return (isinstance(value, Inclusive) and type(value.low) is int
                and type(value.high) is int)

    while i < end - 1:
        kind = ops[i].kind
        if kind == 'case':
            if default or not ops[i].value or not all(map(constant, ops[i].value)):
                return False
            cases = True
        elif kind == 'default':
            if default:
                return False
            default = True
        else:
            return False
        i += 1
        if i >= end - 1 or ops[i].kind != 'return-method' or type(ops[i].value) is not int:
            return False
        i += 1
    return cases and default and i == end - 1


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


def _ordered_writer_body(private, params, method, returns, symbols: Symbols) -> bool:
    """Ordered ordinary procedures may own multiple REF parameters and locals."""
    if not (symbols.native and symbols.engine_ordered and method is None and returns is None):
        return False
    refs = {d.name for d in private if isinstance(d, PrivateRef)}
    if not refs or not 1 <= len(params) <= ORDERED_ARITY:
        return False
    banks = [p.dest.bank for p in params]
    if len({p.dest for p in params}) != len(params):
        return False
    return ({p.dest.bank for p in params if p.default is None} == refs
            and refs.issubset(set(banks))
            and all(p.dest.indices == (0,) for p in params if p.default is None))


# Preserve bare-name evidence until declarations distinguish REF from cell zero.
class _HeaderText(NamedTuple):
    # Resolve after all private names are known, including later declarations.
    name: str


_NativeParam = tuple[str, int, int | Literal | _HeaderText | None, bool]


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
    role = canonical_key(items[0]) if symbols.engine_ordered else items[0]
    if len(items) == 1 and role in ROLE_PARAMETERS and symbols.headers_known and role not in symbols.reserved:
        return ((role, 0, None, True),)
    slots = set()
    result = []
    reserved = PRIVATE_RESERVED | BUILTINS | SYSTEM_VARIABLES
    for item in items:
        target, sep, source = item.partition('=')
        cell = CELL_NAME if symbols.engine_ordered else r'[^\W\d]\w*'
        match = re.fullmatch(r'(' + cell + r')(?::([0-9]+))?', target.strip())
        if not match or (author and match[1] not in ('ARG', 'ARGS') and bool(sep) != bool(match[2])):
            raise Unsupported('signature')
        digits = match[2] or '0'
        if len(digits) > 19 or (author and not NUMBER.fullmatch(digits)) or int(digits) > 65535:
            raise Invalid('parameter-index')
        bank, index = match[1], int(digits)
        key = canonical_key(bank)
        if symbols.engine_ordered and key in ('ARG', 'ARGS'):
            bank = key
        if bank not in ('ARG', 'ARGS'):
            if (len(items) > (ORDERED_ARITY if symbols.engine_ordered else 17)
                    or key in reserved or bank.upper() in reserved
                    or (not symbols.engine_ordered and bank.casefold() in symbols.methods)
                    or bank.casefold() != bank.lower()):
                raise Unsupported('signature')
        if ((key in symbols.reserved or bank.upper() in symbols.reserved)
                and not (symbols.engine_ordered and symbols.has_shared(bank))):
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
        elif (symbols.engine_ordered and symbols.headers_known and symbols.macro_names is not None
              and (call := re.fullmatch(r'(\w+)\s*\(\s*(0[xX][0-9A-Fa-f]{1,4}|[0-9]{1,5})\s*\)', value))
              and (func := canonical_key(call[1])) in TEXT_DEFAULT_RANGES and func in symbols.builtins
              and func not in symbols.reserved and func not in symbols.macro_names
              and func.casefold() not in symbols.methods and not symbols.has_shared(func)):
            point = int(call[2], 16 if call[2][:2].lower() == '0x' else 10)
            if not any(lo <= point <= hi for lo, hi in TEXT_DEFAULT_RANGES[func]):
                raise Invalid('parameter-default')
            default = Literal(chr(point))
        else:
            default = symbols.constant(value)
            if default is None:
                if not symbols.engine_ordered or not NAME.fullmatch(value):
                    raise Invalid('parameter-default')
                default = _HeaderText(value)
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


def _timed_wait_random(value, ordered: bool) -> bool:
    if type(value) is not Expr or value.op != '+' or len(value.args) != 2:
        return False
    base, product = value.args
    if type(base) is not int or not 0 <= base <= 2147483647:
        return False
    if ordered and type(product) is RandomRange:
        return type(product.low) is int and ordered_bound(product.low) and ordered_bound(product.high)
    if type(product) is not Expr or product.op != '*' or len(product.args) != 2:
        return False
    random, factor = product.args
    if (type(random) is not RandomRange or type(factor) is not int
            or not 0 <= factor <= 2147483647):
        return False
    return (type(random.low) is int and type(random.high) is int
            and 1 <= random.low < random.high <= 2147483647)


def _stable_integer_shape(value) -> bool:
    if type(value) is int:
        return -2147483648 <= value <= 2147483647
    if type(value) is Slot:
        return not is_text(value) and stable_index(value)
    if type(value) is not Expr:
        return False
    if value.op not in ('==', '!=', '<', '>', '<=', '>=', '&&', '||', '!', '+', '-', '*', '/', '%'):
        return False
    if not 1 <= len(value.args) <= 2:
        return False
    return all(_stable_integer_shape(part) for part in value.args)


def _timed_wait_expr(value) -> bool:
    if type(value) is not Expr or value.op != '+' or len(value.args) != 2:
        return False
    live = False
    def term(node) -> bool:
        nonlocal live
        if type(node) is int:
            return 0 <= node <= 2147483647
        if type(node) is Expr and node.op == '+':
            return len(node.args) == 2 and all(map(term, node.args))
        if type(node) is Expr and node.op == '*':
            if len(node.args) != 2:
                return False
            left, factor = node.args
            if type(factor) is not int or not 0 <= factor <= 2147483647:
                return False
            if type(left) is int or not _stable_integer_shape(left):
                return False
            live = True
            return True
        if type(node) is not int and _stable_integer_shape(node):
            live = True
            return True
        return False
    return term(value) and live


def _timed_wait_vector(value: Slot, private, ordered: bool) -> bool:
    if (len(value.indices) != 1 or type(value.indices[0]) is not Index
            or not any(type(d) is Private and d.name.upper() == value.bank.upper()
                       and d.size > 1 and not d.const for d in private)):
        return False
    axis = value.indices[0].value
    if ordered and type(axis) is Slot and axis == Slot('COUNT', (0,)):
        return True
    if type(axis) is not Expr or axis.op != '-' or len(axis.args) != 2:
        return False
    count, step = axis.args
    return (type(step) is int and step == 1 and type(count) is Slot
            and count.bank == 'COUNT' and count.indices == (0,))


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
    prefix_calls: list[Op] = []
    errors: dict[str, Issue] = {}
    blocks: list[Block] = []
    skip: Span | None = None
    single: Span | None = None
    transfer: Span | None = None
    data_block: _PrintData | None = None

    def reject(code: str, at: Span, state: State = State.BLOCKED) -> None:
        if code not in errors or state > errors[code].state:
            if symbols.native and symbols.engine_ordered and not author and not errors:
                prefix_calls.extend(o for o in ops if type(o.value) is Call and o.at.line < at.line)
            errors[code] = Issue(code, at, state)
            ops.clear()

    def bind_parameter() -> None:
        nonlocal pending, params, signature
        if signature:
            specs, signature = signature, ()
            names, pending = pending, ()
            if specs[0][0] in ('TARGET', 'PLAYER'):
                # Only a static ordinary CALL may enter a PLAYER procedure (checked by bind).
                player_proc = ((specs[0][0] == 'PLAYER' or symbols.engine_ordered)
                               and method is None and returns is None
                               and name not in SYSTEM and not SYSTEM_NUMBER.fullmatch(name))
                if private or lengths or (returns != 'int' and not player_proc):
                    reject('signature', header)
                    return
                params = (Parameter(Slot(specs[0][0], (0,)), None),)
                return
            declared = {d.name: d for d in private}
            if symbols.engine_ordered:
                local = {canonical_key(d.name): d.name for d in private}
                specs = tuple((local.get(canonical_key(bank), bank), *rest) for bank, *rest in specs)
                names = tuple(local.get(canonical_key(bank), bank) for bank in names)
            refs = {d.name: d for d in private if isinstance(d, PrivateRef)}
            # A vector's cell zero also needs the fixed-cell gate. The host binds
            # each destination independently; _native_header deduplicates (bank, index).
            indexed = any(isinstance(d := declared.get(bank), Private) and d.size > 1 for bank in names)
            if indexed and not symbols.engine_ordered and (refs or not 2 <= len(specs) <= 17 or len(names) != len(specs)
                            or any(not isinstance(declared.get(bank), Private) or bank.upper() in HOST_FUNCTIONS
                                   or len(bank) > 512 for bank in names)):
                reject('signature', header, State.BLOCKED if author else State.LEGACY)
                return
            ordered_writer = False
            ordered_ref_method = False
            if refs:
                placed = set(names)
                all_refs = refs
                # Only parameter-position REF declarations govern the signature;
                # extra non-parameter locals must be ordinary DYNAMIC vectors.
                refs = {key: decl for key, decl in refs.items() if key in placed}
                spare = all(d.name in placed or type(d) is Private and d.dynamic for d in private)
                extra_owned_ok = all(isinstance(d, Private) and not d.dynamic and not d.const
                                      for d in private if d.name not in placed)
                int_vector = (method is not None and returns == 'int' and symbols.native
                              and symbols.engine_ordered
                              and len(specs) == 2 and len(refs) == 1
                              and specs[0][0] in refs and not refs[specs[0][0]].text
                              and specs[1][0] not in refs
                              and isinstance(declared.get(specs[1][0]), Private)
                              and specs[0][3] and specs[1][1] == 0
                              and (specs[1][3] or author and specs[1][2] == 0)
                              and declared[specs[1][0]].size == 1
                              and not declared[specs[1][0]].dynamic
                              and not declared[specs[1][0]].const
                              and extra_owned_ok)
                ordered_writer = (
                    method is None and returns is None and symbols.native and symbols.engine_ordered
                    and name not in SYSTEM and name not in EVENTS and not SYSTEM_NUMBER.fullmatch(name)
                    and 1 <= len(specs) <= ORDERED_ARITY
                    and all(d.name in placed for d in all_refs.values())
                    and all(isinstance(d, (Private, PrivateText, PrivateMatrix))
                            for d in private if not isinstance(d, PrivateRef))
                    and all(bare and default is None for bank, _, default, bare in specs if bank in refs))
                ordered_ref_method = (
                    method is not None and returns == 'int' and symbols.native and symbols.engine_ordered
                    and len(private) >= 1 and 1 <= len(specs) <= ORDERED_ARITY
                    and all(d.name in placed for d in all_refs.values())
                    and all(isinstance(d, (Private, PrivateText, PrivateMatrix))
                            for d in private if not isinstance(d, PrivateRef))
                    and all(bare and default is None for bank, _, default, bare in specs if bank in refs))
                if not ordered_writer and any(d.rank != 1 for d in all_refs.values()):
                    reject('ref-signature', header)
                    return
                if ordered_writer:
                    valid = True
                elif returns is None and len(refs) == 2:
                    valid = (name not in SYSTEM and not SYSTEM_NUMBER.fullmatch(name)
                             and len(specs) == 2 and all(d.text for d in refs.values())
                             and {p[0] for p in specs} == set(refs) and spare)
                elif returns is None:
                    valid = (name not in SYSTEM and not SYSTEM_NUMBER.fullmatch(name)
                             and len(refs) == 1 and len(specs) in (1, 2)
                             and specs[0][0] in refs and spare
                             and (len(specs) == 1 or (specs[1][1] == 0 and specs[1][2] in (None, 0)
                                  and (specs[1][0] == 'ARG' or isinstance(declared.get(specs[1][0]), Private)))))
                elif returns == 'str':
                    valid = len(refs) == len(specs)
                elif returns == 'int':
                    # Existing mixed roles plus one read-only integer vector leaf.
                    leaf_ref = (method is not None and len(refs) == 1 and len(specs) == 1
                                and specs[0][0] in refs and not refs[specs[0][0]].text
                                and len(private) == 1 and spare)
                    # Only (text REF, integer) -> (string, integer REF).
                    valid = (leaf_ref or int_vector or ordered_ref_method
                             or (returns == 'int' and len(specs) in (2, 3) and len(refs) == len(specs) - 1
                                 and specs[0][0] in refs and refs[specs[0][0]].text
                                 and isinstance(declared.get(specs[1][0]), Private)
                                 and (len(specs) == 2 or specs[2][0] in refs and not refs[specs[2][0]].text)))
                if not valid or any(not bare for bank, _, _, bare in specs if bank in refs):
                    reject('ref-signature', header)
                    return
            bound = []
            for bank, index, default, bare in specs:
                if isinstance(default, _HeaderText):
                    key = canonical_key(default.name)
                    value = symbols.text_constant(default.name)
                    if (value is None or symbols.macro_names is None
                            or key in symbols.macro_names or key.casefold() in symbols.methods):
                        reject('parameter-default', header)
                        return
                    default = Literal(value)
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
                    if symbols.engine_ordered and decl is None:
                        shared = symbols.shared_decl(bank)
                        if (shared is None or shared.kind != 'int' or shared.chara or shared.second is not None
                                or shared.size != 1 or index != 0 or shared.const_values is not None
                                or not symbols.headers_known or symbols.macro_names is None
                                or canonical_key(bank) in symbols.macro_names or bank.casefold() in symbols.methods
                                or author and bare or type(default) not in (int, type(None))):
                            reject('signature', header)
                            return
                        bound.append(Parameter(Slot(shared.name, (0,)), 0 if default is None else default))
                        continue
                    ordinary_dynamic = (returns is None and method is None
                                        and (symbols.engine_ordered or type(default) is int)
                                        and name not in SYSTEM and not SYSTEM_NUMBER.fullmatch(name)
                                        and name not in EVENTS
                                        and not any(isinstance(d, PrivateRef) for d in private)
                                        and all(bank_ not in ('ARG', 'ARGS')
                                                and isinstance(declared.get(bank_), (Private, PrivateText))
                                                and declared[bank_].size == 1
                                                and not declared[bank_].initial
                                                and not declared[bank_].const for bank_ in names))
                    dynamic_parameter = (isinstance(decl, Private) and decl.dynamic
                                         and (returns == 'int' or ordinary_dynamic or ordered_writer)
                                         and decl.size == 1 and not decl.initial and not decl.const
                                         and index == 0
                                         and (ordered_writer and type(default) is int or not any(isinstance(d, PrivateRef) for d in private))
                                         and (default is None or type(default) is int))
                    if ((author and bare) or not isinstance(decl, (Private, PrivateText))
                            or index >= decl.size or decl.const or len(bank) > 512
                            or (not symbols.engine_ordered and ((decl.size != 1 and not indexed)
                                or decl.initial or not text and decl.dynamic and not dynamic_parameter))):
                        reject('signature', header, State.BLOCKED if author else State.LEGACY)
                        return
                    dest = (SharedTextSlot if text else Slot)(bank, (index,))
                if default is None:
                    default = Literal('') if text else 0
                if isinstance(default, Literal) != text:
                    reject('parameter-default', header)
                    return
                bound.append(Parameter(dest, default))
            symbols.private_parameters = tuple(n for n in names if n in declared)
            params = tuple(bound)
            if _integer_vector_method(params, private, returns):
                symbols.int_vector_bank = params[0].dest.bank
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
            if (kind == 'forward' or (kind.startswith('try') and kind not in _SAFE_TRY_CALLS)
                    or kind.startswith(('debug-', 'restart-'))):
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
                            or not re.fullmatch(r'[A-Za-z0-9_＿\u3040-\u30ff\u3400-\u9fff]+', op.value)):
                        return None
                    labels[op.value] = i, depth
        if ((author and refs) or (not author and not refs and len(labels) != 1) or not refs <= labels.keys()
                or not 1 <= len(labels) - len(refs) <= 4
                or len(set(map(str.upper, labels))) != len(labels)
                or len(set(map(str.casefold, labels))) != len(labels)):
            return None
        spare = labels.keys() - refs
        guarded = any(labels[key][1] for key in spare)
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

        # A single unreferenced label without an existing retry transfer may
        # be retained only after proving its complete IF-arm ancestry. The
        # physical bijection above remains the source of truth for the label.
        if (not refs and len(labels) == 1
                and not any(o.kind in LOOPS or o.kind in ('break', 'continue') for o in ops)):
            anchor, = (index for index, _ in labels.values())
            arms = []
            label_path = None
            select_depth = 0
            for i, op in enumerate(ops):
                kind = op.kind
                if (kind in ('forward', 'local-goto') or kind in CATCH_OPS
                        or (kind.startswith('try') and kind not in _SAFE_TRY_CALLS)
                        or kind.startswith(('debug-', 'restart-'))):
                    return None
                if kind == 'select':
                    select_depth += 1
                elif kind == 'end-select':
                    if not select_depth:
                        return None
                    select_depth -= 1
                elif kind in ('if', 'if-flag'):
                    arms.append((i, i))
                elif kind in ('elseif', 'else'):
                    if not arms:
                        return None
                    opening, _ = arms[-1]
                    arms[-1] = (opening, i)
                elif kind == 'end':
                    if not arms:
                        return None
                    arms.pop()
                elif kind == 'local-label':
                    if i != anchor or label_path is not None or not arms or select_depth:
                        return None
                    label_path = tuple(arms)
            if arms or select_depth or label_path is None:
                return None
            result = ops.copy()
            result[anchor] = result[anchor]._replace(kind='local-anchor')
            return _bounded_structure(result)

        if author and not refs and len(labels) == 1:
            # An unused label inside a generated retry DO is not a branch
            # target. Retain its PC and require the actual retry structure.
            index, depth = next(iter(labels.values()))
            if (depth == 1 and sum(o.kind == 'do' for o in ops) == 1
                    and any(o.kind == 'do' for o in ops[:index])
                    and any(o.kind == 'continue' and o.value == 'do' for o in ops)
                    and any(o.kind == 'loop' and o.value == 1 and ops[i - 1].kind == 'break'
                            for i, o in enumerate(ops) if i > index)):
                result = ops.copy()
                result[index] = ops[index]._replace(kind='local-anchor')
                return _bounded_structure(result)

        if not refs and not guarded:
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

        if not author and len(spare) == 1:
            body = ops.copy()
            for key in spare:
                i, _ = labels[key]
                body[i] = body[i]._replace(kind='local-anchor')
            structured = _local_regions(body, symbols)
            if structured is not None:
                return structured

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
        if not author and any(o.kind in ('local-label', 'local-goto') for o in ops):
            guarded = unused_anchor(stop)
            if guarded is not None:
                return guarded
        index = None
        depth = 0
        for i, op in enumerate(ops):
            kind = op.kind
            if (kind in ('local-goto', 'forward') or kind.startswith('debug-')
                    or (kind.startswith('try') and kind not in _SAFE_TRY_CALLS)
                    or (kind.startswith('restart-') and kind != 'restart-procedure')):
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
                or any(ord(c) > 0xffff or not (c.isalpha() or c.isdecimal() or c in ('_', '\uFF3F'))
                       for c in label.value)):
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
        # Resolve the entire function before any legacy structural lowering can
        # remove a declaration or turn a GOTO into a synthetic loop.
        restart = next((o for o in ops if o.kind in RESTART_WORDS), None)
        ordered = symbols.native and symbols.engine_ordered and symbols.headers_known
        native_local_ops = any(op.kind in ('local-point', 'local-edge') for op in ops)
        dollar = ordered and (native_local_ops or not author and transfer is not None)
        if not errors and (dollar or ordered and restart):
            bound = bind_local(ops, symbols, numbered=bool(SYSTEM_NUMBER.fullmatch(name)),
                               writer=any(isinstance(d, PrivateRef) for d in private))
            if bound is None:
                if transfer:
                    reject('unsupported-transfer', transfer)
                else:
                    reject('restart-context', restart.at)
            else:
                ops[:] = bound
        if restart and returns != 'int':
            if ordered and not method:
                if any(o.kind.startswith('try') and o.kind not in _SAFE_TRY_CALLS | CATCH_OPS for o in ops):
                    reject('restart-context', restart.at)
            elif (any(o.kind.startswith(('try', 'debug-')) for o in ops)
                  or SYSTEM_NUMBER.fullmatch(name) and (transfer or any(o.kind in LOOPS for o in ops))):
                reject('restart-context', restart.at)
        return_kind = 'return-text-method' if returns == 'str' else 'return-method'
        if transfer:
            structured = None
            has_ref = any(isinstance(d, PrivateRef) for d in private)
            if native_local_ops or dollar and (restart or method or has_ref or any(
                    o.kind in CATCH_OPS or o.kind == 'begin' and o.value in ORDERED_SCENES
                    or o.kind == 'case' and any(type(v) is Expr and v.op in LOGICAL for v in o.value)
                    or o.kind in LOCAL_KINDS and ('「' in o.value
                        or canonical_key(o.value) in symbols.private or canonical_key(o.value) in symbols.reserved)
                    for o in ops)):
                if (not errors and ordered and not (method and restart) and (not has_ref or _ordered_writer_body(
                        private, params, method, returns, symbols))):
                    structured = _native_local(ops, symbols)
            elif method:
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
                # Legacy RESTART may coexist only with verified forward edges.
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
                if structured is None and symbols.native:
                    if not restart or (not any(o.kind in ('local-goto', 'forward') for o in ops)
                                       and any(o.kind == 'local-label' for o in ops)):
                        structured = isolated_anchor(stop)
                    if structured is None and not author:
                        structured = _local_regions(ops, symbols)
                        if structured is None:
                            structured = case_transfers(stop)
                if (structured is None and not restart and name not in EVENTS
                        and not any(isinstance(d, PrivateRef) for d in private)
                        and (not author or physical_lines[transfer.line - 1].lstrip().startswith(('重试定点 ', '重试转往 ')))):
                    structured = _local_retry(ops, symbols)
            if structured is None and dollar and not errors and not restart and not has_ref:
                structured = _native_local(ops, symbols)
            if structured is None:
                reject('unsupported-transfer', transfer)
            else:
                ops[:] = structured
            transfer = None
        empty_candidate = pure_body and not author and not ops and not errors
        if not ops and not errors and not (method and symbols.native):
            # Process.ScriptProc ends a label at the next label or EOF, including
            # empty system/event entries; the marker emits no instruction.
            if (name and not author and not method
                    and (symbols.native or name not in SYSTEM and not SYSTEM_NUMBER.fullmatch(name))):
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
            ordered_writer = _ordered_writer_body(private, params, method, returns, symbols)
            ordered_ref_method = (method is not None and returns == 'int'
                                  and symbols.native and symbols.engine_ordered)
            if (not params or lengths and not ordered_writer and not ordered_ref_method or not (
                    ordered_writer or ordered_ref_method
                    or not method and returns is None and _writer_extent(ops, params, symbols=symbols)
                    or returns == 'str' and all(p.default is None for p in params) and _ref_debug_body(ops, private)
                    or returns == 'int' and (
                        _integer_vector_body(ops, params, private) if _integer_vector_method(params, private, returns)
                        else _ref_leaf_body(ops, params, private) if len(params) == 1
                        else _ref_integer_body(ops, params, private)))):
                reject('ref-body', header)
        units.append(Unit(name, header, tuple(ops), tuple(errors.values()), params, tuple(private), method,
                          source_name, returns, empty_candidate, adapted_return,
                          lengths.get('#LOCALSIZE'), lengths.get('#LOCALSSIZE'), tuple(prefix_calls)))
        prefix_calls.clear()
        lengths.clear()
        tcvar_owners.clear()
        symbols.int_vector_bank = None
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
        if symbols.engine_ordered and not author:
            token = canonical_key(token)
        key = AUTHOR.get(token, '') if author else token.upper()
        if author and symbols.native and key == 'INTEGER_LIST_STORE':
            bind_parameter()
            fields = arguments(',' + arg)
            if len(fields) < 2:
                raise Invalid('integer-list')
            dest = _write_slot(fields[0].strip(' \t'), symbols)
            if symbols.engine_ordered:
                op = Op('integer-list-store', _ordered_integer_list(dest, fields[1:], symbols, lengths), at)
            else:
                fixed = tuple(_static_integer(part, symbols) for part in fields[1:])
                target = _integer_list_target(dest, symbols)
                if (None in fixed or target is None or not 2 <= len(fixed) <= min(target[1], 65536)):
                    raise Unsupported('integer-list')
                op = Op('integer-list-store', (target[0], fixed), at)
            if not errors:
                ops.append(op)
            return
        if symbols.native and not author and key == 'VARSET':
            trimmed_arg = arg.rstrip(' \t')
            if trimmed_arg.endswith(','):
                bare_arg = trimmed_arg[:-1].rstrip(' \t')
                if NAME.fullmatch(bare_arg):
                    arg = bare_arg
            if symbols.engine_ordered and canonical_key(arg) in ('LOCALS', 'ARGS'):
                arg = canonical_key(arg)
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
            if symbols.engine_ordered and not author and (extent := symbols.constant(number)) is not None:
                number = str(extent)
            if (name in EVENTS or ops or single or blocks or key in lengths or not NUMBER.fullmatch(number)
                    or not 1 <= int(number) <= 65536):
                raise Invalid('local-size')
            lengths[key] = int(number)
            return
        if symbols.native and key in EVENT_PREFIX:
            priority = key == '#PRI'
            event = (symbols.engine_ordered and name in EVENTS) if priority else source_name == 'EVENTEND'
            if (arg or method or params or private or lengths or ops or single or blocks or transfer
                    or not event):
                raise Invalid('priority' if priority else 'later')
            if not errors:
                ops.append(Op(EVENT_PREFIX[key][0], None, at))
            return
        if key in ('#DIM', '#FUNCTION') or (symbols.native and key in ('#FUNCTIONS', '#DIMS')):
            if key in ('#FUNCTION', '#FUNCTIONS'):
                if ops or single or blocks:
                    raise Invalid('late-declaration')
            elif ((ops and not (len(ops) == 1 and ops[0].kind in ('event-later', 'event-priority')))
                    or single or blocks):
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
            ref = re.fullmatch(r'(?ai:REF)[ \t]+([^\W\d]\w*)(?P<dims>[ \t]*(?:,[ \t]*0?)*)', left)
            rank = ref_rank(ref.group('dims')) if ref is not None else None
            if rank == 1 and not symbols.engine_ordered and ref.group('dims').strip().endswith(','):
                rank = None
            if symbols.native and rank is not None:
                # ff3ce7e: omitted size and a single ,0 both yield a rank-one
                # reference. Emuera counts the comma even when the slot is empty,
                # so `, , ` is the rank-two spelling of `,0,0`.
                spelling = ref[1]
                bank = canonical_key(spelling)
                if symbols.engine_ordered:
                    spelling = bank_name(spelling, pending, ordered=True)
                if (sep or spelling not in pending or len(spelling) > 512 or not symbols.headers_known
                        or bank in symbols.private or bank in HOST_FUNCTIONS or spelling.casefold().upper() in HOST_FUNCTIONS
                        or bank in symbols.reserved or spelling in symbols.shared or bank in symbols.macros):
                    raise Invalid('ref-declaration')
                if rank == 2 and not (symbols.engine_ordered and method is None and not text_decl):
                    raise Invalid('matrix-size')
                symbols.private[bank] = None if rank == 1 else (1_000_000, 1_000_000)
                if text_decl:
                    symbols.private_text[bank] = spelling
                private.append(PrivateRef(spelling, text_decl, at, rank))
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
            bank = canonical_key(dim[2]) if symbols.engine_ordered else dim[2].upper()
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
                        or (dim[2].casefold() in symbols.methods and not own_table and not symbols.engine_ordered)
                        or len(dim[2]) > 512 or (dynamic and sep and not symbols.engine_ordered)):
                    raise Invalid('private-text-declaration')
                if symbols.engine_ordered and dynamic and dim[3] and sep:
                    # Only one trailing separator; arguments() still rejects any hole.
                    initial = initial.rstrip(' \t').removesuffix(',')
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
            spelling = bank_name(dim[2], pending, ordered=symbols.engine_ordered)
            if (symbols.native and second is None and not const
                    and bank not in SYSTEM_VARIABLES | PRIVATE_RESERVED | HOST_FUNCTIONS
                    and dim[2].casefold().upper() not in SYSTEM_VARIABLES | PRIVATE_RESERVED | HOST_FUNCTIONS):
                tcvar_owners.add(dim[2])
            if second is not None:
                if (dynamic and not symbols.engine_ordered or size * second > 1_000_000
                        or bank in SYSTEM_VARIABLES | PRIVATE_RESERVED | BUILTINS
                        or dim[2].casefold() in symbols.methods or len(spelling) > 512):
                    raise Invalid('private-matrix')
                symbols.private[bank] = (size, second)
                private.append(PrivateMatrix(spelling, size, dynamic, at, second))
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
                    if symbols.native and not author and const and re.fullmatch(r'0[xX][0-9a-fA-F]{1,16}', item):
                        number = expression(item, symbols)
                        if type(number) is not int or not 0 <= number < 2**63:
                            raise Unsupported('private-initial')
                    else:
                        number = _static_integer(item, symbols)
                        if (number is None and symbols.native and symbols.engine_ordered and not author and const
                                and (mask := re.fullmatch(MASK_COUNT, item))
                                and (bits := symbols.constant(mask[1])) is not None and 0 <= bits <= 62):
                            number = (1 << bits) - 1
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
        if method and (key in ('CALL', 'JUMP', 'TRYCALL', 'TRYJUMP', 'TRY_ORIGINAL_NAME', 'RETURN', 'WAIT', 'WAITANYKEY', 'FORCEWAIT', 'INPUT', 'INPUTS')
                       or key in COLUMN_OUTPUT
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
        if (symbols.native and symbols.engine_ordered and not author and not method and top
                and top.kind == 'select' and top.text_selector is False and not top.fallback
                and not single and not debug_statement and not arg.strip()):
            if key == '[IF_DEBUG]' and at.line < len(physical_lines) and re.fullmatch(
                    r'(?ai:CASE)[ \t]+[0-9]+', physical_lines[at.line].strip(' \t\r')):
                # The entire sibling arm is conditional, not the previous arm's tail.
                for n in range(at.line + 1, len(physical_lines)):
                    body = physical_lines[n].strip(' \t\r')
                    if body == '[ENDIF]':
                        following = next((q.strip(' \t\r') for q in physical_lines[n+1:]
                                          if q.strip(' \t\r') and not q.lstrip(' \t').startswith(';')), '')
                        if not re.match(r'(?ai:CASE|CASEELSE|ENDSELECT)\b', following):
                            break
                        top.debug_case_end = n + 1
                        return
                    if body and (body.startswith((';!;', ';#;')) or not body.startswith(';')
                                 and not DEBUG_ARM_BODY.fullmatch(body)):
                        break
                raise Invalid('debug-boundary')
            if key == '[ENDIF]' and top.debug_case_end == at.line:
                top.debug_case_end = None
                return
        if symbols.native and key in ('[IF_DEBUG]', '[ENDIF]'):
            # A preprocessor section cannot split a SIF, an arm, a data list,
            # a declaration or a local jump. Keep a distinct runtime guard.
            if single or arg.strip():
                raise Invalid('debug-boundary')
            ordered_debug = symbols.engine_ordered and (not debug_statement or paired)
            if transfer and not ordered_debug:
                # Defer only standalone, physical root markers to the proof
                # in finish. No synthetic ;#; guard or branch may enter here.
                if (author or method or debug_statement or errors
                        or physical_lines[at.line - 1].removesuffix('\r').strip(' \t') != key
                        or (bool(blocks) if key == '[IF_DEBUG]' else len(blocks) != 1 or top.kind != 'debug')):
                    raise Invalid('debug-boundary')
            if key == '[IF_DEBUG]':
                if not ordered_debug:
                    # A comment-only section in an IF arm emits no operations in
                    # either mode. Reject any statement before the closing marker.
                    if not author and returns == 'int' and blocks and all(b.kind == 'if' for b in blocks):
                        blocks.append(Block('empty-debug', at))
                        return
                    # In a single IF arm only the paired expansion or its exact draft may enter.
                    direct_guard = (not debug_statement and not author and at.line + 1 < len(physical_lines)
                                    and re.match(r'(?ai:CALL)[ \t]+', physical_lines[at.line].lstrip(' \t'))
                                    and physical_lines[at.line + 1].strip(' \t\r') == '[ENDIF]')
                    pair_arm = len(blocks) == 1 and top.kind == 'if' and not method and (paired or author or direct_guard)
                    if blocks and not pair_arm:
                        if len(blocks) == 1 and top.kind == 'for' and not method and not debug_statement and not transfer:
                            pass
                        else:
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
                simple_call = (not errors and len(ops) >= 2 and ops[-2].kind == 'debug-if'
                               and ops[-2].at == top.at and ops[-1].kind == 'call'
                               and at.line == ops[-1].at.line + 1 == top.at.line + 2)
                if not ordered_debug and author and not simple_call and not errors and len(blocks) == 2 and blocks[0].kind == 'if':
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
        if symbols.native and key == 'STRDATA':
            if single or method and not symbols.engine_ordered:
                raise Unsupported('print-data-header')
            target = arg.strip(' \t')
            if not target and symbols.engine_ordered:
                target = 'RESULTS:0'
            if not target:
                raise Invalid('assignment')
            dest = _write_slot(target, symbols, string=True)
            if symbols.engine_ordered and (len(dest.indices) != 1 or symbols.private.get(canonical_key(dest.bank), 0) is None):
                raise Invalid('destination')
            data_block = _PrintData('string-data-groups', at, dest)
            return
        if (symbols.native and symbols.engine_ordered and (key == 'INDEXED_DISPLAY' if author else
                key == 'PRINTFORMS' and re.match(r'(?ai:STR):『', arg.lstrip(' \t')))):
            value = call_value(arg.strip(' \t'), symbols)
            if not (type(value) is Slot and value.bank == 'STR' and len(value.indices) == 1
                    and type(axis := value.indices[0]) is Index and type(axis.value) is Slot
                    and axis.value.indices == (0,) and axis.value.bank.startswith('『')
                    and symbols.private.get(axis.value.bank) == 1 and not is_text(axis.value)):
                raise Unsupported('unsupported-output')
            if not errors:
                ops.append(Op(INDEXED_DISPLAY[0], value, at))
            return
        if symbols.native and symbols.engine_ordered and (key in OUTPUT or key in SECOND_FORMAT):
            if not errors:
                ops.append(_ordered_output(key, arg, symbols, author, at))
            return
        if symbols.native and key in COLUMN_OUTPUT:
            if not errors:
                ops.append(Op(COLUMN_OUTPUT[key], arg, at))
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
                                      ordinary=key in ('PRINTFORM', 'PRINTFORML', 'PRINTFORMW'),
                                      import_context=key if not author and key == 'PRINTFORMDW' else '')
                except Unsupported:
                    if not author and symbols.native and symbols.engine_ordered and key == 'PRINTFORMW':
                        for missing in symbols.absent_display:
                            if not _index_shadowed(missing, symbols) and MISSING_DISPLAY[missing].fullmatch(arg):
                                # The native parser fails before it prints or waits. Do not
                                # invent a caption or evaluate a different function instead.
                                ops.append(Op('throw', f'"{missing}"は解釈できない識別子です', at))
                                return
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
                if symbols.engine_ordered:
                    bank = symbols.private_text.get(canonical_key(bank), bank)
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
                post = re.fullmatch(r':\(\s*(\w+)\s*\+\+\s*\)', indices)
                if post and symbols.engine_ordered and not method and operator == '=':
                    refs = {canonical_key(d.name): d for d in private if isinstance(d, PrivateRef) and d.rank == 1}
                    dest_ref = refs.get(canonical_key(bank))
                    counter = refs.get(canonical_key(post[1]))
                    if not dest_ref or not dest_ref.text or not counter or counter.text:
                        raise Invalid('ref-write')
                    target = SharedTextSlot(dest_ref.name, (PostIncrementIndex(Slot(counter.name, (0,))),))
                elif writer and (operator == '=' or source):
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
                    value = formatted(rhs.removeprefix(' ') if author else rhs, symbols, trim=not author,
                                      import_context='CSTR' if not author and target.bank == 'CSTR' else '')
                    kind = 'text-store'
                else:
                    text = rhs.strip(' \t')
                    # SET array evaluates the RHS before copying only the supplied
                    # cells. Expansion is equivalent only for independent literals
                    # and a fixed, in-bounds destination (no live indices).
                    if (symbols.engine_ordered and operator == "'=" and ',' in text
                            and len(items := arguments(',' + text)) > 1):
                        decl = symbols.shared_decl(target.bank)
                        if (decl and not decl.chara and decl.kind == 'str' and decl.second is not None
                                and decl.third is None and len(target.indices) == 2 and all(type(i) is int for i in target.indices)):
                            if (len(items) > min(65536, decl.second - target.indices[-1])
                                    or not all(QUOTED.fullmatch(item) for item in items)):
                                raise Unsupported('text-list')
                            values = tuple(item[1:-1] for item in items)
                        elif target.bank == 'LOCALS' and type(target.indices[0]) is int and not text.startswith(('"', '@"')):
                            if len(items) > min(65536, lengths.get('#LOCALSSIZE', 100) - target.indices[0]):
                                raise Unsupported('text-list')
                            values = tuple(call_value(item, symbols) for item in items)
                            if not all(type(v) is Builtin and v.name == 'TOSTR' and stable_index(v) for v in values):
                                raise Unsupported('text-list')
                        else:
                            values = None
                        if values is not None:
                            if not errors:
                                ops.append(Op('text-list-store', (target, values), at))
                            return
                    if (operator == "'=" and (text.startswith('"') or text.startswith('@"'))
                            and ',' in text and len(target.indices) == 1
                            and (not author or isinstance(target.indices[0], Index) or '@"' in text)):
                        items = arguments(',' + text)
                        if len(items) > 1:
                            raw_index = target.indices[0]
                            key = bank.upper()
                            if all(QUOTED.fullmatch(item) for item in items):
                                if type(raw_index) is int:
                                    if key in symbols.private_text:
                                        size = symbols.private[key]
                                        if type(size) is not int or raw_index < 0 or raw_index + len(items) > size:
                                            raise Unsupported('text-list')
                                        dests = [SharedTextSlot(target.bank, (raw_index + offset,))
                                                 for offset in range(len(items))]
                                    elif bank == 'LOCALS':
                                        capacity = lengths.get('#LOCALSSIZE', 100)
                                        if (type(capacity) is not int
                                                or raw_index < 0 or raw_index + len(items) > capacity):
                                            raise Unsupported('text-list')
                                        dests = [Slot('LOCALS', (raw_index + offset,)) for offset in range(len(items))]
                                    else:
                                        raise Unsupported('text-list')
                                    if not errors:
                                        for dest, item in zip(dests, items):
                                            ops.append(Op('string-store', TextStore(dest, Literal(item[1:-1])), at))
                                    return
                                # A live start can only use the host's atomic one-shot
                                # SpSetArrayArgument write when the immediately preceding
                                # IF proves the whole literal run stays in this vector.
                                if (key in symbols.private_text
                                        and not any(k.upper() == key for k in symbols.const_text)):
                                    size = symbols.private.get(key)
                                    parameter = any(k.casefold() == bank.casefold() for k in symbols.private_parameters)
                                    previous = ops[-1] if ops else None
                                    top = blocks[-1] if blocks else None
                                    if (type(size) is int and not parameter and previous is not None
                                            and previous.kind == 'if' and top is not None and top.kind == 'if'
                                            and top.at == previous.at
                                            and _list_bound_proven(previous.value, raw_index, len(items), size, symbols)):
                                        if not errors:
                                            ops.append(Op('text-list-store',
                                                          (target, tuple(item[1:-1] for item in items)), at))
                                        return
                                raise Unsupported('text-list')
                            values = []
                            for item in items:
                                if QUOTED.fullmatch(item):
                                    values.append(item[1:-1])
                                elif (item.startswith('@"') and item.endswith('"')
                                      and _quoted_end(item, 0) == len(item)):
                                    form = formatted(item[2:-1], symbols)
                                    if not isinstance(form, Format) or any(calls(form)):
                                        raise Unsupported('text-list')
                                    values.append(form)
                                else:
                                    raise Unsupported('text-list')
                            if type(raw_index) is not int:
                                raise Unsupported('text-list')
                            if key in symbols.private_text:
                                if any(k.upper() == key for k in symbols.const_text):
                                    raise Unsupported('text-list')
                                size = symbols.private.get(key)
                                capacity = size if type(size) is int else -1
                            elif bank == 'LOCALS':
                                capacity = lengths.get('#LOCALSSIZE', 100)
                            else:
                                raise Unsupported('text-list')
                            if (type(capacity) is not int or raw_index < 0
                                    or raw_index + len(values) > capacity):
                                raise Unsupported('text-list')
                            if not errors:
                                ops.append(Op('text-list-store', (target, tuple(values)), at))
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

        # Native form commands consume through EOL, including trailing spaces.
        if not (symbols.native and symbols.engine_ordered and (key == 'DRAWLINEFORM' or key in FORM_COMMANDS)):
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
            # A declared integer CONST is a fixed name fragment, never a live read.
            constant_form = False
            if (not fixed and not author and key == 'CALLFORM' and symbols.native and symbols.engine_ordered
                    and (suffix := re.fullmatch(r'(\w+)\{(\w+)\}([ \t]*(?:[(,].*)?)', arg))
                    and (number := symbols.constant(suffix[2])) is not None and number >= 0
                    and expression(suffix[2], symbols) == number):
                fixed = fixed_target(suffix[1] + str(number) + suffix[3])
                constant_form = fixed is not None
            if not fixed:
                if symbols.native and (key in ('CALLFORM', 'TRYCALLFORM') or catching) and arg:
                    # A literal TRYCCALLFORM still has both native catch links.
                    # Do not reduce it to an ordinary TRY or evaluate its arguments.
                    literal = fixed_target(arg) if symbols.engine_ordered and key == 'TRYCCALLFORM' else None
                    if literal and arg.startswith(literal[0]) and arg[len(literal[0]):].lstrip(' \t') == literal[1]:
                        form, tail = Format((literal[0],)), literal[1]
                    else:
                        try:
                            form, tail = _form_parts(arg, symbols)
                        except Unsupported:
                            form = None
                    if form is not None:
                        kind = 'try-catch-form' if catching else 'try-form'
                        parts = form.fragments
                        one_int = (len(parts) == 2 and type(parts[1]) is Slot and not is_text(parts[1])
                                   and len(parts[1].indices) == 1 and stable_index(parts[1]))
                        shared_decl = (symbols.shared.get(parts[1].bank)
                                       if len(parts) == 2 and type(parts[1]) is Slot else None)
                        shared_int = (shared_decl and shared_decl.kind == 'int' and not shared_decl.chara
                                      and shared_decl.second is None and shared_decl.const_values is None)
                        required = (_required_form(parts, tail, symbols, private)
                                    if symbols.engine_ordered and key == 'CALLFORM' else None)
                        if required:
                            kind = required
                        elif (key == 'CALLFORM' and not tail and one_int
                                and isinstance(parts[0], str) and NAME.fullmatch(parts[0])
                                and ((parts[1] == Slot('LOCAL', (0,))
                                      and arg == parts[0] + ('{LOCAL:0}' if author else '{LOCAL}'))
                                     or isinstance(parts[1].indices[0], Index) and (shared_int
                                         or type(symbols.private.get(parts[1].bank.upper())) is int)
                                     or symbols.engine_ordered and shared_int and shared_decl.size == 1
                                         and parts[1].indices == (0,))):
                            kind = 'call-form'
                        elif (key == 'CALLFORM' and not tail and len(parts) == 3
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
                            pair = (symbols.engine_ordered and kind == 'call-compound' and len(items) == 2
                                    and isinstance(parts[0], str) and tail.startswith('('))
                            if not pair and kind in ('call-compound', 'try-catch-jump-form'):
                                if not tail.startswith('(') or len(items) != (3 if kind == 'call-compound' else 1):
                                    raise Invalid('arity')
                            elif not 1 <= len(items) <= 256:
                                raise Invalid('arity')
                            if pair or (symbols.engine_ordered and (key in ('TRYCCALLFORM', 'TRYCALLFORM')
                                        or key == 'CALLFORM' and kind == 'call-form' and len(items) == 1
                                        and len(parts) == 2 and type(parts[1]) is Slot and not is_text(parts[1]))
                                        and len(items) in (1, 2) and tail.startswith('(')
                                        and all(canonical_key(item.strip()) in symbols.private_text for item in items)):
                                parsed = [_bare_ordered_actual(item, symbols, private, call_value) for item in items]
                                if all(bare and is_text(a) for a, bare in parsed):
                                    value = FormCall(form, BareActuals((a for a, _ in parsed), range(len(items))))
                                elif pair:
                                    raise Invalid('ref-argument')
                                else:
                                    value = FormCall(form, tuple(a for a, _ in parsed))
                            else:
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
            if constant_form:
                exact_target = None  # Resolve like an ordinary ordered CALL, including REF positions.
        anchor = author and symbols.native and key == 'LOCAL_ANCHOR'
        case_edge = author and symbols.native and key in ('CASE_POINT', 'CASE_GOTO')
        if case_edge and method:
            raise Invalid('unsupported-transfer')
        retry = author and symbols.native and key in ('RETRY_POINT', 'RETRY_EDGE')
        if retry and method:
            raise Invalid('unsupported-transfer')
        native_edge = author and symbols.native and key in ('NATIVE_POINT', 'NATIVE_EDGE')
        if native_edge and method and any(isinstance(d, PrivateRef) for d in private):
            raise Invalid('unsupported-transfer')
        if case_edge or anchor or retry or native_edge or not author and (key == 'GOTO' or line.startswith('$')):
            if anchor and (method or transfer and not physical_lines[transfer.line - 1].lstrip(' \t').startswith('局部标记')
                           or blocks and not (len(blocks) == 1 and blocks[0].kind == 'do'
                                              or any(b.kind == 'if' for b in blocks))):
                raise Invalid('unsupported-transfer')
            label = (anchor or (case_edge and key == 'CASE_POINT') or (retry and key == 'RETRY_POINT')
                     or (native_edge and key == 'NATIVE_POINT') or line.startswith('$'))
            target = line[1:] if line.startswith('$') else arg
            if label and symbols.native:
                # LogicalLineParser passes the remainder after '$' to Analyse.
                target = target.lstrip(' \t')
            if method and not native_edge and not (
                    symbols.engine_ordered
                    and not any(isinstance(d, PrivateRef) for d in private)):
                # Only a single native SIF GOTO from and to the empty stack.
                # No unguarded jump, backward edge, second jump or arm crossing.
                if (not symbols.native or blocks or (label and not transfer)
                        or not label and (not single or transfer)):
                    raise Invalid('unsupported-transfer')
            ordered_local = symbols.native and symbols.engine_ordered and (not author or native_edge)
            if ((label and single) or not symbols.headers_known
                    or (local_key(target, symbols) is None if ordered_local else
                        not re.fullmatch(r'(?:[^\W\d]|＿)[\w＿]*' if symbols.native and not case_edge else r'[^\W\d]\w*',
                                         target, 0 if symbols.native else re.ASCII)
                        or target.upper() in symbols.reserved or target.upper() in symbols.private)):
                raise Invalid('unsupported-transfer')
            transfer = transfer or at
            if native_edge:
                op = Op('local-point' if label else 'local-edge', target, at)
            elif case_edge:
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
                    if key == 'SIF' and symbols.engine_ordered and not author and arg.endswith(','):
                        fields = _source_arguments(',' + arg)
                        if len(fields) != 1 or not fields[0]:
                            raise Invalid('arity')
                        arg, = fields
                    post = (re.fullmatch(r'(\w+(?::[0-9]+)+)[ \t]*\+\+(?:[ \t]*==[ \t]*([0-9]+))?', arg)
                            if symbols.engine_ordered and '++' in arg else None)
                    if post:
                        cell = _write_slot(post[1], symbols)
                        if (len(cell.indices) != POSTFIX_AXES.get(cell.bank) or cell.bank in symbols.private
                                or symbols.has_shared(cell.bank) or cell.bank in symbols.reserved
                                or not all(type(i) is int for i in cell.indices)):
                            raise Unsupported('postfix')
                        cond = PostGuard(cell, expression(post[2], symbols) if post[2] else None)
                    elif key == 'SIF' or author and key == 'IF' or (symbols.engine_ordered and 'ITEMPRICE' in arg.upper()):
                        cond = price_read(arg, symbols, comparison=True, author=author, private_limits=price_limits)
                    else:
                        cond = expression(arg, symbols, author_condition=author, guard=True)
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
            values = case_values(arg, top.text_selector, symbols, author=author)
            if top.debug_case_end or author and token == '调试取值':
                if (not symbols.engine_ordered or method or top.text_selector is not False
                        or len(values) != 1 or type(values[0]) is not int or values[0] < 0):
                    raise Invalid('debug-boundary')
                values = (DebugCase(values[0]),)
            op = Op('case', values, at)
        elif author and key == 'FALLTHROUGH':
            if arg or method or ops or blocks or single or not symbols.native and (name in SYSTEM or SYSTEM_NUMBER.fullmatch(name)):
                raise Invalid('invalid-fallthrough')
            op = Op('fallthrough', 0, at)
        elif key in ('FOR', 'REPEAT'):
            if (key == 'FOR' and symbols.native and not author and 'VARSIZE' in arg
                    and symbols.headers_known and symbols.macro_names is not None
                    and 'VARSIZE' in symbols.builtins and 'VARSIZE' not in symbols.private):
                fields = arguments(',' + arg.rstrip(' \t').removesuffix(','))
                extent = len(fields) in (3, 4) and re.fullmatch(
                    r'VARSIZE\([ \t]*"([^\W\d]\w*)"[ \t]*(?:,[ \t]*0[ \t]*)?\)', fields[2])
                if extent:
                    vector = extent[1]
                    decl = next((d for d in private if type(d) is PrivateText and d.name == vector), None)
                    # Only the FOR limit may use the fixed extent of a mutable text vector.
                    if (decl and not decl.dynamic and vector not in symbols.private_parameters
                            and symbols.private_text.get(vector.upper()) == vector
                            and symbols.private.get(vector.upper()) == decl.size
                            and not any(s.upper() in symbols.macro_names or s.upper() in symbols.macros
                                        or s.upper() in symbols.reserved or s.upper() in symbols.constant_keys
                                        or s in symbols.constants or s.casefold() in symbols.methods
                                        or any(k.casefold() == s.casefold() for k in symbols.shared)
                                        for s in ('VARSIZE', vector))):
                        arg = ', '.join((*fields[:2], str(decl.size), *fields[3:]))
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
        elif (symbols.native and symbols.engine_ordered and key == 'SETCOLOR'
              and len(components := arguments(',' + arg)) == 3
              and not all(INTEGER.fullmatch(part) for part in components)):
            op = Op('foreground-rgb', _output_integers(arg, symbols, True), at)
        elif key in ('SETCOLOR', 'SETBGCOLOR'):
            value = symbols.constant(arg) if symbols.native else None
            if value is not None:
                value = color(str(value), native=True)
            elif symbols.native and ('(' in arg or re.fullmatch(r'[^\W\d]\w*(?::\w+)*', arg)
                                     or key == 'SETCOLOR' and '?' in arg):
                value = expression(arg, symbols)
                if not (isinstance(value, (Builtin, StyleRead, Method, Slot)) or
                        symbols.engine_ordered and key == 'SETCOLOR' and type(value) is Expr and not is_text(value) or
                        key == 'SETCOLOR' and not method and type(value) is Choice
                        and _foreground_choice(value, symbols)):
                    raise Unsupported('color-value')
            else:
                value = color(arg, native=symbols.native, background=key == 'SETBGCOLOR')
            op = Op('foreground' if key == 'SETCOLOR' else 'background', value, at)
        elif symbols.native and symbols.engine_ordered and key == 'FONTSTYLE' and arg and not NUMBER.fullmatch(arg):
            mask = _output_integers(arg, symbols, False)
            if not isinstance(mask, Builtin) or mask.name != 'TOINT':
                raise Unsupported('font-style')
            op = Op('font-style', mask, at)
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
        elif symbols.native and symbols.engine_ordered and key == 'DRAWLINEFORM':
            if not author:
                arg = arg.lstrip(' \t\u3000')
            if not arg or arg.startswith(';'):
                raise Unsupported('bar-pattern')
            op = Op('custom-bar', formatted(arg, symbols, dialogue=not author), at)
        elif key == 'DRAWLINEFORM':
            # A custom bar includes its newline. Its width remains a host decision.
            if (not arg or not arg.isprintable() or not line.endswith(arg)
                    or any(c in arg for c in ';\\%{}')):
                raise Unsupported('bar-pattern')
            op = Op('custom-bar', formatted(arg, symbols), at)
        elif symbols.native and symbols.engine_ordered and key in RESULT_QUERIES:
            if key not in symbols.builtins or _index_shadowed(key, symbols) or _index_shadowed('RESULT', symbols):
                raise Unsupported('builtin-shadow')
            fields = arguments(',' + arg)
            signature = RESULT_QUERIES[key]
            if len(fields) != len(signature):
                raise Invalid('builtin-arguments')
            if key == 'VARSIZE':
                bank = canonical_key(fields[0])
                if bank not in signature or _index_shadowed(bank, symbols):
                    raise Unsupported('varsize-bank')
                operands = (Literal(bank),)
            else:
                # Native METHOD writes RESULT only after the search. Pass the
                # original array token and the live needle, never copied values.
                if not NAME.fullmatch(fields[0]):
                    raise Invalid('builtin-arguments')
                operands = tuple(expression(field, symbols, actual=True) for field in fields)
                if any(type(v) is not SharedTextSlot or symbols.private_text.get(canonical_key(v.bank)) != v.bank
                       or type(symbols.private.get(canonical_key(v.bank))) is not int for v in operands):
                    raise Invalid('builtin-arguments')
            op = Op('store', Store(Slot('RESULT', (0,)), _builtin(key, operands, symbols)), at)
        elif symbols.native and symbols.engine_ordered and key in CORE_ACTIONS:
            if method and key in ('DOTRAIN', 'SAVEGAME', 'LOADGAME'):
                raise Invalid('unsafe-method')
            action, payload = parse_core_action(key, arg, symbols)
            op = Op(action, payload, at)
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
            factor = factor.strip()
            dest = _write_slot(target, symbols)
            decimal = re.fullmatch(r'-?(?:0|[1-9][0-9]{0,14})\.[0-9]{1,15}', factor)
            integer = re.fullmatch(r'(?:0|[1-9][0-9]{0,14})', factor)
            # Ordered TIMES keeps the native multiplier and its truncation semantics.
            if not decimal and not (integer and stable_index(dest) and not is_text(dest)
                                    and (symbols.engine_ordered or dest.bank == 'LOCAL' and len(dest.indices) == 1
                                         and type(dest.indices[0]) is int)):
                raise Unsupported('times-factor')
            op = Op('times', (dest, factor), at)
        elif symbols.native and key == 'POWER':
            fields = arguments(',' + arg)
            if len(fields) != 3:
                raise Invalid('arity')
            dest = _write_slot(fields[0], symbols)
            op = Op('power', (dest, expression(fields[1], symbols), expression(fields[2], symbols)), at)
        elif symbols.native and not author and token in ('SUBSTRINGU', 'SUBSTRING'):
            if (not symbols.headers_known or key not in symbols.builtins
                    or any(k in symbols.reserved or k in symbols.private or k in symbols.shared
                           or k.casefold() in symbols.methods or k in symbols.constant_keys
                           or k in symbols.macros or symbols.macro_names and k in symbols.macro_names
                           for k in (key, 'RESULTS'))):
                raise Unsupported('builtin-shadow')
            fields = arguments(',' + arg) if arg else ()
            if not 1 <= len(fields) <= 3:
                raise Invalid('arity')
            value = _builtin(key, tuple(call_value(field, symbols) for field in fields), symbols)
            op = Op('string-store', TextStore(Slot('RESULTS', (0,)), value), at)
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
        elif symbols.native and symbols.engine_ordered and key in INTEGER_ACTIONS:
            op = Op(INTEGER_ACTIONS[key][0], _output_integers(arg, symbols, False), at)
        elif key in ('SETBIT', 'CLEARBIT', 'INVERTBIT'):
            target, *fields = arguments(',' + arg)
            dest = _write_slot(target, symbols)
            if not fields:
                raise Unsupported('bit-position')
            # Read and write the destination for EACH bit, in order, even for duplicates.
            op = Op(key.lower(), BitWrite(dest, tuple(_bit_position(v, symbols, write=True) for v in fields)), at)
        elif key == 'RESETBGCOLOR' and not arg:
            op = Op('reset-background', None, at)
        elif symbols.native and key == 'BEGIN':
            # STR consumes the entire remaining line, including semicolons.
            # Never reinterpret a stripped comment, rename or expression as a scene.
            if method:
                raise Invalid('unsafe-method')
            original = physical_lines[at.line - 1].removesuffix('\r').lstrip(' \t')
            if (arg not in BEGIN_ENTRIES and not (symbols.engine_ordered and arg in ORDERED_SCENES)
                    or not author and not re.fullmatch(
                    r'BEGIN[ \t]+' + arg, original)):
                raise Unsupported('begin-scene')
            op = Op('begin', arg, at)
        elif symbols.native and key == 'QUIT' and not arg:
            op = Op('quit', None, at)
        elif symbols.native and symbols.engine_ordered and key in TIMED_INPUTS:
            if method:
                raise Invalid('unsafe-method')
            if (not symbols.headers_known or symbols.macro_names is None or key in symbols.reserved
                    or key in symbols.macro_names or key in symbols.private or symbols.has_shared(key)):
                raise Unsupported('command-shadow')
            op = Op(TIMED_INPUTS[key][0], parse_timed_input(key, arg, symbols), at)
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
                if not 1 <= len(fields) <= 5 or not symbols.engine_ordered and len(fields) == 1:
                    raise Unsupported('character-column')
                bank = canonical_key(fields[0]) if symbols.engine_ordered else fields[0]
                shared = symbols.shared_decl(bank) if symbols.engine_ordered else None
                if (bank not in CHAR_ARRAYS and not (shared and shared.chara and shared.kind == 'int' and shared.second is None)
                        or symbols.system_no_target is not False
                        or bank in symbols.private or bank in symbols.macro_names
                        or bank in symbols.reserved and shared is None
                        or bank in CHAR_ARRAYS and symbols.has_shared(bank)
                        or any(k in symbols.reserved or k in symbols.private or k in symbols.macro_names
                               or symbols.has_shared(k) for k in ('TARGET', 'GETNUM'))):
                    raise Unsupported('character-column')
                dest = _write_slot(fields[0], symbols)
                if shared and dest.indices == (Index(Slot('TARGET', (0,))), 0):
                    dest = Slot(dest.bank, ('TARGET', 0))
                column = expression(fields[1], symbols) if len(fields) >= 2 else 0
                value = expression(fields[2], symbols) if len(fields) >= 3 else 0
                lookup = isinstance(column, GetNum) and column.bank == dest.bank and isinstance(column.key, Literal)
                if symbols.engine_ordered and len(fields) <= 3 and not lookup:
                    if not all(type(v) is int and 0 <= v <= 2147483647 or type(v) is Slot and not is_text(v)
                               and len(v.indices) == 1 and type(v.indices[0]) is int
                               and type(symbols.private.get(canonical_key(v.bank))) is int for v in (column, value)):
                        raise Unsupported('character-column')
                elif shared or not lookup or type(value) is not int or not 0 <= value <= 255 or (
                        len(fields) >= 3 and not NUMBER.fullmatch(fields[2])):
                    raise Unsupported('character-column')
                bounds = tuple(_static_integer(part, symbols) for part in fields[3:])
                if any(value is None or not 0 <= value <= 2147483647 for value in bounds):
                    raise Unsupported('character-column')
                if len(fields) <= 3:
                    op = Op('character-column', (dest, column, value), at)
                else:
                    start = bounds[0]
                    end = bounds[1] if len(bounds) == 2 else None
                    op = Op('character-column', (dest, column, value, start, end), at)
            else:
                if method:
                    raise Invalid('unsafe-method')
                fields = arguments(',' + arg)
                if len(fields) != 3 or any(not NUMBER.fullmatch(s) or int(s) > cap
                                           for s, cap in zip(fields, (0xffffff, 255, 255))):
                    raise Unsupported('timed-input')
                op = Op('timed-input', tuple(map(int, fields)), at)
        elif symbols.native and key == 'GCREATE':
            if (not symbols.headers_known or symbols.macro_names is None
                    or key in symbols.reserved or key in symbols.macro_names or key in symbols.private
                    or key in symbols.shared or key.casefold() in symbols.methods
                    or not author and token != key):
                raise Unsupported('gcreate-shadow')
            fields = arguments(',' + arg)
            if len(fields) != 3:
                raise Invalid('gcreate-arity')
            sizes: list[int | Operand] = []
            for value in fields[1:]:
                if NUMBER.fullmatch(value):
                    size = int(value)
                    if not 1 <= size <= 8192:
                        raise Unsupported('gcreate-size')
                    sizes.append(size)
                elif symbols.engine_ordered:
                    term = expression(value, symbols)
                    if is_text(term) or not stable_index(term):
                        raise Unsupported('gcreate-size')
                    sizes.append(term)
                else:
                    raise Unsupported('gcreate-size')
            gid = expression(fields[0], symbols)
            if not ((type(gid) is int and 0 <= gid <= 2147483647)
                    or (isinstance(gid, Slot) and not is_text(gid) and stable_index(gid))):
                raise Unsupported('gcreate-gid')
            op = Op('gcreate', (gid, sizes[0], sizes[1]), at)
        elif symbols.native and key == 'TWAIT':
            fields = arguments(',' + arg)
            if len(fields) != 2 or fields[1] not in ('0', '1'):
                raise Invalid('timed-wait')
            wait = int(fields[0]) if NUMBER.fullmatch(fields[0]) else None
            if wait is None and not author and symbols.headers_known and NAME.fullmatch(fields[0]):
                wait = symbols.constant(fields[0])
            if wait is None:
                if not symbols.headers_known or symbols.macro_names is None:
                    raise Invalid('timed-wait')
                cell = expression(fields[0], symbols)
                if type(cell) is int:
                    if not 0 <= cell <= 2147483647:
                        raise Invalid('timed-wait')
                    wait = cell
                elif type(cell) is Slot and not is_text(cell):
                    if (len(cell.indices) == 1 and type(cell.indices[0]) is int
                            and stable_index(cell) and symbols.private.get(cell.bank.upper(), 0) is not None):
                        wait = cell
                    elif _timed_wait_vector(cell, private, symbols.engine_ordered):
                        wait = cell
                    else:
                        raise Invalid('timed-wait')
                elif _timed_wait_random(cell, symbols.engine_ordered) or _timed_wait_expr(cell):
                    wait = cell
                else:
                    raise Invalid('timed-wait')
            elif not 0 <= wait <= 2147483647:
                raise Invalid('timed-wait')
            op = Op('timed-wait', (wait, int(fields[1])), at)
        elif symbols.native and key == 'GDISPOSE':
            if (not symbols.headers_known or symbols.macro_names is None
                    or key in symbols.reserved or key in symbols.macro_names or key in symbols.private
                    or key in symbols.shared or key.casefold() in symbols.methods
                    or not author and token != key):
                raise Unsupported('method-instruction-shadow')
            fields = arguments(',' + arg)
            if len(fields) != 1:
                raise Invalid('arity')
            gid = expression(fields[0], symbols)
            if type(gid) is int:
                if not 0 <= gid <= 2147483647:
                    raise Invalid('gdispose-gid')
                value = gid
            elif (type(gid) is Slot and not is_text(gid) and stable_index(gid)
                  and not any(type(d) is PrivateRef and d.name.upper() == gid.bank.upper()
                              for d in private)):
                value = gid
            else:
                raise Invalid('gdispose-gid')
            op = Op('gdispose', value, at)
        elif symbols.native and key == 'ARRAYSHIFT':
            if (not symbols.headers_known or symbols.macro_names is None
                    or key in symbols.reserved or key in symbols.macro_names or key in symbols.private
                    or key in symbols.shared or key.casefold() in symbols.methods
                    or not author and token != key):
                raise Unsupported('array-shift')
            fields = arguments(',' + arg)
            if len(fields) not in ((3, 4) if symbols.engine_ordered else (3,)):
                raise Invalid('array-shift')
            dest_head = fields[0].strip(' \t')
            dest = _write_slot(dest_head, symbols,
                               string=declared_kind(dest_head.partition(':')[0], symbols) == 'str')
            shape = fill_shape(dest, symbols)
            # System vectors (including TARGET) have a runtime extent. Unlike
            # a bounded fill this operation needs only a proven vector head.
            if (shape is None or dest.indices != (0,)
                    or shape.family != 'host-vector' and not vector_capacity(dest, symbols, shape)
                    or shape.text and not symbols.engine_ordered or is_text(dest) != shape.text):
                raise Invalid('array-shift')
            shift = _static_integer(fields[1], symbols)
            if shift is None or not -2147483648 <= shift <= 2147483647:
                raise Invalid('array-shift')
            fill = call_value(fields[2], symbols)
            if is_text(fill) != shape.text:
                raise Invalid('array-shift')
            if not (stable_index(fill) if is_text(fill) else _stable_integer_shape(fill)):
                raise Invalid('array-shift')
            if len(fields) == 3:
                op = Op('array-shift', (dest, shift, fill), at)
            else:
                # Ordered form: [dest, shift, fill, start]. The start point is a
                # native expression; SHIFTARRAY reads it once per statement.
                start = expression(fields[3], symbols)
                if is_text(start) or not _stable_integer_shape(start):
                    raise Invalid('array-shift')
                op = Op('array-shift', (dest, shift, fill, start), at)
        elif symbols.native and key == 'ADDCHARA':
            if (not symbols.headers_known or symbols.macro_names is None
                    or key in symbols.reserved or key in symbols.macro_names or key in symbols.private
                    or key in symbols.shared or key.casefold() in symbols.methods
                    or not author and token != key):
                raise Unsupported('add-character')
            fields = arguments(',' + arg)
            if len(fields) != 1:
                raise Invalid('add-character')
            target = expression(fields[0], symbols)
            if not (symbols.engine_ordered and type(target) is int and 0 <= target <= 2147483647
                    or type(target) is Slot and not is_text(target) and stable_index(target)
                    and not any(type(d) is PrivateRef and d.name.upper() == target.bank.upper() for d in private)):
                raise Invalid('add-character')
            op = Op('add-character', target, at)
        elif symbols.native and key == 'DELCHARA':
            if (not symbols.headers_known or symbols.macro_names is None
                    or key in symbols.reserved or key in symbols.macro_names or key in symbols.private
                    or key in symbols.shared or key.casefold() in symbols.methods
                    or not author and token != key):
                raise Unsupported('delete-character')
            fields = arguments(',' + arg)
            if len(fields) != 1:
                raise Invalid('delete-character')
            target = expression(fields[0], symbols)
            if not (symbols.engine_ordered and type(target) is Expr and target.op == '-'
                    and target.args == (Slot('CHARANUM', ()), 1)
                    or type(target) is Slot and not is_text(target) and stable_index(target)
                    and not any(type(d) is PrivateRef and d.name.upper() == target.bank.upper() for d in private)):
                raise Invalid('delete-character')
            op = Op('delete-character', target, at)
        elif symbols.native and key == 'SETANIMETIMER':
            if (not symbols.headers_known or symbols.macro_names is None
                    or key in symbols.reserved or key in symbols.macro_names or key in symbols.private
                    or key in symbols.shared or key.casefold() in symbols.methods
                    or not author and token != key):
                raise Unsupported('method-instruction-shadow')
            fields = arguments(',' + arg)
            text = fields[0].strip(' \t') if len(fields) == 1 else ''
            if not NUMBER.fullmatch(text):
                raise Invalid('set-anime-timer')
            value = int(text)
            if not 0 <= value <= 32767:
                raise Invalid('set-anime-timer')
            op = Op('set-anime-timer', value, at)
        elif symbols.native and symbols.engine_ordered and key in FORM_COMMANDS:
            if key == 'PUTFORM' and (name != 'saveinfo' or method):
                raise Unsupported('save-context')
            if (not symbols.headers_known or symbols.macro_names is None or key in symbols.macro_names
                    or key in symbols.reserved or key in symbols.private or symbols.has_shared(key)
                    or key.casefold() in symbols.methods):
                raise Unsupported('method-instruction-shadow')
            op = Op(FORM_COMMANDS[key][0], formatted(arg, symbols, dialogue=not author), at)
        elif symbols.native and key == 'STRLENFORM':
            if (not symbols.headers_known or symbols.macro_names is None
                    or key in symbols.reserved or key in symbols.macro_names or key in symbols.private
                    or key in symbols.shared or key.casefold() in symbols.methods
                    or not author and token != key):
                raise Unsupported('method-instruction-shadow')
            op = Op('strlen-form', formatted(arg, symbols, dialogue=not author), at)
        elif symbols.native and key == 'GETMILLISECOND':
            if (not symbols.headers_known or symbols.macro_names is None
                    or key in symbols.reserved or key in symbols.macro_names or key in symbols.private
                    or key in symbols.shared or key.casefold() in symbols.methods
                    or not author and token != key):
                raise Unsupported('method-instruction-shadow')
            if arg.strip(' \t'):
                raise Invalid('arity')
            op = Op('get-millisecond', None, at)
        elif symbols.native and not author and key == 'MESSKIP' and not arg.strip(' \t'):
            if (not symbols.headers_known or symbols.macro_names is None or key not in symbols.builtins
                    or key.casefold() in symbols.methods or key in symbols.macro_names or key in symbols.macros
                    or key in symbols.constant_keys or key in symbols.constants
                    or any(k in symbols.reserved or k in symbols.private or k in symbols.shared
                           for k in (key, 'RESULT'))):
                raise Unsupported('builtin-shadow')
            op = Op('store', Store(Slot('RESULT', (0,)), _builtin(key, (), symbols)), at)
        elif symbols.native and key == 'HTML_PRINT':
            fields = arguments(',' + arg)
            if len(fields) != 1:
                raise Invalid('arity')
            html = call_value(fields[0], symbols)
            if not is_text(html):
                raise Invalid('expected-string')
            op = Op('html-print', html, at)
        elif symbols.native and key in ('SPRITECREATE', 'SPRITEDISPOSE', 'GDRAWSPRITE'):
            if (not symbols.headers_known or symbols.macro_names is None
                    or key in symbols.reserved or key in symbols.macro_names or key in symbols.private
                    or key in symbols.shared or key.casefold() in symbols.methods
                    or not author and token != key):
                raise Unsupported('method-instruction-shadow')
            fields = arguments(',' + arg)
            if key == 'SPRITECREATE':
                if len(fields) != 2:
                    raise Invalid('arity')
                sprite_name, gid = call_value(fields[0], symbols), expression(fields[1], symbols)
                if not is_text(sprite_name) or is_text(gid):
                    raise Invalid('expected-type')
                values = (sprite_name, gid)
            elif key == 'SPRITEDISPOSE':
                if len(fields) != 1:
                    raise Invalid('arity')
                sprite_name = call_value(fields[0], symbols)
                if not is_text(sprite_name):
                    raise Invalid('expected-string')
                values = (sprite_name,)
            else:
                allowed = (2, 6, 7) if symbols.engine_ordered else (2, 6)
                if len(fields) not in allowed:
                    raise Invalid('arity')
                gid = expression(fields[0], symbols)
                sprite_name = call_value(fields[1], symbols)
                if is_text(gid) or not is_text(sprite_name):
                    raise Invalid('expected-type')
                if len(fields) == 2:
                    values = (gid, sprite_name)
                else:
                    axes = tuple(expression(field, symbols) for field in fields[2:6])
                    if any(is_text(axis) for axis in axes):
                        raise Invalid('expected-type')
                    if len(fields) == 6:
                        values = (gid, sprite_name, *axes)
                    else:
                        matrix = expression(fields[6], symbols)
                        matrix_bank = matrix.bank if isinstance(matrix, Slot) else ''
                        shared_matrix = symbols.shared.get(matrix_bank)
                        private_matrix = type(symbols.private.get(matrix_bank.upper())) is tuple
                        if (not isinstance(matrix, Slot) or is_text(matrix)
                                or len(matrix.indices) != (3 if shared_matrix and shared_matrix.third is not None else 2)
                                or not stable_index(matrix)
                                or not (shared_matrix is not None and shared_matrix.kind == 'int'
                                        and not shared_matrix.chara
                                        and shared_matrix.second is not None
                                        or private_matrix)):
                            raise Invalid('expected-type')
                        values = (gid, sprite_name, *axes, matrix)
            op = Op(key.lower().replace('gdrawsprite', 'gdraw-sprite').replace('spritecreate', 'sprite-create')
                    .replace('spritedispose', 'sprite-dispose'), values, at)
        elif symbols.native and key == 'LIMIT':
            if (not symbols.headers_known or symbols.macro_names is None
                    or key not in BUILTINS or key in symbols.reserved
                    or key in symbols.macro_names or key in symbols.private or key in symbols.shared
                    or key.casefold() in symbols.methods or not author and token != key):
                raise Unsupported('method-instruction-shadow')
            fields = arguments(',' + arg)
            if len(fields) != 3:
                raise Invalid('arity')
            values = tuple(expression(field, symbols) for field in fields)
            if any(is_text(value) for value in values):
                raise Invalid('expected-type')
            op = Op('limit', values, at)
        elif key == 'WAIT' and not arg:
            op = Op('wait', None, at)
        elif symbols.native and key == 'WAITANYKEY':
            if arg:
                raise Invalid('arity')
            op = Op('wait-any-key', None, at)
        elif symbols.native and key == 'FORCEWAIT':
            if arg:
                raise Invalid('arity')
            op = Op('force-wait', None, at)
        elif symbols.native and key == 'ALIGNMENT':
            alignment = arg.strip(' \t')
            if alignment not in ('LEFT', 'CENTER', 'RIGHT'):
                raise Invalid('alignment')
            op = Op('alignment', alignment, at)
        elif symbols.native and key == 'DUMPRAND':
            if arg:
                raise Invalid('arity')
            op = Op('dump-rand', None, at)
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
            dest, kind = _writable_vector(items[2], symbols)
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
        elif symbols.native and symbols.engine_ordered and key == 'ARRAYMSORT':
            if _index_shadowed(key, symbols):
                raise Unsupported('builtin-shadow')
            fields = arguments(',' + arg)
            if len(fields) != 2:
                raise Invalid('sort-arity')
            vectors = tuple(_writable_vector(field, symbols) for field in fields)
            if tuple(kind for _, kind in vectors) not in (('int', 'int'), ('int', 'str')):
                raise Invalid('sort-type')
            # Carry the two array identities, never their first elements or a copied list.
            for bank, _ in vectors:
                if not symbols.has_shared(bank) and type(symbols.private.get(canonical_key(bank))) is not int:
                    raise Unsupported('array-name')
            op = Op('sort-vectors', tuple(bank for bank, _ in vectors), at)
        elif symbols.native and key == 'ARRAYSORT':
            fields = arguments(',' + arg)
            if len(fields) not in (2, 3, 4):
                raise Invalid('sort-arity')
            sort_name = fields[0].strip(' \t')
            direction = fields[1].strip(' \t').upper()
            if direction not in ('FORWARD', 'BACK'):
                raise Invalid('sort-order')
            bank, _ = _writable_vector(sort_name, symbols)
            start = expression(fields[2].strip(' \t'), symbols) if len(fields) >= 3 else 0
            count = expression(fields[3].strip(' \t'), symbols) if len(fields) == 4 else None
            if is_text(start) or count is not None and is_text(count):
                raise Invalid('sort-type')
            op = Op('array-sort', (Slot(bank, (0,)), direction, start, count), at)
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
        elif (symbols.native and symbols.engine_ordered and key == 'VARSET'
              and (chara := symbols.shared_decl(arg)) is not None and chara.chara):
            op = Op(*_fill_whole(arg, symbols), at)
        elif (symbols.native and (key == 'VARSET' or author and key == 'CLEAR_ARRAY')
              and (arg in symbols.shared or arg.upper() in symbols.private
                   or symbols.engine_ordered and symbols.has_shared(arg))):
            dest, _ = _clear_array_target(arg, symbols)
            op = Op('clear-array', dest, at)
        elif (symbols.native and not symbols.engine_ordered and key == 'VARSET'
              and (arg.removesuffix(', ""') if author else arg) in TEXT_BANKS - {'CSTR'}):
            # The author writes the empty value supplied by SP_VAR_SET explicitly.
            bank, kind = _writable_vector(arg.partition(',')[0], symbols)
            if kind != 'str':
                raise Invalid('fill-type')
            op = Op('fill', Fill(bank, Literal('')), at)
        elif (symbols.native and key == 'VARSET'
              and (matrix := _shared_matrix_clear(arg, symbols)) is not None):
            op = (Op('fill-row', RowFill(matrix, 0, None, None), at) if isinstance(matrix, Slot)
                  else Op('clear-array', matrix, at))
        elif symbols.native and key == 'VARSET' and ',' in arg:
            items = arguments(',' + arg)
            if len(items) == 4:
                head = items[0].strip(' \t')
                if author and head.endswith(':0') and head.count(':') == 1:
                    head = head[:-2]
                elif author and not symbols.engine_ordered:
                    raise Unsupported('fill-range')
                if symbols.engine_ordered and canonical_key(head) in HOST_SHORT_RANGE:
                    head = canonical_key(head)
                # A character range stays one native operation: no expanded stores
                # or synthetic edges for a previously bound label to enter.
                row = symbols.engine_ordered and canonical_key(head.partition(':')[0]) in CHAR_ARRAYS
                if (single or debug_statement or paired or marked_debug or transfer and not row
                        or any(b.kind in ('debug', 'empty-debug') for b in blocks)
                        or physical_lines[at.line - 1].removesuffix('\r').strip(' \t') != line
                        or not symbols.headers_known or symbols.macro_names is None
                        or key in symbols.macro_names or key in symbols.macros
                        or key.casefold() in symbols.methods):
                    raise Unsupported('fill-range')
                if head in HOST_SHORT_RANGE:
                    if any(
                            k in symbols.macro_names or k in symbols.macros or k in symbols.private
                            or k in symbols.reserved or k in symbols.constant_keys or k in symbols.constants
                            or k.casefold() in symbols.methods
                            or any(s.casefold() == k.casefold() for s in symbols.shared)
                            for k in (key, head)):
                        raise Unsupported('fill-range')
                    bank, kind = _writable_vector(head, symbols)
                    start_end = tuple(_static_integer(part, symbols) for part in items[2:])
                    fixed = _static_integer(items[1], symbols)
                    if kind != 'int' or None in start_end or fixed is None:
                        raise Unsupported('fill-range')
                    start, end = start_end
                    raw_start, raw_end = start, end
                    if start > end:
                        start, end = end, start
                    capacity = symbols.sum_sizes.get(bank)
                    if bank == 'LOCAL':
                        capacity = lengths.get('#LOCALSIZE', capacity)
                    if (type(capacity) is int and 0 <= start < end <= capacity
                            and end - start <= 16):
                        rhs = expression(str(fixed), symbols)
                        if not errors:
                            ops.extend(Op('store', Store(Slot(bank, (i,)), rhs), at)
                                       for i in range(start, end))
                        return
                    # A wider ascending range stays one native SP_VAR_SET; TFLAG
                    # keeps its historical pass-through of the raw endpoints.
                    if (bank != 'TFLAG' and not (symbols.engine_ordered and bank in ORDERED_VECTOR_RANGES)
                            or not 0 <= raw_start < raw_end):
                        raise Unsupported('fill-range')
                    start, end = raw_start, raw_end
                    if (type(capacity) is not int or not 0 <= start < end <= capacity
                            or end - start > 100000):
                        raise Unsupported('fill-range')
                    op = Op('fill-row', RowFill(Slot(bank, (0,)), expression(str(fixed), symbols),
                                                start, end), at)
                else:
                    op = Op('fill-row', _fill_range(head, items, symbols), at)
            elif len(items) == 2:
                op = Op(*_fill_value(arg, symbols), at)
            else:
                raise Unsupported('fill-range')
        elif symbols.native and key == 'VARSET':
            op = Op(*_fill_whole(arg, symbols), at)
        elif key == 'VARSET':
            bank, sep, rhs = arg.partition(',')
            bank = bank_name(bank.strip(' \t'), symbols.private_parameters, ordered=symbols.engine_ordered)
            if bank.upper() in symbols.const_int:
                raise Invalid('const-write')
            if bank.upper() in symbols.private_text or (bank not in ARRAYS and bank.upper() not in symbols.private):
                raise Unsupported('fill-target')
            op = Op('fill', Fill(bank, expression(rhs, symbols) if sep else 0), at)
        elif symbols.native and key == 'RESTART':
            kind = ('restart-method' if returns == 'int' else
                    'restart-text-method' if returns == 'str' else 'restart-procedure')
            # RESTART is a jump to ParentLabelLine on this frame. A subsequent
            # loop entry executes the header again; a handler is not a loop.
            if symbols.engine_ordered and symbols.headers_known and not method:
                if (arg.strip() or name in SYSTEM or not name or SYSTEM_NUMBER.fullmatch(name) and params
                        or author and token != RESTART_WORDS[kind]
                        or any(b.kind not in RESTART_SCOPES or b.kind == 'select' and not b.has_case for b in blocks)
                        or any(isinstance(d, PrivateRef) for d in private)
                        and not _ordered_writer_body(private, params, method, returns, symbols)):
                    raise Invalid('restart-context')
            elif (SYSTEM_NUMBER.fullmatch(name) and (
                    method or returns is not None or params or not blocks or any(b.kind != 'if' for b in blocks))
                    or arg.strip() or (transfer and method)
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
                result = (expression(arg, symbols, actual=True, author_condition=True)
                          if author and symbols.engine_ordered and len(TOKEN.findall(arg)) > 128
                          else call_value(arg, symbols))
                if not is_text(result):
                    raise Invalid('return-type')
                op = Op('return-text-method', result, at)
            else:
                # Accept the host's 24-bit hex literals in color-returning methods.
                result = (int(arg, 16) if symbols.native and re.fullmatch(r'0[xX][0-9a-fA-F]{1,6}', arg)
                          else expression(arg, symbols, return_root=True))
                op = Op('return-method', result, at)
        elif author and symbols.native and key == 'TRY_ORIGINAL_NAME':
            match = re.fullmatch(r'(' + _PROCEDURE_NAME.pattern + r')[ \t]*\([ \t]*\)', arg)
            if not match:
                raise Invalid('call-name')
            target_name = match[1]
            op = Op('try-original-name', Call(target_name.casefold(), ()), at, target_name)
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
                    ordered_call = (symbols.native and symbols.engine_ordered
                                    and key in ('CALL', 'TRYCALL') and exact_target is None)
                    parsed_args = []
                    bare_actuals = set()
                    indexed_actuals = set()
                    for i, item in enumerate(items):
                        if first_form and not i and item.startswith('@"') and '{' in item:
                            parsed_args.append(expression(item, symbols, actual=True, call_head=True))
                        elif not item:
                            parsed_args.append(None)
                        elif ordered_call:
                            value, bare = _bare_ordered_actual(item, symbols, private, parse_actual)
                            parsed_args.append(value)
                            if bare:
                                bare_actuals.add(i)
                            elif key == 'TRYCALL' and type(value) is Slot:
                                head, _, axis = item.partition(':')
                                if (NAME.fullmatch(head) and re.fullmatch('[0-9]+', axis)
                                        and canonical_key(head) == canonical_key(value.bank)):
                                    indexed_actuals.add(i)
                        else:
                            parsed_args.append(parse_actual(item, symbols))
                    args = tuple(parsed_args)
                    if key == 'TRYCALL' and args and isinstance(args[0], Format):
                        # Static TRY only. Keep the package's exact, mandatory target;
                        # never synthesize a no-op or a dynamic lookup for a miss.
                        parts = args[0].fragments
                        if (not any(isinstance(p, PaddedInteger) for p in parts)
                                or any(isinstance(p, Slot) and p.bank == 'ITEMPRICE' for p in parts)
                                or any(calls(args[1:]))):
                            raise Unsupported('string-form')
                    if ordered_call:
                        if bare_actuals or indexed_actuals:
                            args = BareActuals(args, bare_actuals, indexed_actuals)
                    elif (symbols.native and key == 'CALL' and exact_target is None and args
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
            if (symbols.native and not author
                    and (item_step := re.fullmatch(r'ITEM[ \t]*:[ \t]*(.+?)[ \t]*--',
                                                    statement_text.strip(' \t')))):
                dest = _item_slot(item_step[1], symbols)
                if not errors:
                    ops.append(Op('store', Store(dest, 1, '-='), at))
                return
            if (symbols.native and (not author or key == 'SET') and '(' in statement_text
                    and statement_text.partition(':')[0] in symbols.shared
                    and (indexed := _INDEXED_STORE.fullmatch(statement_text))
                    and indexed[3].partition('(')[0].casefold() in symbols.methods
                    # Zero-argument axes use the ordered plain SET binder below;
                    # indexed-store is the older two-argument protocol only.
                    and not (symbols.engine_ordered and not indexed[3].partition('(')[2][:-1].strip())):
                store = _indexed_store(indexed, symbols)
                if not errors:
                    ops.append(Op('indexed-store', store, at))
                return
            assign = ASSIGN.fullmatch(statement_text)
            if not assign and symbols.native and symbols.engine_ordered:
                assign = _ORDERED_ASSIGN.fullmatch(statement_text)
            if not assign and symbols.native:
                assign = _MASK_UPDATE.fullmatch(statement_text)
            if (not assign and symbols.native and (not author or key == 'SET')
                    and (tcvar := _TCVAR_STORE.fullmatch(statement_text))):
                store = _tcvar_store(tcvar, symbols)
                if not errors:
                    ops.append(Op('store', store, at))
                return
            # LogicalLineParser accepts == as SET only in statement position.
            if assign and assign[2] == '==':
                if author:
                    raise Invalid('assignment')
                assign = _ORDERED_ASSIGN.fullmatch(assign[1] + '=' + assign[3])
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
                # A rendered Index encloses its own slot (and colon). The flat
                # REF spelling parser would split that cell into extra axes.
                if author and symbols.native and symbols.engine_ordered and '(' in target:
                    dest = _write_slot(target, symbols)
                else:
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
                    if (symbols.engine_ordered and 'TIME' not in symbols.reserved
                            and (clock := symbols.macro(target, clock=True)) is not None):
                        target = f'TIME:{clock.number}'
                    source = _digit_cell(source, symbols)
                dest = _write_slot(target, symbols, update=operator, tcvar_owners=tcvar_owners)
                if (symbols.native and symbols.engine_ordered and not author and operator == '='
                        and not source.strip() and dest == Slot('LOCAL', (0,))
                        and not _index_shadowed('LOCAL', symbols)):
                    # SP_SET's missing RHS is a line error, not an implicit zero.
                    if not errors:
                        ops.append(Op('throw', '代入文の右辺の読み取りに失敗しました', at))
                    return
                if (symbols.native and symbols.engine_ordered and not author and operator == '=' and ',' in source
                        and len(fields := arguments(',' + source)) > 1):
                    if (debug_statement or paired or marked_debug or any(b.kind in ('debug', 'empty-debug') for b in blocks)):
                        raise Unsupported('integer-list')
                    values = _ordered_integer_list(dest, fields, symbols, lengths)
                    if not errors:
                        ops.append(Op('integer-list-store', values, at))
                    return
                if (symbols.native and not author and operator == '=' and ',' in source
                        and not re.fullmatch(r'LOCAL(?::(?:0|[1-9][0-9]{0,18}))?', assign[1])):
                    if not (single or debug_statement or paired or marked_debug or transfer
                            or any(b.kind in ('debug', 'empty-debug') for b in blocks)
                            or physical_lines[at.line - 1].removesuffix('\r').strip(' \t') != line
                            or not symbols.headers_known or symbols.macro_names is None):
                        fields = arguments(',' + source)
                        target = _integer_list_target(dest, symbols)
                        fixed = tuple(_static_integer(part, symbols) for part in fields)
                        if (target is not None and None not in fixed
                                and 2 <= len(fixed) <= min(target[1], 65536)):
                            if not errors:
                                ops.append(Op('integer-list-store', (target[0], fixed), at))
                            return
                if (symbols.native and not author and operator == '=' and ',' in source
                        and re.fullmatch(r'LOCAL(?::(?:0|[1-9][0-9]{0,18}))?', assign[1])
                        and re.fullmatch(r'[\w, \t-]+', source)):
                    # Fill repeats one value. Expand only an ordinary physical assignment
                    # whose entire destination slice and all operands are known up front.
                    if (single or debug_statement or paired or marked_debug or transfer
                            or any(b.kind in ('debug', 'empty-debug') for b in blocks)
                            or physical_lines[at.line - 1].removesuffix('\r').strip(' \t') != line
                            or not symbols.headers_known or symbols.macro_names is None
                            or 'LOCAL' in symbols.macro_names or 'LOCAL' in symbols.macros
                            or 'LOCAL' in symbols.private or 'LOCAL' in symbols.reserved
                            or 'LOCAL' in symbols.constant_keys or 'LOCAL' in symbols.constants
                            or 'local' in symbols.methods or any(k.casefold() == 'local' for k in symbols.shared)):
                        raise Unsupported('trailing')
                    fields = arguments(',' + source)
                    start, = dest.indices
                    capacity = lengths.get('#LOCALSIZE', symbols.sum_sizes.get('LOCAL', 0))
                    if (not 2 <= len(fields) <= 16 or type(start) is not int
                            or type(capacity) is not int or not 0 <= start <= capacity - len(fields)):
                        raise Unsupported('trailing')
                    values = []
                    for field_text in fields:
                        fixed = _static_integer(field_text, symbols)
                        if fixed is None:
                            raise Unsupported('trailing')
                        values.append(expression(str(fixed), symbols))
                    if not errors:
                        ops.extend(Op('store', Store(Slot('LOCAL', (i,)), value), at)
                                   for i, value in enumerate(values, start))
                    return
                if (operator == '+=' and dest == Slot('MONEY', (0,))
                        or symbols.engine_ordered and operator == '=' and 'ITEMPRICE' in source.upper()):
                    rhs = price_read(source, symbols, comparison=False)
                else:
                    # Author SETs also spell out implicit cells and parenthesize
                    # nested operands inside MAX/MIN. Require a canonical render
                    # match for any extra punctuation, as for long IF drafts.
                    rhs = (expression(source.strip(' \t'), symbols, author_condition=True)
                           if author and symbols.engine_ordered and len(TOKEN.findall(source)) > 128
                           else expression(source, symbols))
            else:
                raise Invalid('assignment')
            kind = 'store'
            if symbols.native and symbols.engine_ordered and _fixed_item_axis(dest, operator):
                if (type(rhs) is not Slot or rhs.indices != (0,) or is_text(rhs)
                        or symbols.private.get(canonical_key(rhs.bank)) != 1
                        or symbols.readonly_integer(rhs.bank) or _index_shadowed('ITEM', symbols)):
                    raise Unsupported('unstable-index')
                kind = 'character-update'
            elif (symbols.native and symbols.engine_ordered and operator in UPDATE_OPERATORS
                    and dest.bank not in ('STAIN', 'EXP') and not any(isinstance(i, KeywordIndex) for i in dest.indices)):
                # Keep one VariableTerm for native PlusValue or read -> RHS -> SetValue.
                kind = 'store'
            elif symbols.native and operator in ('|=', '&=', '^='):
                if not (dest.bank == 'STAIN' and operator != '|='
                        or dest.bank == 'CFLAG' and operator == '^=' and type(rhs) is int):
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
                safe_random = (operator in ('+=', '-=') and _shared_random_update(dest, rhs, symbols))
                if not add_const and not safe_random and not (symbols.native and stable_index(dest) and stable_index(rhs)):
                    if not symbols.native or dest.bank not in ('SOURCE', 'BASE', 'MAXBASE', 'CFLAG', 'EXP', 'PALAM', 'JUEL') or operator not in ('+=', '-='):
                        raise Unsupported('update-index')
                    if dest.bank in ('PALAM', 'JUEL') and any(calls(rhs)):
                        if not all(_local_only_index(index, symbols) for index in dest.indices):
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
    def source_lines():
        for n, record in enumerate(physical_lines, 1):
            body = record.removesuffix('\r')
            if ('\r' in body and symbols.native and symbols.engine_ordered and not author and name
                    and not (skip or opening or data_block or marked_debug or macro_skip)
                    and body.count('\r') == 1 and not any(c in body for c in '\x00;"@[]{}')):
                # CR takes one byte, like LF, but does not advance the LF ordinal.
                first, second = record.split('\r', 1)
                def category(part):
                    item = part.strip(' \t\r')
                    if CR_STORE.fullmatch(item):
                        return 'store'
                    return canonical_key(re.split('[ \t]', item, maxsplit=1)[0])
                before = category(first)
                if ((not single or before == 'store' and ops and ops[-1].kind != 'debug-sif')
                        and category(second) in CR_PAIRS.get(before, ())):
                    yield n, first
                    yield n, second
                    continue
            yield n, record

    physical_lines = text.split('\n')
    elide_through = 0
    marked_debug: Block | None = None
    macro_skip: tuple[str, Span] | None = None
    for number, physical in source_lines():
        stop = offset + len(physical.encode('utf-8'))
        at = Span(number, offset, stop - int(physical.endswith('\r')))
        offset = stop + 1
        raw_line = physical.removesuffix('\r')
        if not author and symbols.engine_ordered and '[[' in raw_line:
            raw_line = resolve_conditional_renames(raw_line, symbols)
        line = raw_line.lstrip(' \t')
        if '\r' in line or '\x00' in line:
            reject('control', at)
            continue
        if number <= elide_through or not line and opening is None:
            continue
        if (symbols.native and symbols.engine_ordered and not author and not skip
                and opening is None and not data_block and marked_debug is None):
            marker = line.partition(';')[0].rstrip(' \t')
            if macro_skip is not None:
                if marker == '[ENDIF]':
                    macro_skip = None
                elif marker.startswith(('[', '@')):
                    # Headers and nested directives require package-wide selection.
                    reject('conditional-comment', at)
                    macro_skip = None
                    if marker.startswith('['):
                        continue
                else:
                    continue
                if not marker.startswith('@'):
                    continue
            if (symbols.headers_known and symbols.macro_names is not None
                    and (guard := re.fullmatch(r'\[IF[ \t]+([A-Za-z_][A-Za-z0-9_]*)\]', marker))
                    and guard[1].upper() not in symbols.macro_names):
                macro_skip = (guard[1].upper(), at)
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
                    ordered_join = symbols.native and symbols.engine_ordered and not data_block
                    # Retain physical boundaries while validating declaration atoms.
                    # ReduceArguments ignores one final comma, not an interior hole.
                    vector = False
                    if (ordered_join and name and not (ops or single or blocks or transfer) and joined
                            and (decl := JOIN_DECL.match(joined[0].lstrip(' \t')))):
                        rhs = '\n'.join((joined[0].lstrip(' \t')[decl.end():], *joined[1:])).strip(' \t\n')
                        text_vector = decl[0].upper().startswith('#DIMS')
                        atom = QUOTED.pattern if text_vector else r'(?:0[xX][0-9a-fA-F]{1,16}|-?\w+)'
                        vector = bool(re.fullmatch(atom + r'(?:[ \t\n]*,[ \t\n]*' + atom + r')*[ \t\n]*,?', rhs))
                        if vector and not text_vector:
                            vector = all(_static_integer(v.strip(), symbols) is not None
                                         or re.fullmatch(r'0[xX][0-9a-fA-F]{1,16}', v.strip())
                                         for v in rhs.removesuffix(',').split(','))
                        if vector:
                            line = line.rstrip(' \t').removesuffix(',')
                    elif joined and joined[0].lstrip(' \t').startswith('#'):
                        head = re.fullmatch(
                            r'#DIM(S?)[ \t]+CONST[ \t]+[^\W\d]\w*'
                            r'(?:[ \t]*,[ \t]*([1-9][0-9]{0,6}))?[ \t]*=[ \t]*',
                            joined[0].lstrip(' \t'))
                        if (head and (not head[1] or head[2] or symbols.engine_ordered) and name
                                and not (ops or single or blocks or data_block or transfer)):
                            atom = (QUOTED.pattern if head[1] else
                                    r'(?:0[xX][0-9a-fA-F]{1,16}|-?(?:' + NUMBER.pattern + '))')
                            body = '\n'.join(joined[1:]).strip(' \t\n')
                            vector = re.fullmatch(atom + r'(?:[ \t\n]*,[ \t\n]*' + atom + ')*', body) is not None
                        if not vector:
                            first_row = joined[0].lstrip(' \t')
                            text_head = re.fullmatch(
                                r'#DIMS[ \t]+[^\W\d]\w*(?:[ \t]*,[ \t]*(?:[1-9][0-9]{0,6}|[^\W\d]\w*))?[ \t]*=[ \t]*(.*)',
                                first_row)
                            if (text_head and name
                                    and not (ops or single or blocks or data_block or transfer)):
                                atom = QUOTED.pattern
                                body = '\n'.join((text_head[1], *joined[1:])).strip(' \t\n')
                                vector = re.fullmatch(atom + r'(?:[ \t\n]*,[ \t\n]*' + atom + ')*', body) is not None
                    joined.clear()
                    # Require both axes in source (before implicit TARGET insertion).
                    # Reuse statement() below, then check the single lowered store.
                    joined_store = (symbols.native and not data_block and not line.startswith(('CFLAG:', '#'))
                                    and ';' not in line and ASSIGN.fullmatch(line))
                    expression_join = ordered_join and (JOIN_TEXT.match(line) or JOIN_EXPRESSION.match(line))
                    if (not vector and not joined_store and not expression_join
                            and not re.match(r'(?:SIF|PRINTFORML|CALLF?)[ \t]', line, re.ASCII | re.I)
                            and not (symbols.native and re.match(r'(?ai:PRINTFORMW?|CASE)[ \t]', line))
                            and not re.fullmatch(r'(?ai:(?:IF|ELSEIF))[ \t]+[^;{}\[\]$]+', line)
                            and not (line.startswith('CFLAG:') and not data_block
                                     and not any(c in line for c in ';[]{}\\"')
                                     and (store := ASSIGN.fullmatch(line)) and store[2] in ('=', '+=', '-=')
                                     and '(' in store[1]
                                     and re.fullmatch(r'CFLAG(?::(?:\w+|' + _PAREN + r')){2}', store[1]))):
                        reject('unsupported-join', at)
                        continue
                    # Only complete parenthesized calls; pass the joined line
                    # through the same argument parser as a physical statement.
                    joined_call = line[:4].upper() == 'CALL'
                    if ((line[:3].upper() == 'SIF' or joined_call) and ';' in line
                            or joined_call and not (ordered_join and JOIN_FORM_CALL.match(line))
                            and ('\\' in line or not re.fullmatch(
                                r'(?ai:CALLF?)[ \t]+[^\W\d]\w*[ \t]*\(.*\)[ \t]*', line))):
                        reject('join-boundary', at)
                        continue
                else:
                    # A leading # can separate the two arms of a yen-at
                    # field, not start a directive. Parse the full SET below.
                    continuation = False
                    if (symbols.native and symbols.engine_ordered and line.startswith('#') and joined
                            and (text_set := _text_assignment(joined[0].lstrip(' \t'), symbols))
                            and text_set[3] == '='):
                        prefix = ''.join(joined)
                        start = prefix.rfind(r'%\@')
                        if start >= 0 and prefix.rfind(r'\@') == start + 1:
                            try:
                                # Only test the separator here. The false arm can
                                # span more rows; the joined SET validates its end.
                                arms, end = _conditional_parts(prefix + r'#\@', start + 3)
                                continuation = (len(arms) == 3 and end == len(prefix) + 3
                                                and prefix[start + 3:] == arms[0] + '?' + arms[1])
                            except (Invalid, Unsupported):
                                pass  # Not at an outer arm boundary.
                    if (line.startswith(('}', '[', '$')) or line.rstrip(' \t') == '{' or '[[' in line
                            or line.startswith('#') and not continuation and (joined or not (
                                symbols.native and symbols.engine_ordered and JOIN_DECL.match(line) or
                                re.match(r'#DIMS?[ \t]+CONST[ \t]', line)
                                or re.match(r'#DIMS[ \t]+[^\W\d]\w*(?:[ \t]*,[ \t]*(?:[1-9][0-9]{0,6}|[^\W\d]\w*))?[ \t]*=', line)))):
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
            # SkipWhiteSpace consumes an ordinary comment to EOL. A marker
            # inside it is inert, even if its tail looks like a command.
            if (symbols.native and symbols.engine_ordered and line.startswith(';')
                    and not line.startswith((';#;', ';!;', ';[[', ';![[', ';#[['))):
                continue
            if (symbols.native and name and not skip and not data_block and at.line == number
                    and line.startswith((';#;', ';!;'))):
                body = line[3:].lstrip(' \t')
                word = re.split(r'[ \t]', body, maxsplit=1)[0]
                head = word.upper() if word.isascii() else ''
                printing = head in TEXT or head in FORM_OUTPUT or head in RAW_OUTPUT or head in COLUMN_OUTPUT or head in VALUE_OUTPUT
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
                elif (not single and (not transfer or symbols.engine_ordered) and '[[' not in body
                      and (printing or ';' not in body and (head == 'CALLF' or symbols.engine_ordered
                           and not method and head in DEBUG_ACTIONS))):
                    pure_body = False
                    try:
                        statement('[IF_DEBUG]', at, debug_statement=True, paired=symbols.engine_ordered)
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
                if not symbols.engine_ordered:
                    line = resolve_conditional_renames(line, symbols)
                # Known markers have already been substituted by ReadEnabledLine.
                # A raw line (including its draft spelling) has no operand tokens.
                raw_default = symbols.native and symbols.engine_ordered and (
                    re.split(r'[ \t]', line, maxsplit=1)[0].upper() == (DEFAULT_OUTPUT['default-line'][0] if author else 'PRINTDL'))
                if not raw_default and (has_unresolved_rename(line) if symbols.engine_ordered else '[[' in line or ']]' in line):
                    reject('rename', at)
                    continue
            # DRAWLINEFORM consumes the rest of the physical line as a format too.
            command = re.split(r'[ \t]', line, maxsplit=1)[0].upper()
            text_set = _text_assignment(line, symbols) if symbols.native else None
            if (command not in TEXT and command != 'DRAWLINEFORM'
                    and not (symbols.native and symbols.engine_ordered and command in FORM_COMMANDS)
                    and not (symbols.native and symbols.engine_ordered and command in OUTPUT and OUTPUT[command][1] in ('raw', 'form'))
                    and not (symbols.native and (command == 'THROW' or command in RAW_OUTPUT or command in FORM_OUTPUT or command in COLUMN_OUTPUT or command in VALUE_OUTPUT))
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
            if not match and symbols.native and symbols.engine_ordered:
                match = QUOTED_HEAD.match(label)
                if match and (len(match[0]) > 512 or match[0].lower() != match[0].casefold()
                              or any(ord(c) > 0xffff or not (c.isalpha() or c.isdecimal() or c in '_、')
                                     for c in match[0][1:-2])):
                    match = None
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
    if macro_skip is not None:
        reject('conditional-comment', macro_skip[1])
    finish(len(physical_lines))
    return tuple(units)
