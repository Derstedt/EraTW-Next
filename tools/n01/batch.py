"""Read-only N01 inventory. CLI prints counters only, never source or local names."""
from __future__ import annotations

import argparse
import json
import os
import re
from bisect import bisect_left
import stat
from codecs import BOM_UTF8
from collections import Counter, defaultdict, deque
from dataclasses import asdict, dataclass, field, fields, is_dataclass, replace
from hashlib import sha256
from heapq import merge
from pathlib import Path

from .aliases import resolve_aliases
from .dispatch import may_name
from .dispatch_rules import CALLBACK_ARITIES, LIVE_REQUIRED, SUFFIX_ACTUALS
from .domains import method_domains
from .gates import _fold
from .equivalence import certify_methods, equal_ir, method_candidates
from .expression_rules import INTEGER_ACTIONS
from .format_rules import MISSING_DISPLAY
from .timed_input import render_timed_input
from .core_actions import CORE_KINDS, FORM_WORDS, render_core_action
from .preprocess_rules import EVENT_PREFIX, INDEXED_DISPLAY
from .output_rules import OUTPUT_DRAFT, VALUE_FORMAT
from .control_rules import ORDERED_SCENES
from .inert import INERT_REASONS, inert_reason
from .compiler import (BEGIN_ENTRIES, BitWrite, DebugCase, PostGuard, COMPILER, DEFAULT_OUTPUT, EVENTS, IR_VERSION, OUTPUT_WORDS, PRIVATE_RESERVED, SYSTEM, SYSTEM_NUMBER,
                       RESTART_WORDS, SYSTEM_VARIABLES, Issue, Op, Private, PrivateMatrix, PrivateRef, PrivateText, Span, State, Unit,
                       BareTextPair, _integer_vector_method as vector_signature, _ref_leaf_body, _ref_guard, _writer_extent, _writer_predicate, lower)
from .symbols import BUILTINS, HOST_FUNCTIONS, INSTRUCTION_METHODS, PackageNames, Shared, Symbols, builtin_conflicts
from .ref_rules import (BORROW_SHAPES, COMMAND_SELECTORS, LOCAL_BORROWS, ROLE_PARAMETERS,
                        ROUTED_CALLS, TRY_STEPS)
from .terms import (BareActuals, BareFirst, BareSlot, BareTextSlot, BorrowedIntVector, BorrowedTextVector, Builtin, Button, Call, CopyArray, Counted, DataGroups, Expr, Fill, Format,
                    Choice, FormArgs, FormCall, FormMethod, GetNum, Index, Invalid, Literal, Method, StyleRead, stable_index,
                    LEVEL, NAME, PaddedLiteral, RemoveArray, SharedTextSlot, Slot, SplitText, Store, TextMethod, TextStore,
                    BINARY_POWER, TOKEN, Unsupported, calls, expression, integer_literal, is_text, render)


@dataclass(frozen=True)
class Profile:
    baseline: str = 'unknown'
    dialect: str = 'structured-v4'
    config: str = 'unknown'
    load_order: str = 'unknown'
    overlay: str = 'unknown'
    variants: str = 'unknown'
    aliases: tuple[tuple[str, int], ...] = ()
    system_no_target: bool | None = None
    compati_rand: bool | None = None
    # Explicitly verified non-event integer methods, with no reference/host override.
    verified_methods: tuple[str, ...] = ()

    @classmethod
    def native_rules(cls) -> Profile:
        # An explicit authoring contract, never evidence for an unknown legacy install.
        return cls(dialect='native-rules-v1', config='native-rules-v1',
                   system_no_target=False, compati_rand=False)

    @property
    def adapted(self) -> bool:
        return self.dialect == 'native-rules-v1'

    def __post_init__(self):
        if self.load_order != 'unknown' and (not self.adapted or self.load_order not in ('emuera-enumerated-v1', 'emuera-sorted-v1')):
            raise ValueError('invalid load order')
        if self.adapted and (self.config != self.dialect or self.system_no_target is not False
                             or self.compati_rand is not False or self.verified_methods):
            raise ValueError('invalid native rules')
        switches = (self.system_no_target, self.compati_rand)
        if any(v is not None and type(v) is not bool for v in switches):
            raise ValueError('invalid dialect switch')
        if type(self.verified_methods) is not tuple or any(not NAME.fullmatch(n) for n in self.verified_methods):
            raise ValueError('invalid method list')
        if len({n.casefold() for n in self.verified_methods}) != len(self.verified_methods):
            raise ValueError('ambiguous method list')
        if self.verified_methods or any(v is not None for v in switches):
            if not self.config.strip() or self.config.strip().casefold() == 'unknown':
                raise ValueError('dialect evidence id required')


@dataclass(frozen=True)
class Source:
    path: str
    digest: str | None
    encoding: str

    @property
    def kind(self) -> str:
        return self.path.rsplit('.', 1)[-1].lower()


def _draft_guard(value, minimum=1):
    """Remove only redundant grouping in over-budget binary conditions.

    Use the parser's left-associative precedence, including stricter binding
    on the right. A bare one-dimensional bank denotes its zero cell. The
    draft's structural comparison still rejects any change to the IR.
    """
    if isinstance(value, Slot) and value.indices == (0,):
        return value.bank
    if not isinstance(value, Expr) or len(value.args) != 2:
        return render(value)
    level = LEVEL[value.op]
    left, right = value.args
    text = f'{_draft_guard(left, level)} {value.op} {_draft_guard(right, level + 1)}'
    return f'({text})' if level < minimum else text


@dataclass(frozen=True)
class InactiveSource:
    selected: str
    source: Source
    view_digest: bytes
    skipped: bool

    def identity(self) -> str:
        key = self.selected.encode() + b'\0' + self.source.path.encode() + b'\0' + self.view_digest
        return 'method-source:' + sha256(key).hexdigest()


def _selection_id(views: tuple[InactiveSource, ...]) -> str:
    if len(views) == 1:
        return views[0].identity()  # Keep existing single-pair receipts stable.
    digest = sha256()
    for view in views:
        digest.update(view.identity().encode() + bytes([view.skipped]))
    return 'method-source:' + digest.hexdigest()


def _integer_list_store_draft(op: Op) -> str | None:
    if op.kind != 'integer-list-store':
        return None
    dest, values = op.value
    return '写整数列 ' + dest.render() + (', ' + ', '.join(map(render, values)) if values else '')


def _native_instruction_draft(op: Op) -> str | None:
    """Fixed draft keywords for native instructions."""
    value = op.value
    if op.kind == 'alignment':
        return '对齐 ' + value
    if op.kind == 'wait-any-key':
        return '等候任意键'
    if op.kind == 'force-wait':
        return '强制等候'
    if op.kind == 'dump-rand':
        return '转储随机'
    if op.kind == 'array-shift':
        return '移位数组 ' + ', '.join(map(render, value))
    if op.kind == 'add-character':
        return '添加角色 ' + render(value)
    if op.kind == 'delete-character':
        return '移除角色 ' + render(value)
    if op.kind == 'gcreate':
        return '创建图像 ' + ', '.join(map(render, value))
    if op.kind == 'gdispose':
        return '回收图像 ' + render(value)
    if op.kind == 'set-anime-timer':
        return '动画间隔 ' + str(value)
    if op.kind == 'strlen-form' or op.kind in FORM_WORDS:
        text = value.render() if isinstance(value, Format) else Format((value,)).render()
        return FORM_WORDS.get(op.kind, '插值长度') + ' ' + text
    if op.kind == 'get-millisecond':
        return '读取毫秒'
    return None


def _draft_operand(v, integer_vectors=frozenset()):
    # lower() only has lexical evidence, not the linked callee. A bare
    # actual must round-trip as such; an explicit :0 must not compare equal.
    if type(v) is Call and type(v.args) is BareTextPair:
        return Call(v.name, tuple(BorrowedTextVector(a.bank) for a in v.args))
    if type(v) is Call and type(v.args) is BareFirst:
        borrow = BorrowedTextVector if type(v.args[0]) is SharedTextSlot else BorrowedIntVector
        return Call(v.name, (borrow(v.args[0].bank), *v.args[1:]))
    if (type(v) is Method and type(v.args) is BareFirst and len(v.args) == 1
            and type(v.args[0]) is Slot and not is_text(v.args[0])
            and v.args[0].indices == (0,)):
        return Method(v.name, (BorrowedIntVector(v.args[0].bank),))
    if (type(v) is Method and type(v.args) is BareFirst and len(v.args) == 2
            and v.name.casefold() in integer_vectors
            and type(v.args[0]) is Slot and not is_text(v.args[0])
            and v.args[0].indices == (0,)):
        return Method(v.name, (BorrowedIntVector(v.args[0].bank), v.args[1]))
    return v


@dataclass(frozen=True)
class Build:
    manifest: tuple[Source, ...]
    profile: Profile
    files: dict[str, tuple[Unit, ...]]
    reused: int
    symbols: Symbols
    ir_version: int = IR_VERSION
    compiler: str = COMPILER
    inert: dict[str, str] = field(default_factory=dict)
    inactive: tuple[InactiveSource, ...] | None = None
    method_groups: dict[str, tuple[tuple[str, int], ...]] = field(default_factory=dict)
    engine_order: tuple[str, ...] = ()
    ordered_labels: frozenset[str] = frozenset()

    @property
    def inactive_paths(self) -> frozenset[str]:
        return frozenset(v.source.path for v in self.inactive or () if v.skipped)

    def check_inert(self) -> None:
        empty = {path for path, units in self.files.items() if not units}
        expected = set(self.inert)
        views = self.inactive
        if views is not None:
            if (not isinstance(views, tuple) or not views
                    or any(not isinstance(v, InactiveSource) or v.source not in self.manifest
                           or v.source.path in expected or not self.files.get(v.selected)
                           or type(v.skipped) is not bool for v in views)
                    or len({p for v in views for p in (v.selected, v.source.path)}) != 2 * len(views)
                    or _selection_id(views) != self.profile.variants):
                raise ValueError('invalid inactive evidence')
            expected.update(self.inactive_paths)
        if (empty != expected or any(reason not in INERT_REASONS for reason in self.inert.values())
                or empty and not self.profile.adapted):
            raise ValueError('invalid inert evidence')
        if empty and not empty <= {s.path for s in self.manifest if s.kind == 'erb' and s.digest}:
            raise ValueError('invalid inert evidence')

    def summary(self) -> dict:
        self.check_inert()

        def counts(states):
            totals = Counter(states)
            return {state.name: totals[state] for state in State}

        def inventory(sources):
            groups = [self.files[s.path] for s in sources if s.kind == 'erb']
            file_votes = counts(max(u.state for u in group) for group in groups if group)
            if inert_count := sum(s.path in self.inert for s in sources):
                file_votes['INERT'] = inert_count
            inactive = self.inactive_paths
            if count := sum(s.path in inactive for s in sources):
                file_votes['INACTIVE'] = count
            # Each code votes once per file. A sole diagnostic family may still
            # hide another failure once its syntax is understood.
            blockers = [{i.code for u in g for i in u.issues if i.state == State.BLOCKED} for g in groups]
            gaps = [{i.code for u in g for i in u.issues} for g in groups]
            return {
                'blocked_files_by_reason': dict(Counter(c for codes in blockers for c in sorted(codes))),
                'sole_blocker': dict(Counter(c for codes in blockers if len(codes) == 1 for c in codes)),
                'sole_gap': dict(Counter(c for codes in gaps if len(codes) == 1 for c in codes)),
                'erb': len(groups),
                'erh': sum(s.kind == 'erh' for s in sources),
                'csv': sum(s.kind == 'csv' for s in sources),
                'files': file_votes,
                'units': counts(u.state for group in groups for u in group),
                'adapted_method_returns': counts(u.state for g in groups for u in g if u.adapted_return),
                'diagnostics': dict(Counter(i.code for g in groups for u in g for i in u.issues)),
            }

        return {'stage': 'frontend-only', 'dialect': self.profile.dialect, 'inventory': inventory(self.manifest),
                'erb_subtree': inventory([s for s in self.manifest if s.path.casefold().startswith('erb/')]),
                'reused': self.reused}

    def shared_header(self) -> str:
        """Companion declarations for reimport of the complete editable draft set."""
        def text_header(decl):
            modifier = 'CONST ' if decl.const_strings is not None else ''
            literals = ', '.join(render(Literal(v)) for v in decl.const_strings or decl.initial_strings)
            return f'#DIMS {modifier}{decl.name}, {decl.size} = {literals}\n'

        return ''.join(text_header(d) if d.initial_strings is not None or d.const_strings is not None else
                       f"#DIM CONST {d.name}, {d.size} = {', '.join(map(str, d.const_values))}\n"
                       if d.const_values is not None else
                       f"#DIM {d.name} = {', '.join(map(str, d.initial))}\n" if isinstance(d.initial, tuple) else
                       ('#DIMS ' if d.kind == 'str' else '#DIM ')
                       + ('GLOBAL ' if d.global_save else 'CHARADATA ' if d.chara else '')
                       + ('SAVEDATA ' if d.save else '') + d.name
                       + (f' = {d.initial}' if d.initial is not None else f', {d.size}') + (f', {d.second}' if d.second is not None else '')
                       + (f', {d.third}' if d.third is not None else '') + '\n'
                       for d in self.symbols.shared.values())

    def draft(self, path: str) -> str:
        """Produce an editable copy only for a wholly lowered item. Never patch its source."""
        group = self.files[path]
        if not group or path in self.inert or any(u.state != State.GENERATED for u in group):
            raise ValueError('incomplete source')
        aliases = {value: key for key, value in self.profile.aliases}
        simple = {'debug-if': '调试开始', 'debug-end': '调试结束', 'catch': '捕获', 'end-catch': '结束捕获',
                  'quit': '退出游戏', 'get-time': '读取时间',
                  'wait': '等候', 'else': '否则', 'end': '结束', 'default': '其余', 'end-select': '结束选择',
                  'reset-foreground': '恢复字色', 'reset-background': '恢复底色', 'separator-line': '分隔线',
                  'add-bold': '加粗', 'add-italic': '倾斜', 'input-int': '输入整数', 'input-text': '输入文本',
                  'next': '下次', 'rend': '结束重复', 'wend': '结束当', 'do': '执行', **RESTART_WORDS,
                  'break': '跳出', 'continue': '继续循环', 'fallthrough': '自然结束', 'placeholder': '占位'}
        value_words = {'foreground-rgb': '字色', 'print-values': '逐项输出', 'print-values-line': '逐项输出行',
                       'print-values-wait': '逐项输出等待', 'return-values': '返回'}
        terms = {INDEXED_DISPLAY[0]: INDEXED_DISPLAY[1], **dict(VALUE_FORMAT.values()), **dict(INTEGER_ACTIONS.values()),
                  'html-print': '输出网页', 'redraw': '重绘', 'skip-display': '跳过显示', 'set-font': '设置字体',
                 'print-string': '输出字符串', 'print-string-line': '输出字符串行',
                 'print-string-wait': '输出字符串等待', 'forward': '前跳', 'call-method': '执行方法', 'if': '若式', 'elseif': '另若式', 'select': '选择', 'return': '返回',
                 'load': '读档', 'return-method': '方法返回', 'return-text-method': '方法返回', 'while': '当', 'loop': '循环若',
                 'clear-lines': '清行', 'foreground': '字色', 'background': '底色', 'font-style': '字形'}
        lines = []
        for unit in group:
            params = ', '.join(p.render() for p in unit.params)
            lines.append(f'场景 {unit.source_name}' + (f'({params})' if params else ''))
            prefix = dict(EVENT_PREFIX.values()).get(unit.ops[0].kind) if unit.ops else None
            if prefix:
                lines.append(prefix)
            if unit.local_size is not None:
                lines.append(f'局部容量 {unit.local_size}')
            if unit.locals_size is not None:
                lines.append(f'局部字符串容量 {unit.locals_size}')
            if unit.method:
                lines.append('字符串方法' if unit.returns == 'str' else '方法')
            for decl in unit.private:
                if isinstance(decl, PrivateRef):
                    word = '私有字符串' if decl.text else '私有'
                    lines.append(f'{word} REF {decl.name}' + (', 0, 0' if decl.rank == 2 else ''))
                    continue
                if isinstance(decl, PrivateMatrix):
                    mode = 'DYNAMIC' if decl.dynamic else 'STATIC'
                    lines.append(f'私有 {mode} {decl.name}, {decl.size}, {decl.second}')
                    continue
                if decl.dynamic and decl.const:
                    raise ValueError('dynamic private initializer')
                mode = 'CONST' if decl.const else 'DYNAMIC' if decl.dynamic else 'STATIC'
                if isinstance(decl, PrivateText):
                    suffix = ' = ' + ', '.join(f'"{v}"' for v in decl.initial) if decl.initial else ''
                    lines.append(f'私有字符串 {mode} {decl.name}, {decl.size}{suffix}')
                else:
                    suffix = ' = ' + ', '.join(map(str, decl.initial)) if decl.initial else ''
                    lines.append(f'私有 {mode} {decl.name}, {decl.size}{suffix}')
            for i, op in enumerate(unit.ops):
                if i == 0 and prefix:
                    continue
                value = op.value
                if op.kind == 'debug-sif':
                    lines.append('调试单若 ' + render(value))
                elif op.kind == 'local-anchor':
                    lines.append('局部标记 ' + value)
                elif (instruction := _native_instruction_draft(op)) is not None:
                    lines.append(instruction)
                elif op.kind in ('case-point', 'case-goto'):
                    lines.append(('选择定点 ' if op.kind == 'case-point' else '选择转往 ') + value)
                elif op.kind in ('local-point', 'local-edge'):
                    if type(value) is not str:
                        raise ValueError('local target must be a name string')
                    lines.append(('原生定点 ' if op.kind == 'local-point' else '原生转往 ') + value)
                elif op.kind == 'sif-line':
                    lines.append('插值说 ' + value.render() if isinstance(value, Format) else '说 ' + value)
                elif op.kind in OUTPUT_DRAFT:
                    layout, word = OUTPUT_DRAFT[op.kind]
                    if layout == 'void':
                        lines.append(word)
                        continue
                    if layout == 'triple':
                        body = ', '.join(map(render, value))
                    elif layout == 'form':
                        body = (value if isinstance(value, Format) else Format((value,))).render()
                    else:
                        body = value if layout == 'raw' else render(value)
                    lines.append(word + ' ' + body)
                elif op.kind in value_words:
                    # Preserve operand boundaries, order and repeated calls in one instruction.
                    lines.append(value_words[op.kind] + ' ' + ', '.join(map(render, value)))
                elif op.kind in DEFAULT_OUTPUT:
                    plain, formatted = DEFAULT_OUTPUT[op.kind]
                    if isinstance(value, Format):
                        lines.append(f'{formatted} {value.render()}')
                    else:
                        lines.append(f'{plain} {value}')
                elif isinstance(value, Button):
                    lines.append(OUTPUT_WORDS[op.kind] + ' ' + value.render())
                elif isinstance(value, DataGroups):
                    lines.append(OUTPUT_WORDS[op.kind] + (' ' + value.dest.render() if value.dest else ''))
                    for rows in value.groups:
                        lines.append('候选组')
                        for row in rows:
                            if isinstance(row, str) and '\n' not in row and '\r' not in row:
                                lines.append('原文候选 ' + row)
                            else:
                                form = row if isinstance(row, Format) else Format((row,))
                                lines.append('候选 ' + form.render())
                        lines.append('结束候选组')
                    lines.append('结束随机输出')
                elif op.kind in OUTPUT_WORDS:
                    form = value if isinstance(value, Format) else Format((value,))
                    lines.append(OUTPUT_WORDS[op.kind] + ' ' + form.render())
                elif op.kind in ('try-form', 'try-catch-form', 'call-form', 'try-catch-jump-form'):
                    word = {'try-form': '尝试插值调用', 'try-catch-form': '捕获插值调用',
                            'call-form': '插值调用', 'try-catch-jump-form': '捕获插值转入'}[op.kind]
                    lines.append(word + ' ' + value.render())
                elif isinstance(value, (FormMethod, FormCall)):
                    word = {'call-form-method': '插值执行方法', 'call-form-args': '插值调用',
                            'call-compound-args': '插值调用', 'try-catch-jump-form-args': '捕获插值转入',
                            'try-form-args': '尝试插值调用', 'try-catch-form-args': '捕获插值调用'}[op.kind]
                    args = ', '.join(map(render, value.args))
                    if op.kind == 'call-form-args' and isinstance(value.args, BareActuals):
                        args = value.args[0].bank  # Preserve the bare text actual even on an empty envelope.
                    lines.append(f'{word} {value.form.render()}({args})')
                elif isinstance(value, RemoveArray):
                    lines.append(f'移除数组段 {value.bank}, {render(value.start)}, {render(value.count)}')
                elif op.kind == 'throw':
                    form = value if isinstance(value, Format) else Format((value,))
                    lines.append('抛错 ' + form.render() if value else '抛错')
                elif op.kind == 'plain-text':
                    lines.append('纯文本 ' + value if value else '纯文本')
                elif op.kind == 'plain-format':
                    # Always re-escape literals: plain controls button parsing, not interpolation.
                    form = value if isinstance(value, Format) else Format((value,))
                    lines.append('纯文本插值 ' + form.render())
                elif op.kind in ('text', 'format'):
                    newline = i + 1 < len(unit.ops) and unit.ops[i + 1].kind == 'newline'
                    if isinstance(value, Format):
                        lines.append(('插值说 ' if newline else '插值 ') + value.render())
                    else:
                        lines.append(('说 ' if newline else '接写 ') + str(value))
                elif op.kind == 'if-flag':
                    lines.append(f'若 {aliases[value]}' if value in aliases else f'若式 FLAG:{value}')
                elif op.kind in ('print-data', 'print-data-line'):
                    lines.append('随机输出' if op.kind == 'print-data' else '随机输出行')
                    for choice in value:
                        form = choice if isinstance(choice, Format) else Format((choice,))
                        lines.append('候选 ' + form.render())
                    lines.append('结束随机输出')
                elif op.kind in ('swap-text', 'swap-int'):
                    lines.append('交换 ' + ', '.join(map(render, value)))
                elif op.kind == 'replace-result':
                    lines.append('正则替换至结果 ' + ', '.join(map(render, value.args)))
                elif isinstance(value, SplitText):
                    lines.append('拆分 ' + value.render())
                elif isinstance(value, CopyArray):
                    lines.append(f'复制数组 "{value.source}", "{value.dest}"')
                elif op.kind == 'clear-array':
                    lines.append('清空数组 ' + value)
                elif op.kind == 'clear-text':
                    lines.append('清空整列 ' + value)
                elif op.kind == 'fill-row':
                    lines.append('整列 ' + ', '.join(render(item) for item in value if item is not None))
                elif isinstance(value, Fill):
                    lines.append('整列 ' + value.render())
                elif isinstance(value, Counted):
                    lines.append('重复 ' + render(value.limit) if op.kind == 'repeat' else '计数 ' + value.render())
                elif isinstance(value, TextStore):
                    lines.append('赋值 ' + value.render(append=op.kind == 'append-text', operand=op.kind == 'string-store'))
                elif op.kind == 'reset-stain':
                    lines.append('重置污渍 ' + value.bank)
                elif op.kind == 'character-column':
                    dest, column, byte, *bounds = value
                    suffix = ''.join(', ' + str(n) for n in bounds if n is not None)
                    lines.append(f'全员写列 {dest.bank}, {render(column)}, {render(byte)}' + suffix)
                elif op.kind in ('timed-int', 'timed-text', 'timed-one-text'):
                    lines.append(render_timed_input(op.kind, value))
                elif op.kind == 'timed-input':
                    lines.append('限时输入整数 ' + ', '.join(map(str, value)))
                elif op.kind == 'timed-wait':
                    lines.append(f'限时等候 {render(value[0])}, {value[1]}')
                elif op.kind in ('sprite-create', 'sprite-dispose', 'gdraw-sprite', 'limit'):
                    word = {'sprite-create': '创建精灵', 'sprite-dispose': '释放精灵',
                            'gdraw-sprite': '绘制精灵', 'limit': '限幅'}[op.kind]
                    lines.append(word + ' ' + ', '.join(map(render, value)))
                elif op.kind == 'sort-vectors':
                    lines.append('联动排序 ' + ', '.join(value))
                elif op.kind == 'array-sort':
                    head, order, start, count = value
                    lines.append(f'数组排序 {head.bank}, {order}, {render(start)}'
                                 + (', ' + render(count) if count is not None else ''))
                elif op.kind == 'text-list-store':
                    dest, values = value
                    fields = (render(Literal(item) if isinstance(item, str) else item) for item in values)
                    lines.append('赋值 ' + dest.render() + " '= " + ', '.join(fields))
                elif (int_list := _integer_list_store_draft(op)) is not None:
                    lines.append(int_list)
                elif op.kind in ('local-retry-point', 'local-retry-edge'):
                    lines.append(('重试定点 ' if op.kind == 'local-retry-point' else '重试转往 ') + value)
                elif op.kind == 'times':
                    dest, factor = value
                    # The factor is the source decimal token, not a binary float.
                    lines.append(f'倍率写入 {dest.render()}, {factor}')
                elif op.kind == 'power':
                    dest, base, exponent = value
                    lines.append(f'求幂写入 {dest.render()}, {render(base)}, {render(exponent)}')
                elif op.kind == 'try-original-name':
                    lines.append(f'原名尝试调用 {op.exact_target}()')
                elif isinstance(value, (Call, Store)):
                    word = {'call': '调用', 'jump': '转入', 'trycall': '尝试调用',
                            'tryjump': '尝试转入', 'store': '赋值', 'character-update': '赋值', 'indexed-store': '赋值'}[op.kind]
                    if (self.engine_order and op.kind == 'store' and isinstance(value.value, Expr)
                            and len(TOKEN.findall(render(value.value))) > 128):
                        # Preserve the original tree without spending the source budget on redundant parentheses.
                        lines.append(f'{word} {value.dest.render()} {value.operator} {_draft_guard(value.value)}')
                    else:
                        lines.append(f'{word} {value.render()}')
                elif op.kind in CORE_KINDS:
                    lines.append(render_core_action(op.kind, value))
                elif op.kind == 'save':
                    number, note = value
                    title = render(Literal(note)) if self.symbols.native else f'"{note}"'
                    lines.append(f'存档 {number}, {title}')
                elif op.kind == 'custom-bar':
                    form = value if isinstance(value, Format) else Format((value,))
                    lines.append('自定分隔线 ' + form.render())
                elif isinstance(value, BitWrite):
                    word = {'setbit': '置位', 'clearbit': '清位', 'invertbit': '翻位'}[op.kind]
                    lines.append(f'{word} {value.dest.render()}, ' + ', '.join(map(render, value.bits)))
                elif op.kind == 'case' and isinstance(value[0], DebugCase):
                    lines.append('调试取值 ' + str(value[0].value))
                elif op.kind == 'case':
                    items = (render(v) if isinstance(v, (Literal, GetNum, Slot, Method, Expr, Choice)) else str(v) for v in value)
                    lines.append('取值 ' + ', '.join(items))
                elif op.kind == 'begin':
                    lines.append('切换场景 ' + value)
                elif isinstance(value, PostGuard):
                    comparison = '' if value.equals is None else f' == {value.equals}'
                    lines.append(f'{terms[op.kind]} {value.dest.render()}++{comparison}')
                elif op.kind in terms:
                    text = render(value)
                    if (self.profile.adapted and op.kind in ('if', 'elseif') and isinstance(value, Expr)
                            and len(TOKEN.findall(text)) > 128):
                        text = _draft_guard(value)
                    lines.append(f'{terms[op.kind]} {text}')
                elif op.kind != 'newline':
                    lines.append(simple[op.kind])
        text = '\n'.join(lines) + '\n'
        check = lower(text.encode(), author=True, aliases=dict(self.profile.aliases), symbols=self.symbols)
        if self.engine_order:
            check = list(check)
            # Rebuild only positions whose linked target took a whole array. Nested
            # method calls must retain lexical bare-name evidence through draft checks.
            positions = {call.name: {i for i, arg in enumerate(call.args)
                                    if isinstance(arg, (BorrowedIntVector, BorrowedTextVector))}
                         for unit in group for call in calls(unit.ops) if isinstance(call, Method)}
            for i, unit in enumerate(check):
                tails = {}
                for call in calls(unit.ops):
                    if not isinstance(call, Method) or not positions.get(call.name):
                        continue
                    bare = {0} if isinstance(call.args, BareFirst) else getattr(call.args, 'bare', ())
                    fixed = {j: (BorrowedTextVector if is_text(arg) else BorrowedIntVector)(arg.bank)
                             for j, arg in enumerate(call.args) if j in bare and j in positions[call.name]
                             and isinstance(arg, Slot)}
                    tails[id(call)] = set(), (), fixed
                if tails:
                    check[i] = replace(unit, ops=_explicit_methods(unit.ops, tails))
        # Reconstruct only proven borrowed actuals in this file. A nested
        # call must not collapse into an ordinary by-value read of cell zero.
        integer_vectors = {call.name for unit in group for call in calls(unit.ops)
                           if type(call) is Method and len(call.args) == 2
                           and type(call.args[0]) is BorrowedIntVector}

        borrowed = {call.name: {i for i, arg in enumerate(call.args)
                                if isinstance(arg, (BorrowedIntVector, BorrowedTextVector))}
                    for u in group for op in u.ops if type(call := op.value) is Call
                    and any(isinstance(arg, (BorrowedIntVector, BorrowedTextVector)) for arg in call.args)}

        # A bare text actual alone proves no REF. Restore only linked writer sites;
        # form, arity, type and each lexical bank still compare independently.
        reference_forms = {(i, j) for i, u in enumerate(group) for j, op in enumerate(u.ops)
                           if type(op.value) is FormCall and op.value.args
                           and all(type(a) is BorrowedTextVector for a in op.value.args)}

        def draft_value(value, position):
            if (self.engine_order and type(value) is FormCall and isinstance(value.args, BareActuals)
                    and position in reference_forms
                    and len(value.args) in (1, 2) and value.args.bare == set(range(len(value.args)))):
                return FormCall(value.form, tuple(BorrowedTextVector(a.bank) for a in value.args))
            if self.engine_order and type(value) is Call and value.name in borrowed and hasattr(value.args, 'bare'):
                return Call(value.name, tuple((BorrowedTextVector if is_text(a) else BorrowedIntVector)(a.bank)
                                              if i in value.args.bare and i in borrowed[value.name] and isinstance(a, Slot)
                                              else a for i, a in enumerate(value.args)))
            return _draft_operand(value, integer_vectors)

        def semantics(units):
            if integer_vectors:
                rewritten = []
                for unit in units:
                    tails = {id(call): (set(), (), {0: value.args[0]}) for call in calls(unit.ops)
                             if (value := _draft_operand(call, integer_vectors)) is not call
                             and type(call) is Method and len(call.args) == 2}
                    rewritten.append(replace(unit, ops=_explicit_methods(unit.ops, tails)) if tails else unit)
                units = rewritten
            return [(u.source_name, u.params, u.returns, u.local_size, u.locals_size,
                     [(type(d), d._replace(at=None)) for d in u.private],
                     [(op.kind, draft_value(op.value, (i, j))) for j, op in enumerate(u.ops)])
                    for i, u in enumerate(units)]

        if semantics(check) != semantics(group):
            raise ValueError('cannot round-trip draft')
        return text

    def provenance(self) -> dict:
        """Local only: join operations/diagnostics to this manifest by path."""
        return {'compiler': self.compiler, 'ir': self.ir_version, 'profile': asdict(self.profile),
                'sources': [asdict(s) for s in self.manifest]}


def enumerate_inputs(root: Path, drafts: bool) -> list[Path]:
    allowed = {'.erb', '.erh', '.csv'}
    if drafts:
        allowed.add('.story')
    todo = [root]
    files = []
    while todo:
        path = todo.pop()
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError('linked input')
        if stat.S_ISDIR(info.st_mode):
            todo.extend(path.iterdir())
        elif path.suffix.lower() in allowed:
            if not stat.S_ISREG(info.st_mode):
                raise ValueError('not a regular file')
            files.append(path)
    return sorted(files, key=lambda p: p.relative_to(root).as_posix())


def engine_order(root: Path, scripts: set[str], *, sorted_mode: bool) -> tuple[str, ...]:
    """Model Config.GetFiles: recursive child directories first, then this layer."""
    result: list[str] = []

    def visit(directory: Path, relative: str) -> None:
        directories: list[os.DirEntry] = []
        files: list[tuple[str, str]] = []
        with os.scandir(directory) as scan:
            entries = list(scan)
        for entry in entries:
            if entry.is_dir(follow_symlinks=False):
                directories.append(entry)
            elif entry.is_file(follow_symlinks=False):
                rel = (relative + '/' if relative else '') + entry.name
                if rel in scripts:
                    files.append((entry.name, rel))
        if sorted_mode:
            # Compare UTF-16 code units without expanding a scalar (e.g. sharp s).
            def ordinal(name):
                return ''.join(c.upper() if len(c.upper()) == 1 else c for c in name).encode('utf-16-be')
            directories.sort(key=lambda e: ordinal(e.name))
            files.sort(key=lambda item: ordinal(item[0]))
        for entry in directories:
            visit(Path(entry.path), (relative + '/' if relative else '') + entry.name)
        result.extend(rel for _, rel in files)

    visit(root, '')
    if len(result) != len(scripts) or set(result) != scripts:
        raise ValueError('incomplete engine order')
    return tuple(result)


def _branch_method_domain(unit: Unit, index: int) -> frozenset[str] | None:
    """Only an entry IF/ELSE immediately followed by CALLFORMF Stem{LOCAL:n}."""
    if unit.issues or index != 5:
        return None
    # Both normal paths overwrite the same cell. No incoming jump, loop,
    # catch, intervening instruction or computed axis can bypass either write.
    test, yes, other, no, end = unit.ops[:index]
    call = unit.ops[index].value
    if (test.kind not in ('if', 'if-flag') or not stable_index(test.value)
            or other.kind != 'else' or end.kind != 'end' or len(call.form.fragments) != 2
            or not all(map(stable_index, call.args))):
        return None
    stem, cell = call.form.fragments
    if (type(stem) is not str or not NAME.fullmatch(stem) or type(cell) is not Slot
            or cell.bank != 'LOCAL' or len(cell.indices) != 1 or type(cell.indices[0]) is not int):
        return None
    for arm in (yes, no):
        if (arm.kind != 'store' or arm.value.operator != '=' or type(arm.value.dest) is not Slot
                or arm.value.dest != cell or type(arm.value.value) is not int or not 0 <= arm.value.value < 2**63):
            return None
    # An if-flag stores the FLAG index, not the condition's truth value.
    arms = (yes, no)
    if test.kind == 'if' and type(test.value) is int:
        arms = (yes if test.value else no,)
    return frozenset(stem + str(arm.value.value) for arm in arms)


def _method_domain(unit: Unit, form: Format) -> Format:
    """Link-only view of %private constant cell%{integer slot}; preserve the runtime form."""
    if unit.issues or len(form.fragments) != 2:
        return form
    prefix, number = form.fragments
    if (not isinstance(prefix, SharedTextSlot) or len(prefix.indices) != 1
            or type(number) is not Slot or is_text(number)):
        return form
    index, = prefix.indices
    key = prefix.bank.casefold()
    matches = [d for d in unit.private if d.name.casefold() == key]
    if len(matches) != 1 or any(p.dest.bank.casefold() == key for p in unit.params):
        return form
    decl, = matches
    if (not isinstance(decl, PrivateText) or decl.name != prefix.bank or not decl.const or decl.dynamic
            or type(index) is not int or not 0 <= index < decl.size or len(decl.initial) != decl.size):
        return form
    # Only identifier runs can be substituted into the template grammar. In
    # particular, never reinterpret an initializer as a wildcard or padding.
    text = decl.initial[index]
    return Format((text, number)) if len(text) < 512 and NAME.fullmatch(text) else form


def _template(form: Format, *, exact: bool = False) -> tuple[str, ...]:
    # Only literal identifier runs are fixed. Integer holes are decimal; a text
    # hole may be empty or consume any run, including separators in the name.
    return tuple((part if exact else part.casefold().upper()) if isinstance(part, str) else
                 '*' if isinstance(part, PaddedLiteral) or is_text(part) else '#'
                 for part in form.fragments)


def _candidates(template: tuple[str, ...], index: list[tuple[str, str]]):
    prefix = '' if template[0] in ('#', '*') else template[0]
    suffix = '' if template[-1] in ('#', '*') else template[-1]
    # More holes: fall back to the conservative prefix/suffix envelope, not
    # exponential wildcard backtracking. Empty candidate sets are meaningful.
    matcher = None
    if sum(p in ('#', '*') for p in template) <= 2:
        matcher = re.compile(''.join('[0-9]+' if p == '#' else '.*' if p == '*' else re.escape(p)
                                     for p in template))
    for i in range(bisect_left(index, (prefix, '')), len(index)):
        folded, name = index[i]
        if not folded.startswith(prefix):
            break
        if folded.endswith(suffix) and (matcher is None or matcher.fullmatch(folded)):
            yield name


def _try_envelope(template: tuple[str, ...], index: list[tuple[str, str]]) -> tuple[str, ...]:
    # These slots stand for arbitrary values of the right type, never actual
    # caller cells. Cache only this shape, not a site's constants or choices.
    if len(template) > 32:
        return tuple(_candidates(template, index))
    holes = {'*': Slot('ARGS', (0,)), '#': Slot('ARG', (0,))}
    shape = Format(tuple(holes.get(p, p) for p in template))
    # Cheap necessary conditions before the bounded all-splits matcher. In
    # particular, a text hole can cross any number of copies of this anchor.
    anchor = max((p for p in template[1:-1] if p not in holes), key=len, default='')
    digits = template.count('#')
    decimal = re.compile('[0-9]').findall
    broad, hits = [], []
    for name in _candidates(template, index):
        broad.append(name)
        spelling = _fold(name)
        if (len(spelling) > 512 or anchor in spelling and (not digits or len(decimal(spelling)) >= digits)
                and may_name(shape, spelling)):
            hits.append(name)
    # Never turn a nonempty envelope into a newly admitted TRY miss.
    return tuple(hits or broad)


def _explicit_methods(value, tails: dict[int, tuple]):
    """Rewrite only linked IR. Walk children first so outer calls keep completed inner arguments."""
    if isinstance(value, Call) and id(value) in tails:
        text_positions, _, holes = tails[id(value)]
        args = (holes[i] if i in holes else _explicit_methods(arg, tails)
                for i, arg in enumerate(value.args))
        return Call(value.name, tuple(Builtin('TOSTR', (arg,)) if i in text_positions else arg
                                      for i, arg in enumerate(args)))
    if isinstance(value, tuple):
        items = tuple(_explicit_methods(item, tails) for item in value)
        if all(a is b for a, b in zip(items, value)):
            return value
        return type(value)(*items) if hasattr(value, '_fields') else items
    if not is_dataclass(value):
        return value
    changes = {}
    for field in fields(value):
        original = getattr(value, field.name)
        child = _explicit_methods(original, tails)
        if child is not original:
            changes[field.name] = child
    if isinstance(value, Method) and id(value) in tails:
        text_positions, defaults, fixed = tails[id(value)]
        args = changes.get('args', value.args)
        changes['args'] = tuple(fixed[i] if i in fixed else Builtin('TOSTR', (arg,)) if i in text_positions else arg
                                for i, arg in enumerate(args)) + defaults
    return replace(value, **changes) if changes else value


def _same_static_procedure(unit: Unit) -> bool:
    if (unit.method or unit.returns is not None or len(unit.private) not in (2, 3)
            or len(unit.params) not in (2, 3)):
        return False
    if any(type(d) is not Private or d.size != 1 or d.dynamic or d.const or d.initial
           for d in unit.private):
        return False
    private_names = {d.name for d in unit.private}
    int_params = set()
    args_seen = False
    for param in unit.params:
        dest = param.dest
        if type(dest) is not Slot or dest.indices != (0,):
            return False
        if dest.bank == 'ARGS':
            if args_seen or type(param.default) is not Literal:
                return False
            args_seen = True
        elif dest.bank in private_names and type(param.default) is int:
            if dest.bank in int_params:
                return False
            int_params.add(dest.bank)
        else:
            return False
    if len(int_params) != 2:
        return False
    temp = private_names - int_params
    if len(unit.private) == 3:
        if not args_seen or len(temp) != 1 or len(unit.params) != 3:
            return False
        temp_name, = temp
    else:
        if args_seen or temp or len(unit.params) != 2:
            return False
        temp_name = None
    allowed = {'if', 'elseif', 'else', 'end', 'store', 'format', 'text', 'newline',
               'reset-foreground', 'foreground', 'set-font', 'wait'}
    if any(op.kind not in allowed for op in unit.ops):
        return False

    def pure(value):
        if type(value) is int:
            return True
        if type(value) is Slot:
            return not is_text(value) and value.bank in int_params and value.indices == (0,)
        if type(value) is Builtin:
            return value.name == 'MAX' and all(pure(arg) for arg in value.args)
        if type(value) is Expr:
            return (len(value.args) == 2 and value.op in ('+', '-', '*', '/')
                    and all(pure(arg) for arg in value.args))
        return False

    local_ready = False
    temp_ready = False

    def scan(value):
        if isinstance(value, (Call, Method, TextMethod, FormCall, FormMethod, FormArgs)):
            return False
        if type(value) is Slot:
            if temp_name is not None and value.bank == temp_name:
                if not temp_ready:
                    return False
            elif value.bank == 'LOCAL':
                if not local_ready or value.indices != (0,):
                    return False
            elif value.bank == 'LOCALS':
                if value.indices != (1,):
                    return False
            return scan(tuple(value.indices))
        if value is None or type(value) in (int, str):
            return True
        if isinstance(value, tuple):
            return all(scan(item) for item in value)
        if is_dataclass(value):
            return all(scan(getattr(value, f.name)) for f in fields(value))
        return False

    depth = 0
    for op in unit.ops:
        if op.kind == 'if':
            depth += 1
        elif op.kind == 'end':
            depth -= 1
            if depth < 0:
                return False
        if op.kind != 'store':
            if not scan(op.value):
                return False
            continue
        store = op.value
        if type(store) is not Store:
            return False
        dest = store.dest
        if (type(dest) is not Slot or dest.indices != (0,) or is_text(dest)
                or len(dest.indices) != 1 or type(dest.indices[0]) is not int):
            return False
        if dest.bank == temp_name:
            if not temp_ready:
                if depth or store.operator != '=' or not pure(store.value):
                    return False
                temp_ready = True
            elif not scan(store.value):
                return False
        elif dest.bank == 'LOCAL':
            if (depth or store.operator != '=' or local_ready
                    or not (pure(store.value)
                            or (type(store.value) is StyleRead and store.value.name == 'GETCOLOR')
                            or (type(store.value) is Builtin and store.value.name == 'GETCOLOR'
                                and store.value.args == ()))):
                return False
            local_ready = True
        else:
            return False
    return (temp_name is None or temp_ready) and depth == 0


def same_body(first: Unit, other: Unit) -> bool:
    """Compare all semantic fields, never coordinates. Named tuples of
    distinct IR types can otherwise compare equal as plain tuples.
    """
    if (first.name != other.name or first.source_name != other.source_name
            or first.name in SYSTEM or SYSTEM_NUMBER.fullmatch(first.name)
            or first.method or other.method
            or first.local_size != other.local_size or first.locals_size != other.locals_size
            or any(op.kind == 'placeholder' for op in first.ops)
            or first.issues or other.issues or not first.ops or len(first.ops) != len(other.ops)):
        return False

    # One by-value static parameter cell is overwritten on every entry. A single
    # extra dynamic non-const scalar may carry 0/1 initializer and is not a
    # parameter; any other static state would be shared across definitions.
    if first.private or other.private:
        if not equal_ir(first.private, other.private):
            return False
        if not _same_static_procedure(first):
            if len(first.params) != 1:
                return False
            param, = first.params
            if type(param.default) is not int or type(param.dest) is not Slot:
                return False
            static_param = None
            dynamic_extra = []
            for cell in first.private:
                if type(cell) is not Private or cell.size != 1 or cell.const:
                    return False
                if not cell.dynamic:
                    if cell.initial or static_param is not None:
                        return False
                    if param.dest != Slot(cell.name, (0,)):
                        return False
                    static_param = cell
                else:
                    if cell.initial != () and len(cell.initial) != 1:
                        return False
                    dynamic_extra.append(cell)
            if static_param is None or len(dynamic_extra) > 1:
                return False
            if any(param.dest.bank.casefold() == cell.name.casefold() for cell in dynamic_extra):
                return False
    return (equal_ir(first.params, other.params) and first.returns is other.returns is None
            and equal_ir(first.ops, other.ops))


def placeholder_pair(empty: Unit, actual: Unit) -> bool:
    # Caller verifies exact count, common file and complete declaration scan.
    return (empty.source_name == actual.source_name and empty.name not in SYSTEM
            and not SYSTEM_NUMBER.fullmatch(empty.name)
            and all(not (u.params or u.private or u.method or u.issues or u.local_size or u.locals_size)
                    for u in (empty, actual))
            and len(empty.ops) == 1 and (empty.empty_candidate or empty.ops[0].kind == 'placeholder')
            and bool(actual.ops) and actual.ops[0].kind not in ('fallthrough', 'placeholder'))


def _format_leaf(unit: Unit) -> bool:
    """An interpolated method may branch and return, not mutate or call back."""
    if (not unit.method or not unit.ops or any(p.default is None for p in unit.params)
            or any(isinstance(d, PrivateRef) for d in unit.private)):
        return False
    for op in unit.ops:
        if op.kind in ('else', 'end'):
            continue
        if op.kind not in ('if', 'elseif', 'return-method', 'return-text-method'):
            return False
        if not stable_index(op.value.key if isinstance(op.value, GetNum) else op.value):
            return False
    return True


def _format_method(root: Unit, files, names, package: PackageNames, *, ordered=False) -> bool:
    if _format_leaf(root):
        return True
    # Not a purity proof. Keep live calls, including local writes, in source order.
    # Only a two-integer string method can opt into this closed, acyclic subgraph.
    if (root.returns != 'str' or len(root.params) != 2
            or any(is_text(p.dest) or type(p.default) is not int for p in root.params)):
        return False
    return _closed_method_graph(root, files, names, package, padded=ordered)


def _format_public_store(unit: Unit, store, *, root: bool) -> bool:
    if root or not unit.method or unit.returns != 'int' or type(store) is not Store:
        return False
    if store.operator != '=' or type(store.value) is not int or store.value != 1:
        return False
    dest = store.dest
    if type(dest) is not Slot or dest.bank != 'CFLAG' or len(dest.indices) != 2:
        return False
    owner, column = dest.indices
    if type(column) is not int or not 0 <= column <= 2147483647:
        return False
    if len(unit.params) != 1 or len(unit.private) != 1:
        return False
    param, = unit.params
    decl, = unit.private
    if (type(decl) is not Private or decl.size != 1 or decl.dynamic or decl.const or decl.initial
            or type(param.default) is not int or type(param.dest) is not Slot
            or param.dest.indices != (0,) or param.dest.bank != decl.name):
        return False
    return (type(owner) is Index and type(owner.value) is Slot and not is_text(owner.value)
            and owner.value.bank == decl.name and owner.value.indices == (0,))


def _closed_method_graph(root: Unit, files, names, package: PackageNames, *, padded=False) -> bool:
    """Check static edges. link_form separately binds the full CALLFORMF domain."""
    active, done = set(), set()
    stack = [(root, False, True)]
    while stack:
        unit, leaving, is_root = stack.pop()
        if leaving:
            active.remove(unit.name)
            done.add(unit.name)
            continue
        if unit.name in done:
            continue
        if (unit.name in active or not unit.method or not unit.ops or unit.issues
                or any(p.default is None for p in unit.params) or any(isinstance(d, PrivateRef) for d in unit.private)):
            return False
        active.add(unit.name)
        stack.append((unit, True, is_root))
        local = {'LOCAL', 'LOCALS', 'ARG', 'ARGS'} | {d.name for d in unit.private}
        # Only ordered, by-value nested methods can use the extended body.
        # In particular this never widens the predicate used inside a REF writer.
        extended = padded and not is_root
        for i, op in enumerate(unit.ops):
            if op.kind in ('store', 'text-store', 'string-store', 'append-text'):
                if not stable_index(op.value.dest) or (op.value.dest.bank not in local and not (
                        root.returns == 'str' and op.kind == 'store'
                        and _format_public_store(unit, op.value, root=is_root))):
                    return False
            elif extended and op.kind == 'call-form-method':
                # Leave lookup and argument evaluation on native CALLFORMF. A
                # private two-cell name must never become a guessed static edge.
                if (not isinstance(op.value, FormMethod) or len(op.value.form.fragments) != 2
                        or not all(isinstance(v, Slot) and v.bank in local and stable_index(v)
                                   for v in (*op.value.form.fragments, *op.value.args))):
                    return False
            elif extended and op.kind in ('remove-array', 'clear-array', 'for'):
                bank = (op.value if op.kind == 'clear-array' else op.value.bank if op.kind == 'remove-array'
                        else op.value.counter.bank)
                if bank not in local:
                    return False
            elif extended and op.kind in ('next', 'while', 'wend', 'break', 'debug-if', 'debug-end'):
                pass
            elif op.kind not in ('if', 'if-flag', 'elseif', 'else', 'end', 'select', 'case', 'default',
                                 'end-select', 'call-method', 'return-method', 'return-text-method', 'throw'):
                return False
            for edge in calls(op.value):
                targets = names.get(edge.name, ())
                if not isinstance(edge, Method) or len(targets) != 1 or package.labels[edge.name] != 1:
                    return False
                path, index = targets[0]
                target = files[path][index]
                if (extended and op.kind == 'call-method' and edge is op.value and type(edge) is TextMethod
                        and i and i + 1 < len(unit.ops) and unit.ops[i - 1].kind == 'debug-if'
                        and unit.ops[i + 1].kind == 'debug-end' and _ref_arguments(unit, target, edge)):
                    # The compiler checks the no-callback REF debug leaf. Normal
                    # linker propagation still blocks any rejected declaration.
                    continue
                stack.append((target, False, False))
    return True


def _ref_indices(value):
    """Literal reads and removal positions in a locally certified integer REF body.

    Live axes stay on the original operand for host bounds checks.
    """
    # A matrix is not the borrowed vector. Traverse its axes for nested reads.
    if type(value) is SharedTextSlot and len(value.indices) == 1:
        axis, = value.indices
        index = axis.value if isinstance(axis, Index) else axis
        if type(index) is int:
            yield index
    elif isinstance(value, tuple):
        for item in value:
            yield from _ref_indices(item)
    elif is_dataclass(value):
        if type(value) is Method and len(value.args) == 3 and type(value.args[1]) is int:
            yield value.args[1]
        for field in fields(value):
            yield from _ref_indices(getattr(value, field.name))


def _integer_vector_method(unit: Unit) -> bool:
    return unit.method is not None and vector_signature(unit.params, unit.private, unit.returns)


def _integer_vector_actual(caller: Unit, arg, symbols: Symbols | None):
    if type(arg) is not Slot or is_text(arg) or arg.indices != (0,):
        return None
    bank = arg.bank
    if any(isinstance(d, PrivateRef) and d.name == bank for d in caller.private):
        return None
    decl = next((d for d in caller.private if type(d) is Private and d.name == bank), None)
    if decl is not None:
        return bank if not decl.const and not decl.dynamic and decl.size >= 1 else None
    if symbols is None:
        return None
    shared = symbols.shared.get(bank)
    if (shared is not None and shared.name == bank and shared.kind == 'int'
            and not shared.chara and shared.second is None and shared.const_values is None
            and shared.size >= 1 and symbols.macro_names is not None
            and bank not in symbols.macro_names and bank not in symbols.constant_keys
            and bank.casefold() not in symbols.methods
            and not any(d.name.upper() == bank.upper() for d in caller.private)):
        return bank
    return None


def _integer_ref_edge(caller: Unit, target: Unit, op: Op, call: Method, extents: dict[str, int]) -> bool:
    """Strictly descending REF roles: owner -> reader -> remover.

    Check outgoing as well as incoming edges: a by-value lookalike must
    never receive a borrowed vector as an implicit cell-zero argument.
    """
    if (type(call) is not Method or target.returns != 'int' or len(target.params) not in (2, 3)
            or target.params[0].default is not None or not call.args
            or not isinstance(call.args[0], SharedTextSlot) or call.args[0].indices != (0,)):
        return False
    vector = call.args[0].bank
    if len(target.params) == 2:
        # A one-cell declaration cannot be distinguished from a scalar here.
        return ((isinstance(call.args, BareFirst) or type(call.args[0]) is BareTextSlot)
                and not any(isinstance(d, PrivateRef) for d in caller.private)
                and any(isinstance(d, PrivateText) and d.name == vector and not d.const
                        and d.size > 1 and d.size >= extents[target.name] for d in caller.private)
                and not any(calls(call.args)))
    if (type(call.args[0]) is not BareTextSlot or len(call.args) != 3 or op.kind != 'if'
            or caller.returns != 'int' or len(caller.params) != 2
            or caller.params[0].default is not None or caller.params[0].dest.bank != vector
            or target.params[2].default is not None or call.args[1] is None):
        return False
    counter = call.args[2]
    return (type(counter) is BareSlot and counter == caller.params[1].dest and counter.indices == (0,)
            and type(caller.params[1].default) is int
            and any(isinstance(d, Private) and d.name == counter.bank and d.size == 1 and not d.const
                    for d in caller.private))


def _ref_arguments(caller: Unit, target: Unit, call: TextMethod) -> bool:
    """REF transports a private vector identity, never the value of its first cell."""
    refs = {d.name: d for d in target.private if isinstance(d, PrivateRef)}
    if (not refs or len(refs) != len(target.params) or len(call.args) != len(target.params)
            or len({p.dest.bank for p in target.params}) != len(target.params)):
        return False
    owned = {d.name: d for d in caller.private if isinstance(d, (Private, PrivateText))}
    for param, arg in zip(target.params, call.args):
        ref = refs.get(param.dest.bank)
        if ref is None or param.default is not None:
            return False
        slot = SharedTextSlot if ref.text else Slot
        if (type(param.dest) is not slot or param.dest.indices != (0,)
                or type(arg) is not slot or arg.indices != (0,)):
            return False
        decl = owned.get(arg.bank)
        if not isinstance(decl, PrivateText if ref.text else Private) or decl.const:
            return False
    return True


class LinkedFiles(dict):
    def __init__(self, *args, ordered_labels=frozenset(), **kwargs):
        super().__init__(*args, **kwargs)
        self.ordered_labels = ordered_labels


def _procedure_borrows(owner, target, call, refs, symbols=None, *, static_try=False):
    # Bare names are cell reads in value positions and array identities at REF positions.
    fixed = {}
    for i, (param, actual) in enumerate(zip(target.params, call.args)):
        if actual is None:
            value = param.default
            if value is None:
                raise Invalid('arity')
            fixed[i] = Expr('-', (-value,)) if isinstance(value, int) and value < 0 else value
    args = tuple(fixed.get(i, arg) for i, arg in enumerate(call.args))
    Call(call.name, args).values_for(target.params)
    declarations = {d.name: d for d in owner.private}
    bare = {0} if isinstance(call.args, BareFirst) else getattr(call.args, 'bare', ())
    for i, (param, actual) in enumerate(zip(target.params, args)):
        ref = refs.get(param.dest.bank)
        if ref is None:
            continue
        if not isinstance(actual, Slot):
            raise Invalid('ref-argument')
        decl = declarations.get(actual.bank)
        shape = (ref.rank, ref.text)
        # ConvertArg matches the token, not the subscript, for a rank-one
        # #DIM REF. Only discard a proven in-range constant, never an expression.
        indexed = (static_try and i in getattr(call.args, 'indexed', ())
                   and shape == (1, False) and type(decl) is Private
                   and len(actual.indices) == 1 and type(actual.indices[0]) is int
                   and 0 <= actual.indices[0] < decl.size)
        if (shape not in BORROW_SHAPES or not indexed and
                (i not in bare or actual.indices != (0,) * ref.rank)):
            raise Invalid('ref-argument')
        if (decl is None and LOCAL_BORROWS.get(actual.bank) == shape
                and (not isinstance(call, Method) or actual.bank == 'LOCAL')):
            fixed[i] = (BorrowedTextVector if ref.text else BorrowedIntVector)(actual.bank)
            continue
        if (decl is None and isinstance(call, Method) and shape == (1, False)
                and _integer_vector_actual(owner, actual, symbols) == actual.bank):
            fixed[i] = BorrowedIntVector(actual.bank)
            continue
        if isinstance(decl, PrivateRef):
            if (decl.rank, decl.text) != (ref.rank, ref.text):
                raise Invalid('ref-argument')
        elif (type(decl) is not (PrivateMatrix if ref.rank == 2 else PrivateText if ref.text else Private)
              or getattr(decl, 'const', False)):
            raise Invalid('ref-argument')
        fixed[i] = (BorrowedTextVector if ref.text else BorrowedIntVector)(decl.name)
    if sum(isinstance(value, (BorrowedIntVector, BorrowedTextVector)) for value in fixed.values()) != len(refs):
        raise Invalid('ref-argument')
    return fixed


def _variable_rows(kind, form, actuals):
    if kind not in ROUTED_CALLS:
        return False
    holes = [v for v in form.fragments if not isinstance(v, str)]
    return bool(actuals or len(holes) > 1 or (len(holes) == 1 and type(holes[0]) is Slot
                and holes[0].bank in COMMAND_SELECTORS and holes[0].indices == (0,)))


def _try_steps(actuals, params, *, borrow=False):
    steps = []
    for i in range(max(len(actuals), len(params))):
        src = ('str' if is_text(actuals[i]) else 'int') if i < len(actuals) else None
        dst = ('str' if is_text(params[i].dest) else 'int') if i < len(params) else None
        action = TRY_STEPS[src, 'text-ref' if borrow else dst]
        if action is None:
            return None
        steps.append(action)
    return tuple(steps)


def bind(files: dict[str, tuple[Unit, ...]], *, package: PackageNames | None = None,
         writer_symbols: Symbols | None = None,
         sources: dict[str, bytes | None] | None = None,
         method_groups: dict[str, tuple[tuple[str, int], ...]] | None = None,
         engine_order: tuple[str, ...] = ()) -> dict[str, tuple[Unit, ...]]:
    """Link afresh, never cache a resolution. Propagate failures through calls, including cycles."""
    domains = method_domains(files, sources, package) if sources and package else {}
    names = defaultdict(list)
    callers = defaultdict(list)
    linked = {path: list(group) for path, group in files.items()}
    pending = deque()

    def fail(loc, issue):
        path, slot = loc
        old = linked[path][slot]
        if issue.state > old.state or issue.code == 'ambiguous':
            linked[path][slot] = replace(old, ops=(), issues=old.issues + (issue,))
            pending.append(loc)

    role_procedures = set()
    ref_targets = set()
    for path, group in files.items():
        for slot, unit in enumerate(group):
            if unit.name:
                names[unit.name].append((path, slot))
            if not unit.method and len(unit.params) == 1 and unit.params[0].dest.bank in ROLE_PARAMETERS:
                if not package or package.opaque or package.labels[unit.name] != 1:
                    fail((path, slot), Issue('dispatch', unit.header))
                role_procedures.add((path, slot))
            if (any(p.default is None and p.dest.bank not in ('TARGET', 'PLAYER') for p in unit.params)
                    or any(isinstance(d, PrivateRef) for d in unit.private)):
                ref_targets.add((path, slot))
            if unit.issues:
                pending.append((path, slot))
    engine_rank = {path: index for index, path in enumerate(engine_order)}
    ordered_winners = {}
    ordered_labels = set()
    event_groups = set()
    if engine_order and (set(engine_rank) != set(files) or len(engine_rank) != len(engine_order)):
        raise ValueError('invalid engine order')
    if engine_rank and package and not package.opaque:
        for key, locations in names.items():
            if len(locations) < 2 or any(p not in engine_rank for p, _ in locations):
                continue
            units = [files[p][i] for p, i in locations]
            text_group = (key in package.strings and key not in package.integer
                          and all(u.method and u.returns == 'str' and u.source_name == units[0].source_name
                                  and all(p.default is not None for p in u.params) for u in units))
            if (len(locations) != package.labels[key] or key in package.integer or key in package.strings and not text_group
                    or any(bool(unit.method) != text_group or not unit.source_name or unit.source_name.casefold() != key
                           or unit.source_name.upper() != key.upper() for unit in units)):
                continue
            ordered = sorted(locations, key=lambda loc: (
                engine_rank[loc[0]], files[loc[0]][loc[1]].header.line, loc[1]))
            if key in EVENTS:
                event_groups.add(key)
                ordered_labels.add(key)
            else:
                ordered_winners[key] = ordered[0]
                ordered_labels.add(key)
    # Both roles share the same vector. Include literal reads in the leaf
    # even if it follows its caller in the manifest. Ambiguity and missing
    # edges are still rejected by ordinary linking below.
    # Recount the two borrows against the same package declarations as lower().
    ordered_refs = {(p, i): {d.name: d for d in files[p][i].private if isinstance(d, PrivateRef)}
                    for p, i in ref_targets if engine_order and files[p][i].returns != 'str' and not files[p][i].issues}
    writers = {(p, i): _writer_extent(u.ops, u.params, symbols=writer_symbols) for p, i in ref_targets
               if not engine_order and not (u := files[p][i]).method and not u.issues}
    mixed = [files[p][i] for p, i in ref_targets if files[p][i].returns == 'int' and not files[p][i].issues]
    extents = {u.name: 1 + max(_ref_indices(u.ops), default=0) for u in mixed}
    for unit in mixed:
        if len(unit.params) == 2:
            for call in calls(unit.ops):
                extents[unit.name] = max(extents[unit.name], extents.get(call.name, 0))
    # Keep every occurrence in files, but resolve references through one
    # representative only after checking the entire possible declaration set.
    # Propagate failures both ways, including failures discovered through cycles.
    equivalent = set()
    equivalent_methods = set()
    placeholders = set()
    repeated_procedures = {}
    if package and not package.opaque:
        for key, locations in names.items():
            if len(locations) < 2 or len(locations) != package.labels[key]:
                continue
            # Preserve every spelling before any representative replaces the group.
            # Never infer procedure status from absence in the admitted method set.
            if key not in package.integer and key not in package.strings:
                peers = [files[p][j] for p, j in locations]
                if all(not u.method and not u.issues and u.ops and u.source_name.casefold() == key for u in peers):
                    repeated_procedures[key] = tuple(dict.fromkeys(u.source_name for u in peers))
            if key in ordered_labels or key in event_groups:
                continue
            primary, *others = locations
            if len(locations) == 2 and primary[0] == others[0][0]:
                path = primary[0]
                pair = files[path]
                for empty, actual in (locations, locations[::-1]):
                    unit = pair[empty[1]]
                    if placeholder_pair(unit, pair[actual[1]]):
                        linked[path][empty[1]] = replace(unit, ops=(Op('placeholder', None, unit.ops[0].at),))
                        callers[actual].append((empty, unit.header))
                        placeholders.add(empty)
                        equivalent.add(key)
                        names[key] = [actual]
                        break
                if key in equivalent:
                    continue
            first = files[primary[0]][primary[1]]
            if method_groups and method_groups.get(key) == tuple(locations):
                equivalent_methods.add(key)
            if key in equivalent_methods or all(same_body(first, files[p][j]) for p, j in others):
                equivalent.add(key)
                for p, j in others:
                    callers[primary].append(((p, j), files[p][j].header))
                    callers[p, j].append((primary, first.header))
                names[key] = [primary]
    # Rebuilt on every bind, including a cache hit for the caller. Include
    # declarations lower() could not materialize, never just successful units.
    index_names = sorted((k.upper(), k) for k in names.keys() | package.labels.keys()) if package else []
    templates = {}
    compound_index = None
    compound_templates = {}
    try_templates = {}
    exact_templates = {}
    procedure_guards = {}
    ref_guards = []
    ref_hazards = ref_targets.copy()

    def resolved_location(name: str):
        if name in ordered_winners:
            return ordered_winners[name]
        locations = names.get(name, ())
        return locations[0] if len(locations) == 1 else None

    callback_sites = {}

    def callback_domain(owner, cell, prefix=''):
        # Authorised names must have a real literal call site. Unknown argument
        # flows, external entries and reassignments cannot supply that evidence.
        if (owner.name in SYSTEM or owner.name in EVENTS or SYSTEM_NUMBER.fullmatch(owner.name)
                or package.labels[owner.name] != 1 or owner.method):
            return ()
        index = next((i for i, p in enumerate(owner.params) if p.dest == cell and is_text(p.dest)), None)
        if index is None:
            return ()
        # The parameter is used only as the name. Its cell must never be
        # reassigned, passed on (possibly by REF), or targeted by a vector op.
        def mentions(value):
            if isinstance(value, tuple):
                return any(map(mentions, value))
            if is_dataclass(value):
                return any(mentions(getattr(value, f.name)) for f in fields(value))
            return value == cell.bank

        for item in owner.ops:
            value = item.value
            if item.kind == 'call-form-args':
                parts = value.form.fragments
                # A companion infix dispatch may read the very same ARGS:0.
                # Neither form may leak the parameter through its actuals.
                if (not prefix and parts == (cell,) or prefix and len(parts) in (2, 3)
                        and parts[:2] == (prefix, cell)):
                    value = value.args
            if mentions(value):
                return ()
        result = set()
        for units in files.values():
            for unit in units:
                for item in unit.ops or unit.prefix_calls:
                    call = item.value
                    if type(call) is Call and call.name == owner.name:
                        if unit.issues:
                            # Lexical evidence only; never grant execution to this caller.
                            try:
                                call.values_for(owner.params)
                            except Invalid:
                                return ()
                        if (item.kind != 'call' or index >= len(call.args) or type(call.args[index]) is not Literal
                                or not NAME.fullmatch(call.args[index].text)):
                            return ()
                        result.add((prefix + call.args[index].text).casefold())
        return tuple(sorted(result))

    def live_required(owner, op, parts, args):
        if owner.method or owner.name in EVENTS or not parts:
            return False
        cell = parts[-1]
        if not isinstance(cell, Slot) or cell.indices != (0,):
            return False
        decls = {d.name: d for d in owner.private}
        def local(slot, cls):
            d = decls.get(slot.bank)
            return type(d) is cls and not d.const and d.size == 1

        if len(parts) == 1 and len(args) == 1 and type(args[0]) is SharedTextSlot:
            if (not local(cell, PrivateText) or not any(p.dest == cell for p in owner.params)
                    or owner.name in SYSTEM or SYSTEM_NUMBER.fullmatch(owner.name)):
                return False
            item = args[0]
            if len(item.indices) != 1:
                return False
            axis, = item.indices
            if (type(decls.get(item.bank)) is not PrivateText or item.bank == cell.bank
                    or type(axis) is not Index or type(axis.value) is not Slot
                    or axis.value.indices != (0,) or not local(axis.value, Private)):
                return False
            shape = ('parameter-text', ('indexed-text',))
        elif len(parts) == 2 and isinstance(parts[0], str) and type(cell) is Slot and not is_text(cell):
            if not args and local(cell, Private) and any(p.dest == cell for p in owner.params):
                shape = ('parameter-int', ())
            elif len(args) == 1 and isinstance(args, BareActuals) and args.bare == {0}:
                shared = writer_symbols.shared.get(cell.bank) if writer_symbols else None
                if (not shared or shared.name != cell.bank or shared.kind != 'int' or shared.chara
                        or shared.size != 1 or shared.second is not None or shared.const_values is not None
                        or type(decls.get(args[0].bank)) is not PrivateText):
                    return False
                shape = ('shared-int', ('private-text',))
            else:
                return False
        else:
            return False
        return LIVE_REQUIRED.get(shape) == op.kind

    def link_form(loc, op, op_index):
        nonlocal compound_index
        # Dynamic dispatch is outside the proof for a live borrowed vector.
        ref_hazards.add(loc)
        if not package or package.opaque:
            fail(loc, Issue('dynamic-coverage', op.at))
            return
        method = isinstance(op.value, FormMethod)
        has_args = isinstance(op.value, (FormMethod, FormCall))
        form = op.value.form if has_args else op.value
        if method:
            form = _method_domain(files[loc[0]][loc[1]], form)
        compound = op.kind in ('call-form', 'call-compound-args', 'try-catch-jump-form', 'try-catch-jump-form-args')
        required = op.kind in ('call-form', 'call-form-args', 'call-compound-args')
        actuals = op.value.args if has_args else ()
        live = engine_order and required and live_required(files[loc[0]][loc[1]], op, form.fragments, actuals)
        suffix = (engine_order and op.kind == 'call-form-args' and len(form.fragments) == 2
                  and form.fragments[1] == Slot('ARGS', (0,)))
        callback = suffix or engine_order and op.kind == 'call-form-args' and len(form.fragments) == 1
        if callback:
            if (op.value.args != tuple(Slot(bank, (0,)) for bank in SUFFIX_ACTUALS) if suffix else
                    len(op.value.args) not in CALLBACK_ARITIES or not all(map(is_text, op.value.args))):
                fail(loc, Issue('argument-type', op.at))
                return
            candidates = callback_domain(files[loc[0]][loc[1]], form.fragments[-1],
                                         form.fragments[0] if suffix else '')
            if live and (not candidates or any(not package.labels.get(k) for k in candidates)):
                # No complete literal domain: resolve the parameter in the sorted
                # package dictionary. Distinguish this from an unlinked site (None).
                rewrites[op_index] = op._replace(routes=())
                return
            if not candidates:
                fail(loc, Issue('dynamic-coverage', op.at))
                return
        elif compound or engine_order and op.kind == 'call-form-args' and len(form.fragments) == 3:
            # Procedure names use the host's folded lookup, not the ordinal
            # method namespace. Never substitute a folded name into the IR.
            if compound_index is None:
                compound_index = sorted((_fold(k), k) for _, k in index_names)
            folded = Format(tuple(_fold(v) if isinstance(v, str) else v for v in form.fragments))
            template = _template(folded, exact=True)
            if template not in compound_templates:
                # Only stable text and integer slots are admitted here, so the
                # complete name envelope depends on the template, not slot values.
                compound_templates[template] = tuple(k for k in _candidates(template, compound_index)
                                                     if may_name(folded, _fold(k)))
            candidates = compound_templates[template]
            if len({_fold(name) for name in candidates}) != len(candidates):
                fail(loc, Issue('dynamic-coverage', op.at))
                return
        elif (op.kind in ('try-form', 'try-form-args', 'try-catch-form', 'try-catch-form-args')
              and sum(not isinstance(p, str) for p in form.fragments) > 2):
            if compound_index is None:
                compound_index = sorted((_fold(k), k) for _, k in index_names)
            template = tuple(map(_fold, _template(form, exact=True)))
            if template not in try_templates:
                try_templates[template] = _try_envelope(template, compound_index)
            candidates = try_templates[template]
            # Small envelopes can additionally use this site's integer values.
            # Text expressions (including conditional arms) remain unconstrained;
            # never match an ordinal literal against a folded procedure name.
            if (len(template) <= 32 and len(candidates) <= 256
                    and any(t == '#' and not isinstance(p, Slot) for t, p in zip(template, form.fragments))):
                text = Slot('ARGS', (0,))
                site = Format(tuple(p if t == '#' else text if t == '*' else t
                                    for t, p in zip(template, form.fragments)))
                candidates = tuple(k for k in candidates if may_name(site, _fold(k))) or candidates
            if len({_fold(name) for name in candidates}) != len(candidates):
                fail(loc, Issue('dynamic-coverage', op.at))
                return
        else:
            template = _template(form)
            if template not in templates:
                templates[template] = tuple(_candidates(template, index_names))
            candidates = templates[template]
        domain = domains.get((files[loc[0]][loc[1]].name, op_index)) if method else None
        if method and domain is None and loc not in ref_targets:
            domain = _branch_method_domain(files[loc[0]][loc[1]], op_index)
        if domain is not None:
            # The proof accounts for the full declaration set, including rejected
            # targets. Check every projected spelling before normal binding below.
            # Never put this call site's result into the shared template cache.
            candidates = tuple(sorted(s.casefold() for s in domain))
            for name in candidates:
                location = resolved_location(name)
                if (location is None or name in event_groups
                        or (package.labels[name] != 1 and name not in equivalent_methods
                            and name not in ordered_winners)):
                    fail(loc, Issue('dynamic-coverage', op.at))
                    return
                path, slot = location
                if files[path][slot].source_name not in domain:
                    fail(loc, Issue('dynamic-coverage', op.at))
                    return
        elif method:
            # PackageMethodName is ordinal. A possible wrong-kind hit is still
            # an error. Cache spellings, never this site's exclusion decision.
            if repeated_procedures:
                if template not in procedure_guards:
                    procedure_guards[template] = tuple(s for k in candidates if k in repeated_procedures
                                                       for s in repeated_procedures[k])
                if any(may_name(form, s) for s in procedure_guards[template]):
                    fail(loc, Issue('dynamic-coverage', op.at))
                    return
            exact = _template(form, exact=True)
            if exact not in exact_templates:
                original = []
                spellings = {}
                for name in candidates:
                    if name in repeated_procedures:
                        continue  # every spelling proved unreachable above
                    location = resolved_location(name)
                    if (location is None or name in event_groups
                            or (package.labels[name] != 1 and name not in equivalent_methods
                                and name not in ordered_winners)):
                        fail(loc, Issue('dynamic-coverage', op.at))
                        return
                    path, slot = location
                    spellings[name] = files[path][slot].source_name
                    original.append((spellings[name], name))
                exact_templates[exact] = tuple((name, spellings[name])
                                               for name in _candidates(exact, sorted(original)))
            # The cached envelope has already passed whole-package uniqueness
            # and ordinal spelling checks. The form's value domain is site-local.
            candidates = tuple(name for name, spelling in exact_templates[exact] if may_name(form, spelling))
        elif not suffix and op.kind == 'call-form-args' and len(form.fragments) == 2:
            # Procedure lookup folds case; only the integer suffix is site-specific.
            # A digit run such as 01 is not evidence that the call can resolve.
            folded = Format((template[0], form.fragments[1]))
            candidates = tuple(name for name in candidates if may_name(folded, name.upper()))
        # Never substitute a near spelling or suppress a required runtime miss.
        if not candidates and (method or required and not live):
            fail(loc, Issue('unresolved-call', op.at))
            return
        # A rejected site has no usable dispatch graph. Publishing a prefix
        # would make reverse reachability depend on the first bad spelling.
        resolved = []
        routed = engine_order and not method and not required
        routes = []
        width = None
        pair = engine_order and op.kind == 'call-compound-args' and len(actuals) == 2
        single_writer = live and not callback and bool(actuals) and any(resolved_location(k) in ordered_refs for k in candidates)
        variable_rows = routed and _variable_rows(op.kind, form, actuals)
        # A closed TRY envelope can mix writers with by-value, drop and miss rows.
        borrow = pair or single_writer or (routed and op.kind in ('try-form-args', 'try-catch-form-args')
                          and any(resolved_location(key) in ordered_refs for key in candidates))
        if borrow and (not isinstance(actuals, BareActuals) or len(actuals) not in (1, 2)):
            fail(loc, Issue('ref-argument', op.at))
            return
        selector = (engine_order and op.kind in ('call-form', 'try-catch-form', 'try-form-args')
                    and len(form.fragments) == 2 and isinstance(form.fragments[0], str)
                    and form.fragments[1] == Slot('SELECTCOM', (0,)))
        for name in candidates:
            location = resolved_location(name)
            if (location is None or name in event_groups
                    or (package.labels[name] != 1 and name not in equivalent
                        and name not in equivalent_methods and name not in ordered_winners)):
                fail(loc, Issue('dynamic-coverage', op.at))
                return
            dest, i = location
            target = files[dest][i]
            numeric = SYSTEM_NUMBER.fullmatch(name) is not None
            # CallFunction rejects a method at dispatch before argument conversion.
            # Keep the registered method and live lookup, without a procedure body edge.
            if engine_order and not required and not method and target.method and name not in EVENTS:
                continue
            com_numeric = bool(engine_order and re.fullmatch(r'(?:com|com_able)[0-9]+', name))
            if callback and (numeric or name in SYSTEM):
                fail(loc, Issue('dispatch', op.at, via=location))
                return
            # SELECTCOM is live after the guard. The host must still run
            # ConvertArg for a missing PLAYER, not synthesize PLAYER=0.
            if (selector and location in role_procedures and target.params[0].dest.bank == 'PLAYER'
                    and not target.issues and not numeric and name not in SYSTEM):
                if routed:
                    if op.kind == 'try-form-args':
                        if len(actuals) != 1 or is_text(actuals[0]):
                            fail(loc, Issue('dispatch', op.at, via=location))
                            return
                        routes.append((name, ('pass',)))
                    else:
                        routes.append((name, ('omitted',)))
                resolved.append(location)
                continue
            if pair or single_writer or borrow and location in ordered_refs:
                try:
                    if (target.method or location not in ordered_refs or len(target.params) != len(actuals)
                            or len(ordered_refs[location]) != len(actuals) or name in SYSTEM or numeric or name in EVENTS):
                        raise Invalid('ref-argument')
                    fixed = _procedure_borrows(files[loc[0]][loc[1]], target, Call(name, actuals), ordered_refs[location])
                    if not all(type(fixed[i]) is BorrowedTextVector for i in range(len(actuals))):
                        raise Invalid('ref-argument')
                except Invalid as exc:
                    fail(loc, Issue(str(exc), op.at, via=location))
                    return
                routes.append((name, () if required else _try_steps(actuals, target.params, borrow=True)))
                resolved.append(location)
                continue
            if (name in EVENTS or bool(target.method) != method or (dest, i) in ref_targets
                    or (dest, i) in role_procedures
                    or ((required or compound) and (name in SYSTEM or (numeric and not com_numeric)))):
                fail(loc, Issue('dispatch', op.at, via=(dest, i)))
                return
            # All accepted parameters are fixed by-value and have defaults.
            # Signature/implementation failures travel through the same queue
            # as ordinary calls. Do not turn a blocked match into a TRY miss.
            if routed and not target.issues:
                params = target.params
                steps = _try_steps(actuals, params)
                if steps is None:
                    routes.append((name, None))
                    continue
                if ((not variable_rows and width is not None and width != len(params))
                        or (compound and len(params) > 1)
                        or any(type(p.default) not in (int, Literal) for p in params[len(actuals):])):
                    fail(loc, Issue('arity', op.at, via=location))
                    return
                width = len(params)
                routes.append((name, steps))
            elif not target.issues:
                try:
                    Call(name, actuals).values_for(target.params)
                except Invalid as exc:
                    fail(loc, Issue(str(exc), op.at, via=(dest, i)))
                    return
            resolved.append((dest, i))
        if selector and required and not any(loc not in role_procedures for loc in resolved):
            fail(loc, Issue('dispatch', op.at))
            return
        if routed and len(form.fragments) == 1 and isinstance(form.fragments[0], str) and candidates:
            path, slot = resolved_location(candidates[0])
            form = Format((files[path][slot].source_name,))
            op = op._replace(value=FormCall(form, actuals) if has_args else form)
        if callback:
            callback_sites[loc] = op.at
            rewrites[op_index] = op._replace(routes=tuple((name, ()) for name in candidates))
        elif borrow:
            if not pair and all(steps == ('borrow',) * len(actuals) for _, steps in routes):
                routes = [(name, ()) for name, _ in routes]  # uniform writers: original targets protocol
            value = FormCall(form, tuple(BorrowedTextVector(a.bank) for a in actuals))
            rewrites[op_index] = op._replace(value=value, routes=tuple(routes))
        elif routed:
            # Keep the closed, site-specific envelope. Packing only relocates its winners.
            if isinstance(actuals, BareActuals):
                op = op._replace(value=FormCall(form, tuple(actuals)))
            rewrites[op_index] = op._replace(routes=tuple(routes))
        for target_loc in resolved:
            callers[target_loc].append((loc, op.at))

    def equivalent_direct_targets(name: str):
        # Only ordinary direct CALL may fold duplicate roots; every candidate
        # must be one by-value procedure with the same spelling, signature and body.
        if not package or package.opaque:
            return None
        locations = names.get(name, ())
        if (len(locations) < 2 or name in EVENTS or name in SYSTEM or SYSTEM_NUMBER.fullmatch(name)
                or name in ordered_winners or name in event_groups):
            return None
        first = files[locations[0][0]][locations[0][1]]
        if first.method or first.issues:
            return None
        for dest, index in locations:
            unit = files[dest][index]
            if ((dest, index) in ref_targets or (dest, index) in role_procedures
                    or unit.method or unit.issues or not same_body(first, unit)):
                return None
        return locations[0]

    def legacy_draft_try(op, call, target_loc, target):
        if package is None or package.opaque or writer_symbols is None or sources is None:
            return False
        if not writer_symbols.native or not writer_symbols.headers_known or writer_symbols.macro_names is None:
            return False
        if op.kind not in ('trycall', 'try-original-name'):
            return False
        if type(op.value) is not Call or call is not op.value or not op.exact_target:
            return False
        if not (op.exact_target.isascii() and target.source_name.isascii()
                and op.exact_target != target.source_name
                and op.exact_target.lower() == target.source_name.lower()):
            return False
        if call.name != target.source_name.casefold() or type(call.args) is not tuple or call.args:
            return False
        if any(raw is None for raw in sources.values()) or any(path not in sources for path in files):
            return False
        if target.method or target.returns is not None or target.issues or target.params:
            return False
        name = call.name
        if package.labels[name] != 1 or len(names.get(name, ())) != 1:
            return False
        if name in SYSTEM or SYSTEM_NUMBER.fullmatch(name) or name in EVENTS:
            return False
        if target_loc in role_procedures or target_loc in ref_targets or target_loc in placeholders:
            return False
        return name not in repeated_procedures and name not in equivalent_methods

    for path, group in files.items():
        for slot, unit in enumerate(group):
            loc = (path, slot)
            if ((unit.name and len(names[unit.name]) > 1
                    and unit.name not in ordered_winners and unit.name not in event_groups
                    and equivalent_direct_targets(unit.name) is None)
                    or unit.method and package and package.labels[unit.name] != 1 and unit.name not in equivalent_methods
                    and unit.name not in ordered_winners):
                fail(loc, Issue('ambiguous', unit.header))
            if unit.ops and unit.ops[0].kind == 'placeholder' and loc not in placeholders:
                fail(loc, Issue('invalid-placeholder', unit.header))
            tails = {}
            rewrites = {}
            for op_index, op in enumerate(unit.ops):
                if op.kind == 'begin':
                    # A package dependency, NOT a CALL. The host schedules it
                    # only when Return reaches the system dispatcher.
                    if op.value in ORDERED_SCENES:
                        required_entries, optional_entries, events = ORDERED_SCENES[op.value]
                        if not engine_order or package and package.opaque:
                            fail(loc, Issue('begin-entry', op.at))
                            continue
                        # The dispatcher chooses the command at runtime. Never turn
                        # absent COM_ABLE callbacks into a call or a synthetic label.
                        numbered_entries = tuple(upper for upper, k in index_names if k.startswith('com')
                                                 and SYSTEM_NUMBER.fullmatch(k)) if op.value == 'TRAIN' else ()
                        for entry in required_entries + optional_entries + events + numbered_entries:
                            key = entry.casefold()
                            matches = names.get(key, ())
                            if (package and package.labels[key] != len(matches)
                                    or not matches and entry in required_entries):
                                fail(loc, Issue('begin-entry', op.at))
                                continue
                            if key in ordered_winners:
                                matches = (ordered_winners[key],)
                            if len(matches) > 1 and key not in event_groups:
                                fail(loc, Issue('begin-entry', op.at))
                                continue
                            for dest, index in matches:
                                target = files[dest][index]
                                if (target.method or target.params or target.source_name.upper() != entry
                                        or (dest, index) in placeholders or (dest, index) in ref_targets):
                                    fail(loc, Issue('begin-entry', op.at, via=(dest, index)))
                                else:
                                    callers[dest, index].append((loc, op.at))
                        continue
                    if op.value == 'ABLUP':
                        entries = (('SHOW_JUEL', 'SHOW_ABLUP_SELECT', 'USERABLUP')
                                   + tuple(f'ABLUP{i}' for i in range(100)))
                        for entry in entries:
                            matches = names.get(entry.casefold(), ())
                            if package and (package.opaque or package.labels[entry.casefold()] != len(matches)):
                                fail(loc, Issue('begin-entry', op.at))
                                continue
                            if not matches:
                                if entry in ('SHOW_JUEL', 'SHOW_ABLUP_SELECT', 'USERABLUP'):
                                    fail(loc, Issue('begin-entry', op.at))
                                continue
                            if entry.casefold() in ordered_winners:
                                matches = [ordered_winners[entry.casefold()]]
                            if len(matches) != 1:
                                fail(loc, Issue('begin-entry', op.at))
                                continue
                            dest, index = matches[0]
                            target = files[dest][index]
                            if (target.method or target.params or target.source_name != entry
                                    or (dest, index) in placeholders):
                                fail(loc, Issue('begin-entry', op.at, via=(dest, index)))
                            else:
                                callers[dest, index].append((loc, op.at))
                        continue
                    entry = BEGIN_ENTRIES[op.value]
                    matches = names.get(entry.casefold(), ())
                    if entry.casefold() in ordered_winners:
                        matches = [ordered_winners[entry.casefold()]]
                    if not matches or len(matches) != 1 and entry.casefold() not in event_groups:
                        fail(loc, Issue('begin-entry', op.at))
                    for dest, index in matches:
                        target = files[dest][index]
                        if target.method or target.params or (target.source_name != entry and not engine_order):
                            fail(loc, Issue('begin-entry', op.at, via=(dest, index)))
                        else:
                            callers[dest, index].append((loc, op.at))
                    continue
                if op.kind in ('try-form', 'try-catch-form', 'try-form-args', 'try-catch-form-args',
                               'call-form', 'try-catch-jump-form', 'call-form-args', 'call-form-method',
                               'call-compound-args', 'try-catch-jump-form-args'):
                    link_form(loc, op, op_index)
                # A character update binds its cell before its RHS. Visit each
                # operand once, including methods nested in destination indices.
                operands = (op.value.dest, op.value.value) if op.kind == 'character-update' else op.value
                for call in calls(operands):
                    targets = names.get(call.name, [])
                    if call.name in ordered_winners and len(targets) > 1:
                        targets = [ordered_winners[call.name]]
                    folded = (equivalent_direct_targets(call.name)
                              if len(targets) != 1 and op.kind == 'call' and call is op.value
                              and type(call) is Call and op.exact_target is None else None)
                    if (engine_order and not targets and package and not package.opaque
                            and not package.labels.get(call.name) and call is op.value and type(call) is Call
                            and not any(a is None for a in call.args)
                            and (op.kind in ('trycall', 'tryjump') or
                                 op.kind == 'call' and not call.args and call.name not in SYSTEM
                                 and not SYSTEM_NUMBER.fullmatch(call.name))):
                        # A closed package proves absence. Keep the instruction, spelling
                        # and all unevaluated terms, including nested method dependencies.
                        continue
                    if len(targets) != 1 and folded is None:
                        fail(loc, Issue('unresolved-call', op.at))
                    else:
                        if folded is not None:
                            targets = (folded,)
                        dest, index = targets[0]
                        target = files[dest][index]
                        mismatch = (call is op.value and bool(op.exact_target)
                                    and op.exact_target != target.source_name)
                        static_try = call is op.value and type(call) is Call and op.kind in (
                            'trycall', 'tryjump', 'try-original-name')
                        if engine_order and static_try:
                            if (not package or package.opaque or call.name != target.source_name.casefold()
                                    or (op.exact_target and op.exact_target.casefold() != call.name)):
                                fail(loc, Issue('target-spelling', op.at, via=(dest, index)))
                            else:
                                kind = 'tryjump' if op.kind == 'tryjump' else 'trycall'
                                rewrites[op_index] = op._replace(kind=kind, exact_target=target.source_name)
                        elif mismatch and legacy_draft_try(op, call, (dest, index), target):
                            rewrites[op_index] = op._replace(kind='try-original-name')
                        elif mismatch or (op.kind == 'try-original-name' and call is op.value):
                            fail(loc, Issue('target-spelling', op.at, via=(dest, index)))
                        if ((dest, index) in role_procedures and
                              (op.kind != 'call' or call is not op.value or op.exact_target is not None)):
                            fail(loc, Issue('dispatch', op.at, via=(dest, index)))
                        elif (call.name in EVENTS or isinstance(call, Method) != bool(target.method)
                              or isinstance(call, TextMethod) != (target.returns == 'str')):
                            fail(loc, Issue('dispatch', op.at))
                        elif (op.kind == 'method-display' and (not engine_order or not package or package.opaque
                              or package.labels[call.name] != 1 or call is not op.value or type(call) is not TextMethod
                              or (dest, index) in ref_targets or len(target.params) != 1
                              or is_text(target.params[0].dest))):
                            fail(loc, Issue('format-method', op.at, via=(dest, index)))
                        elif (op.kind == 'indexed-store' and (not package or package.opaque
                              or package.labels[call.name] != 1 or (dest, index) in ref_targets
                              or len(target.params) != 2 or is_text(target.params[0].dest)
                              or not is_text(target.params[1].dest))):
                            fail(loc, Issue('index-method', op.at, via=(dest, index)))
                        elif (not target.issues and isinstance(call.args, FormArgs)
                              and (not engine_order or len(target.params) == 2
                                   and all(not is_text(p.dest) for p in target.params))
                              and (not package or package.opaque or package.labels[call.name] != 1
                                   or not engine_order and len(call.args) != len(target.params)
                                   or engine_order and not all(a is None or stable_index(a) for a in call.args)
                                   or not _format_method(target, files, names, package, ordered=bool(engine_order)))):
                            fail(loc, Issue('format-method', op.at, via=(dest, index)))
                        elif (op.kind == 'character-update' and op.value.dest.bank == 'ITEM'
                              and op.value.operator == '+=' and target.params):
                            # The single-use selector must not acquire arguments during linking.
                            fail(loc, Issue('arity', op.at, via=(dest, index)))
                        elif (op.kind == 'character-update' and op.value.operator == '|='
                              and op.value.dest.bank != 'STAIN' and (dest, index) in ref_targets):
                            fail(loc, Issue('ref-argument', op.at, via=(dest, index)))
                        elif (dest, index) in ordered_refs:
                            try:
                                try_writer = static_try and op.kind != 'tryjump' and not target.method
                                if (not package or package.opaque
                                        or not target.method and (call is not op.value or unit.method
                                            or not try_writer and (op.kind != 'call' or op.exact_target is not None))
                                        or target.method and (package.labels.get(call.name) != 1 or type(call) is not Method)):
                                    raise Invalid('ref-argument')
                                refs = ordered_refs[dest, index]
                                fixed = _procedure_borrows(unit, target, call, refs, writer_symbols, static_try=try_writer)
                                defaults = tuple(Expr('-', (-v,)) if type(v) is int and v < 0 else v
                                                 for p in target.params[len(call.args):] for v in (p.default,)) if target.method else ()
                                tails[id(call)] = set(), defaults, fixed
                            except Invalid as exc:
                                fail(loc, Issue(str(exc), op.at, via=(dest, index)))
                        elif not target.issues and _integer_vector_method(target):
                            try:
                                if (loc in ref_targets or not package or package.opaque
                                        or any(isinstance(d, PrivateRef) for d in unit.private)
                                        or package.labels.get(call.name) != 1
                                        or len(names.get(call.name, ())) != 1
                                        or op.exact_target is not None or type(call) is not Method
                                        or type(call.args) is not BareFirst or len(call.args) != 2
                                        or call.args[1] is None or is_text(call.args[1]) or any(calls(call.args[1]))):
                                    raise Invalid('ref-argument')
                                bank = _integer_vector_actual(unit, call.args[0], writer_symbols)
                                if bank is None:
                                    raise Invalid('ref-argument')
                                Call(call.name, (call.args[0], call.args[1])).values_for(target.params)
                            except (Invalid, Unsupported):
                                fail(loc, Issue('ref-argument', op.at, via=(dest, index)))
                            else:
                                tails[id(call)] = set(), (), {0: BorrowedIntVector(bank)}
                        elif (dest, index) in writers:
                            # Only the owner can lend its static vector, never a cell or a forwarded REF.
                            sizes = writers[dest, index]
                            text = type(target.params[0].dest) is SharedTextSlot
                            borrow = BorrowedTextVector if text else BorrowedIntVector
                            evidence = BareTextPair if len(sizes) == 2 else BareFirst
                            if (not package or package.opaque or package.labels[call.name] != 1 or not sizes
                                    or loc in ref_targets or op.kind != 'call' or op.exact_target is not None
                                    or call is not op.value or type(call) is not Call or type(call.args) is not evidence
                                    or len(call.args) != len(target.params)
                                    or any(type(a) is not int for a in call.args[len(sizes):])
                                    or any(type(a) is not (SharedTextSlot if text else Slot) or a.indices != (0,)
                                           or not any(type(d) is (PrivateText if text else Private)
                                                      and d.name == a.bank and not d.const and not d.dynamic
                                                      and d.size >= size for d in unit.private)
                                           for a, size in zip(call.args, sizes))):
                                fail(loc, Issue('ref-argument', op.at, via=(dest, index)))
                            else:
                                # Keep both positions even when they borrow the same backing array.
                                tails[id(call)] = set(), (), {j: borrow(call.args[j].bank) for j in range(len(sizes))}
                        elif not target.issues and (dest, index) in ref_targets and target.returns == 'str':
                            # Never default, convert or copy a reference. Keep the normal
                            # caller edge below so a later callee failure still propagates.
                            if (not package or package.opaque or package.labels[call.name] != 1
                                    or op.kind != 'call-method' or call is not op.value
                                    or type(call) is not TextMethod or not _ref_arguments(unit, target, call)):
                                fail(loc, Issue('ref-argument', op.at, via=(dest, index)))
                        elif (not target.issues and (dest, index) in ref_targets
                              and target.returns == 'int' and target.method and not target.local_size
                              and not target.locals_size and _ref_leaf_body(target.ops, target.params, target.private)):
                            # A direct top-level RETURN may lend one complete,
                            # writable static private integer vector to a leaf.
                            raw = call.args if type(call) is Method else ()
                            arg = raw[0] if type(raw) is BareFirst and len(raw) == 1 else None
                            owner = next((d for d in unit.private
                                          if type(d) is Private and type(arg) is Slot
                                          and d.name == arg.bank), None)
                            if (loc in ref_targets or not package or package.opaque
                                    or package.labels.get(call.name) != 1
                                    or len(names.get(call.name, ())) != 1
                                    or op.kind not in ('return', 'return-method')
                                    or op.value is not call or type(call) is not Method
                                    or op.exact_target is not None
                                    or type(raw) is not BareFirst or len(raw) != 1
                                    or type(arg) is not Slot or is_text(arg)
                                    or arg.indices != (0,)
                                    or owner is None or owner.size < 1 or owner.const
                                    or owner.dynamic):
                                fail(loc, Issue('ref-argument', op.at, via=(dest, index)))
                            else:
                                tails[id(call)] = set(), (), {0: BorrowedIntVector(arg.bank)}
                        elif not target.issues:
                            try:
                                if (loc in ref_targets and loc not in ordered_refs) or (dest, index) in ref_targets:
                                    if not package or package.opaque or package.labels[call.name] != 1:
                                        raise Invalid('ref-argument')
                                    if (dest, index) not in ref_targets:
                                        if loc in writers:
                                            if (not writers[loc] or _writer_predicate(op, unit.params) is not call
                                                    or target.returns != 'int' or len(target.params) != 2
                                                    or type(target.params[0].default) is not int
                                                    or type(target.params[1].default) is not Literal
                                                    or is_text(target.params[0].dest) or not is_text(target.params[1].dest)
                                                    or not _closed_method_graph(target, files, names, package)):
                                                raise Invalid('ref-argument')
                                        elif (unit.returns != 'int' or _ref_guard(op, unit.params) is not call
                                                or target.returns != 'int' or len(target.params) != 1
                                                or type(target.params[0].default) is not int
                                                or is_text(target.params[0].dest)):
                                            raise Invalid('ref-argument')
                                        ref_guards.append((loc, op.at, (dest, index)))
                                    elif not _integer_ref_edge(unit, target, op, call, extents):
                                        raise Invalid('ref-argument')
                                method = isinstance(call, Method)
                                if method and package is None and len(call.args) != len(target.params):
                                    raise Invalid('arity')
                                # A unique ordinary CALL may opt into the same explicit conversion
                                # as a method. Never use conversion to select a dispatch target.
                                # Validate a temporary signature, then apply conversions to the
                                # rewritten children (not to stale pre-link operands).
                                args = call.args
                                # Legacy CASE drafts may only spell out existing defaults.
                                # Ordered calls use the full package signature below.
                                if (not engine_order and op.kind == 'case' and args and method
                                        and any(item is call for item in op.value)):
                                    expected = tuple(Expr('-', (-p.default,)) if isinstance(p.default, int)
                                                     and p.default < 0 else p.default for p in target.params)
                                    if args != expected:
                                        raise Invalid('case-defaults')
                                holes = {}
                                if any(a is None for a in args):
                                    if not package or package.opaque or len(args) > len(target.params):
                                        raise Invalid('arity')
                                    for i, arg in enumerate(args):
                                        if arg is None:
                                            v = target.params[i].default
                                            holes[i] = Expr('-', (-v,)) if isinstance(v, int) and v < 0 else v
                                    args = tuple(holes.get(i, arg) for i, arg in enumerate(args))
                                text_positions = set()
                                direct = (op.kind == 'call' and call is op.value and op.exact_target is None
                                          and package and package.labels[call.name] == 1
                                          and call.name not in SYSTEM and not SYSTEM_NUMBER.fullmatch(call.name)
                                          and (dest, index) not in ref_targets and loc not in ref_targets)
                                if (method or direct) and package and 'TOSTR' in package.builtins and not package.opaque:
                                    text_positions = {i for i, (arg, param) in enumerate(zip(args, target.params))
                                                      if is_text(param.dest) and not is_text(arg)}
                                    if text_positions:
                                        args = tuple(Builtin('TOSTR', (arg,)) if i in text_positions else arg
                                                     for i, arg in enumerate(args))
                                values = Call(call.name, args).values_for(target.params)
                                bare = isinstance(call.args, BareFirst)
                                if bare or holes or text_positions or (method and len(values) > len(args)):
                                    defaults = tuple(Expr('-', (-v,)) if isinstance(v, int) and v < 0 else v
                                                     for v in values[len(args):])
                                    # Consume source evidence only after signature validation.
                                    # By-value calls keep their normal cell-zero slot and draft.
                                    fixed = holes
                                    if (method and bare and type(call.args[0]) is SharedTextSlot
                                            and target.params[0].default is None):
                                        fixed = {**holes, 0: BareTextSlot(*call.args[0])}
                                    tails[id(call)] = text_positions, defaults, fixed
                            except Invalid as exc:
                                fail(loc, Issue(str(exc), op.at, via=(dest, index)))
                        callers[targets[0]].append((loc, op.at))
            if (tails or rewrites) and not linked[path][slot].issues:
                ops = tuple(rewrites.get(i, op) for i, op in enumerate(unit.ops))
                if tails:
                    ops = _explicit_methods(ops, tails)
                linked[path][slot] = replace(unit, ops=ops)
    # Every incoming edge must be one of the literal calls checked above.
    # Run this after linking to include forms and jumps that occur later.
    for owner, at in callback_sites.items():
        for (src, idx), span in callers[owner]:
            if not any(op.at == span and op.kind == 'call' and op.value.name == files[owner[0]][owner[1]].name
                       for op in files[src][idx].ops):
                fail(owner, Issue('dynamic-coverage', at))
                break
    if ref_guards:
        # Reverse reachability over the complete graph, including cycles and
        # nested expressions. Reject only the borrowing edge, not unrelated
        # uses of an otherwise valid predicate or dynamic method.
        queue = deque(ref_hazards)
        while queue:
            for caller, _ in callers.get(queue.popleft(), ()):
                if caller not in ref_hazards:
                    ref_hazards.add(caller)
                    queue.append(caller)
        for helper, at, guard in ref_guards:
            if guard in ref_hazards:
                fail(helper, Issue('ref-reentry', at, via=guard))
    while pending:
        path, slot = pending.popleft()
        for caller, at in callers.get((path, slot), ()):
            fail(caller, Issue('callee', at, linked[path][slot].state, (path, slot)))
    return LinkedFiles({path: tuple(group) for path, group in linked.items()},
                       ordered_labels=frozenset(ordered_labels))


def _const_integer(text: str, scope: Symbols) -> int:
    """Reduce only exact scalar CONST reads and checked integer +, -, * trees."""
    text = text.strip(' \t')
    if integer_literal(text):
        return int(text)
    if BINARY_POWER.fullmatch(text):
        return 1 << int(text[2:])
    # Reject live slots, token rewrites, increments, calls and non-decimal literals.
    tokens = TOKEN.findall(text)
    if (not tokens or len(tokens) > 128 or any(
            part not in ('(', ')', '+', '-', '*') and not integer_literal(part)
            and not BINARY_POWER.fullmatch(part) and scope.constant(part) is None for part in tokens)):
        raise Invalid('const-expression')
    if any(BINARY_POWER.fullmatch(part) for part in tokens):
        text = ' '.join(str(1 << int(part[2:])) if BINARY_POWER.fullmatch(part) else part for part in tokens)

    def fold(node):
        if type(node) is int:
            return node
        if type(node) is not Expr or node.op not in ('+', '-', '*'):
            raise Invalid('const-expression')
        left = fold(node.args[0])
        if len(node.args) == 1:
            value = -left if node.op == '-' else left
        else:
            right = fold(node.args[1])
            value = left + right if node.op == '+' else left - right if node.op == '-' else left * right
        # The draft must be representable as a signed decimal (magnitude first).
        if abs(value) >= 2**63:
            raise Invalid('const-range')
        return value

    return fold(expression(text, scope))


def _resolve_const_vectors(symbols: Symbols, *, strict: bool, draft_header: bool = False) -> None:
    if not symbols.const_vectors:
        return
    # HeaderFileLoader defers DIM. No row order selection or vector-to-vector chains.
    scope = Symbols(native=True, constants=symbols.constants)
    for row in symbols.const_vectors:
        try:
            if (not symbols.headers_known or symbols.macro_names is None
                    or row.name.upper() in symbols.macro_names or row.name in symbols.numeric_renames
                    or row.name.casefold() in symbols.methods or row.name in symbols.shared):
                raise Invalid('const-name')
            count = row.values.count(',') + 1
            size = count if row.extent is None else _const_integer(row.extent, scope)
            if not 1 <= size <= 1_000_000 or count != size:
                raise Invalid('const-size')
            values = tuple(_const_integer(item, scope) for item in row.values.split(','))
        except ValueError as error:
            if strict:
                raise ValueError(f'{row.path}:{row.line}: unsupported constant vector') from error
            continue  # Keep its reservation; never create a zero-filled stand-in.
        symbols.shared[row.name] = Shared(row.name, 'int', size, False, row.source, row.line, const_values=values)
    symbols.const_vectors.clear()
    if draft_header:
        # shared_header() emits registration order, with resolved extents printed
        # as literals. Replay the two source-ordered streams only after evaluation:
        # immediate declarations (including now-literal character text) and CONST.
        # Never reorder the original ERH registration or change lookup precedence.
        rows = symbols.shared.values()
        immediate = (d for d in rows if d.const_values is None)
        vectors = (d for d in rows if d.const_values is not None)
        declared = merge(immediate, vectors, key=lambda d: (d.source, d.line))
        symbols.shared = {d.name: d for d in declared}


class Session:
    """One-generation, in-memory cache of source-local lowering only."""

    def __init__(self):
        self._context = None
        self._cache: dict[Source, tuple[Unit, ...]] = {}

    def build(self, root: Path, profile: Profile = Profile(), *, drafts: bool = False,
              native: bool = False, method_source: str | tuple[str, ...] | None = None) -> Build:
        selecting = method_source is not None
        if selecting and profile.adapted and profile.load_order == 'unknown':
            profile = replace(profile, load_order='emuera-enumerated-v1')
        choices = (method_source,) if type(method_source) is str else method_source
        if selecting and (not profile.adapted or drafts or type(choices) is not tuple or not choices
                          or any(type(v) is not str or not v for v in choices)):
            raise ValueError('method source requires native rules and ERB input')
        if profile.variants.startswith('method-source:'):
            raise ValueError('method selection requires an explicit source, not a previous receipt')
        aliases = dict(profile.aliases)
        if (len(aliases) != len(profile.aliases) or len(set(aliases.values())) != len(aliases)
                or any(not k or k != k.strip() or not k.isprintable() or type(v) is not int
                       or not 0 <= v < 10**9 for k, v in profile.aliases)):
            raise ValueError('invalid alias table')
        if not root.is_dir():
            raise ValueError('directory required')
        # Freeze the full list and read each selected file once, before parsing any unit.
        paths = enumerate_inputs(root, drafts or native or selecting)
        if selecting:
            from .variants import method_path_key, select_method_groups
        if native or selecting:
            excluded = '.erb' if drafts else '.story'
            seen = set()
            for path in paths:
                name = path.relative_to(root).as_posix()
                if path.suffix.lower() == excluded:
                    raise ValueError(f'{name}:1: wrong source mode')
                if selecting and path.suffix.lower() == '.erb':
                    path_key = method_path_key(name)
                else:
                    if (not name.isprintable() or '\\' in name or ':' in name
                            or any(part.endswith((' ', '.')) for part in name.split('/'))):
                        raise ValueError(f'{name!r}:1: ambiguous source path')
                    path_key = name.casefold()
                if path_key in seen:
                    raise ValueError('ambiguous source path')
                seen.add(path_key)
        script_paths = {path.relative_to(root).as_posix() for path in paths
                        if path.suffix.lower() in ('.erb', '.story')}
        active_order = profile.load_order != 'unknown'
        ordered_paths = (engine_order(root, script_paths,
                                      sorted_mode=profile.load_order == 'emuera-sorted-v1')
                         if active_order else ())
        snapshot: dict[Source, bytes | None] = {}
        inert: dict[str, str] = {}
        views = None
        skipped = set()
        package = PackageNames() if profile.adapted else None
        symbols = Symbols(native=profile.adapted, system_no_target=profile.system_no_target, compati_rand=profile.compati_rand,
                          methods=tuple(n.casefold() for n in profile.verified_methods),
                          engine_ordered=active_order)
        if package is not None:
            symbols.macro_names = set()
        conflicts = {n.upper() for n in symbols.methods}
        for path in paths:
            name = path.relative_to(root).as_posix()
            try:
                raw = path.read_bytes()
            except OSError:
                if native or selecting:
                    raise ValueError(f'{name}:1: unreadable input') from None
                if name.lower().endswith('.erh'):
                    symbols.macro_names = None
                snapshot[Source(name, None, 'unreadable')] = None
                conflicts.update(BUILTINS)
                if package is not None:
                    package.opaque = True
                continue
            encoding = 'utf-8-sig' if raw.startswith(BOM_UTF8) else 'utf-8'
            src = Source(name, sha256(raw).hexdigest(), encoding)
            snapshot[src] = raw
            # A method selection can remove all active definitions from a file.
            # That is not evidence of an inert original. Certify before masking.
            if profile.adapted and src.kind == 'erb' and (reason := inert_reason(raw)) is not None:
                inert[name] = reason
        if selecting:
            # Selection precedes *all* name discovery. Only the byte view changes;
            # the original manifest, source ordinals and byte offsets never do.
            inputs = {s.path: raw for s, raw in snapshot.items() if s.kind == 'erb' and raw is not None}
            if profile.variants != 'unknown':
                raise ValueError('invalid or conflicting method source')
            view, pairs = select_method_groups(inputs, choices)
            masked = {s.path: s for s in snapshot if s.kind == 'erb' and view.get(s.path) != snapshot[s]}
            if view.keys() != inputs.keys() or masked.keys() != {peer for _, peer in pairs}:
                raise ValueError('unexpected masked method sources')
            receipts = []
            for selected, peer in pairs:
                source, data = masked[peer], view[peer]
                if len(data) != len(snapshot[source]):
                    raise ValueError('method selection changed source offsets')
                snapshot[source] = data
                # Partial masks affect the cache too, but still compile their unique labels.
                if peer not in inert and inert_reason(data) in ('blank', 'comments'):
                    skipped.add(peer)
                receipts.append(InactiveSource(selected, source, sha256(data).digest(), peer in skipped))
            views = tuple(receipts)
            profile = replace(profile, variants=_selection_id(views))
        # Keep the effective script/header view (including rejected units) only
        # until this bind. Header bytes are otherwise released after parsing.
        sources = {s.path: raw for s, raw in snapshot.items() if s.kind != 'csv'} if package else None
        # Validate the entire rename table before any ERB declaration scan,
        # independent of manifest order. Do not read or parse the table twice.
        if package:
            for src, raw in snapshot.items():
                if raw is not None and src.path.upper() == 'CSV/_RENAME.CSV':
                    symbols.table(src.path, raw, strict=native)
                    snapshot[src] = None
        for ordinal, (src, raw) in enumerate(snapshot.items()):
            if raw is None or src.path in inert:
                continue
            if src.kind != 'csv':
                conflicts.update(builtin_conflicts(raw, package, erb=src.kind == 'erb',
                                                   numeric_renames=symbols.numeric_renames))
            if src.kind == 'erh':
                symbols.header(src.path, raw, strict=native, source=ordinal)
            elif src.kind == 'csv':
                symbols.table(src.path, raw, strict=native)
            if src.kind in ('erh', 'csv'):
                snapshot[src] = None
        for token in list(symbols.constants):
            if token.upper() in SYSTEM_VARIABLES or token.upper() in PRIVATE_RESERVED:
                definition = symbols.constants.pop(token)
                if native:
                    raise ValueError(f'{definition.path}:{definition.line}: reserved constant')
        dependencies = tuple(s for s in snapshot if s.kind in ('erh', 'csv'))
        # An unrelated source may add/remove a shadow, even when its own lowering fails.
        symbols.builtins = BUILTINS - conflicts - symbols.reserved
        if package is not None:
            package.builtins = symbols.builtins
            forbidden = HOST_FUNCTIONS | PRIVATE_RESERVED | SYSTEM_VARIABLES
            label_keys = {key.upper() for key in package.labels}
            for name in tuple(symbols.constants):
                key = name.casefold().upper()
                if (package.opaque or not symbols.headers_known or key in forbidden or name.upper() in forbidden
                        or key in label_keys or package.declarations[key] != 1):
                    if native:
                        definition = symbols.constants[name]
                        raise ValueError(f'{definition.path}:{definition.line}: constant name conflict')
                    symbols.constants.pop(name, None)
            resolve_aliases(symbols, package, forbidden, strict=native)
            symbols.resolve_time_macros(package, forbidden, strict=native)
            _resolve_const_vectors(symbols, strict=native, draft_header=drafts)
            # Ordinary @procedures live in LabelDictionary, not in the
            # variable/method namespace. Never rename a persisted variable.
            method_keys = {k.upper() for k in package.integer | package.strings}
            def shared_conflict(name: str) -> bool:
                key = name.casefold().upper()
                return (package.opaque or not symbols.headers_known or key in forbidden or name.upper() in forbidden
                        or key in (method_keys if active_order else label_keys) or package.declarations[key] != 1)

            for name, decl in list(symbols.shared.items()):
                if shared_conflict(name):
                    if native:
                        source = tuple(snapshot)[decl.source]
                        raise ValueError(f'{source.path}:{decl.line}: shared name conflict')
                    del symbols.shared[name]
            # Process disables macro expansion in ERH. Only a conflict-checked
            # integer CONST can restructure into a size; a bare vector reads [0].
            for name, extent, path, source, line, kind in symbols.saved_text_rows:
                size = symbols.constant(extent) if active_order or extent in symbols.constants else None
                vector = symbols.shared.get(extent)
                if vector is not None and vector.const_values:
                    size = vector.const_values[0]
                limit = 1_000_000 if kind == 'int' else 65536
                if (shared_conflict(name) or shared_conflict(extent) or symbols.macro_names is None
                        or any(n.upper() in symbols.macro_names or n.casefold() in symbols.methods
                               or n in symbols.numeric_renames for n in (name, extent))
                        or size is None or not 1 <= size <= limit):
                    if native:
                        raise ValueError(f'{path}:{line}: unresolved or conflicting character text size')
                    continue
                symbols.shared[name] = Shared(name, kind, size, True, source, line, chara=True)
            symbols.saved_text_rows.clear()
            symbols._shared_folded = None
            # Ordered output commands also occur in the draft reservation table.
            # For legacy method lookup, retain the package's unique-label proof.
            method_reserved = PRIVATE_RESERVED if active_order else PRIVATE_RESERVED - INSTRUCTION_METHODS
            symbols.methods = package.methods(symbols.reserved | method_reserved | SYSTEM_VARIABLES,
                                              macro_names=symbols.macro_names if symbols.headers_known else None)
            # Parsing permission only. link() must see every declaration, all
            # with one exact spelling and a by-value string method signature.
            if active_order and not package.opaque and symbols.headers_known:
                symbols.absent_display = frozenset(k for k in MISSING_DISPLAY
                                                   if k not in label_keys and k not in HOST_FUNCTIONS
                                                   and k not in BUILTINS and k not in forbidden)
                symbols.methods |= frozenset(k for k in package.strings - package.integer
                    if package.labels[k] > 1 and k.upper() not in (
                        HOST_FUNCTIONS | PRIVATE_RESERVED | SYSTEM_VARIABLES | symbols.reserved)
                    and k.upper() not in (symbols.macro_names or ()) and not symbols.has_shared(k))
            symbols.text_methods = symbols.methods & package.strings
        # Parsing permission is not a binding. Never normalize the declaration
        # count; the linker and dynamic coverage need the entire envelope.
        grants = method_candidates(package, symbols, sources) if package and IR_VERSION >= 34 else {}
        if grants:
            symbols.methods |= frozenset(grants)
        context = (COMPILER, IR_VERSION, profile, dependencies, symbols.builtins, symbols.methods,
                   symbols.text_methods, symbols.absent_display, tuple(symbols.shared.values()), frozenset(symbols.constants),
                   frozenset(symbols.time_macros.items()), symbols.macro_names is not None)
        previous = self._cache if context == self._context else {}
        fresh = {}
        hits = 0
        for src, data in snapshot.items():
            if src.kind not in ('erb', 'story'):
                continue
            if src.path in inert or src.path in skipped:
                units = ()
                hits += int(src in previous)
            elif data is None:
                pos = Span(1, 0, 0)
                units = (Unit('', pos, (), (Issue('read', pos),)),)
            elif src in previous:
                units = previous[src]
                hits += 1
            else:
                units = lower(data, author=src.kind == 'story', aliases=aliases, symbols=symbols)
            fresh[src] = units
        files = {s.path: units for s, units in fresh.items()}
        groups = certify_methods(grants, files, sources)
        # A failed grant can change both expression parsing and declaration
        # conflicts, even in units whose errors erased all their operations.
        # Keep the cache paired with its original parse context; repair only
        # this build's view, before the single bind. Each pass drops a name.
        while revoked := grants.keys() - groups.keys():
            symbols.methods -= revoked
            for src, units in fresh.items():
                raw = snapshot[src]
                if not units or raw is None:
                    continue
                # A conservative substring check also catches nested calls,
                # rejected units and declaration shadowing, not just linked IR.
                text = raw.decode('utf-8-sig').casefold()
                if any(name in text for name in revoked):
                    files[src.path] = lower(raw, author=src.kind == 'story', aliases=aliases, symbols=symbols)
            grants = {name: grants[name] for name in groups}
            groups = certify_methods(grants, files, sources)
        linked = bind(files, package=package, sources=sources, method_groups=groups,
                      writer_symbols=symbols, engine_order=ordered_paths)
        ordered_labels = linked.ordered_labels if active_order else frozenset()
        if any(s.digest is None for s in dependencies):
            linked = {path: tuple(replace(u, ops=(), issues=u.issues + (Issue('dependency', u.header),))
                                  for u in group) for path, group in linked.items()}
        result = Build(tuple(snapshot), profile, linked, hits, symbols, inert=inert, inactive=views,
                       method_groups=groups, engine_order=ordered_paths,
                       ordered_labels=ordered_labels)
        result.check_inert()
        self._context, self._cache = context, fresh
        return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--native-rules', action='store_true')
    parser.add_argument('--method-source', action='append', help='One exact relative ERB path per independent method pair (native import only)')
    args = parser.parse_args()
    try:
        method_source = tuple(args.method_source) if args.method_source else None
        profile = Profile.native_rules() if args.native_rules else Profile()
        if method_source and profile.adapted:
            profile = replace(profile, load_order='emuera-enumerated-v1')
        report = Session().build(args.root, profile, method_source=method_source).summary()
    except (OSError, ValueError):
        print('inventory unavailable')
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0 if report['inventory']['erb'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
