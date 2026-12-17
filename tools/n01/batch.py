"""Read-only N01 inventory. CLI prints counters only, never source or local names."""
from __future__ import annotations

import argparse
import json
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
from .domains import method_domains
from .gates import _fold
from .equivalence import certify_methods, equal_ir, method_candidates
from .inert import INERT_REASONS, inert_reason
from .compiler import (BEGIN_ENTRIES, BitWrite, COMPILER, DEFAULT_OUTPUT, EVENTS, IR_VERSION, OUTPUT_WORDS, PRIVATE_RESERVED, SYSTEM, SYSTEM_NUMBER,
                       RESTART_WORDS, SYSTEM_VARIABLES, Issue, Op, Private, PrivateMatrix, PrivateRef, PrivateText, Span, State, Unit,
                       BareTextPair, _ref_guard, _writer_extent, _writer_predicate, lower)
from .symbols import BUILTINS, HOST_FUNCTIONS, PackageNames, Shared, Symbols, builtin_conflicts
from .terms import (BareFirst, BareSlot, BareTextSlot, BorrowedIntVector, BorrowedTextVector, Builtin, Button, Call, CopyArray, Counted, DataGroups, Expr, Fill, Format,
                    FormArgs, FormCall, FormMethod, GetNum, Index, Invalid, Literal, Method, stable_index,
                    LEVEL, NAME, PaddedLiteral, RemoveArray, SharedTextSlot, Slot, SplitText, Store, TextMethod, TextStore,
                    TOKEN, calls, expression, integer_literal, is_text, render)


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
        return ''.join(f"#DIM CONST {d.name}, {d.size} = {', '.join(map(str, d.const_values))}\n"
                       if d.const_values is not None else
                       ('#DIMS ' if d.kind == 'str' else '#DIM ')
                       + ('GLOBAL ' if d.global_save else 'CHARADATA ' if d.chara else '')
                       + ('SAVEDATA ' if d.save else '') + d.name
                       + (f' = {d.initial}' if d.initial is not None else f', {d.size}') + (f', {d.second}' if d.second is not None else '') + '\n'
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
        value_words = {'print-values': '逐项输出', 'print-values-line': '逐项输出行',
                       'print-values-wait': '逐项输出等待', 'return-values': '返回'}
        terms = {'redraw': '重绘', 'skip-display': '跳过显示', 'set-font': '设置字体',
                 'print-string': '输出字符串', 'print-string-line': '输出字符串行',
                 'print-string-wait': '输出字符串等待', 'forward': '前跳', 'call-method': '执行方法', 'if': '若式', 'elseif': '另若式', 'select': '选择', 'return': '返回',
                 'load': '读档', 'return-method': '方法返回', 'return-text-method': '方法返回', 'while': '当', 'loop': '循环若',
                 'clear-lines': '清行', 'foreground': '字色', 'background': '底色', 'font-style': '字形'}
        lines = []
        for unit in group:
            params = ', '.join(p.render() for p in unit.params)
            lines.append(f'场景 {unit.source_name}' + (f'({params})' if params else ''))
            if unit.local_size is not None:
                lines.append(f'局部容量 {unit.local_size}')
            if unit.locals_size is not None:
                lines.append(f'局部字符串容量 {unit.locals_size}')
            if unit.method:
                lines.append('字符串方法' if unit.returns == 'str' else '方法')
            for decl in unit.private:
                if isinstance(decl, PrivateRef):
                    word = '私有字符串' if decl.text else '私有'
                    lines.append(f'{word} REF {decl.name}')
                    continue
                if isinstance(decl, PrivateMatrix):
                    lines.append(f'私有 STATIC {decl.name}, {decl.size}, {decl.second}')
                    continue
                if decl.dynamic and (decl.const or (isinstance(decl, PrivateText) and decl.initial)):
                    raise ValueError('dynamic private initializer')
                mode = 'CONST' if decl.const else 'DYNAMIC' if decl.dynamic else 'STATIC'
                if isinstance(decl, PrivateText):
                    suffix = ' = ' + ', '.join(f'"{v}"' for v in decl.initial) if decl.initial else ''
                    lines.append(f'私有字符串 {mode} {decl.name}, {decl.size}{suffix}')
                else:
                    suffix = ' = ' + ', '.join(map(str, decl.initial)) if decl.initial else ''
                    lines.append(f'私有 {mode} {decl.name}, {decl.size}{suffix}')
            for i, op in enumerate(unit.ops):
                value = op.value
                if op.kind == 'debug-sif':
                    lines.append('调试单若 ' + render(value))
                elif op.kind == 'local-anchor':
                    lines.append('局部标记 ' + value)
                elif op.kind in ('case-point', 'case-goto'):
                    lines.append(('选择定点 ' if op.kind == 'case-point' else '选择转往 ') + value)
                elif op.kind == 'sif-line':
                    lines.append('插值说 ' + value.render() if isinstance(value, Format) else '说 ' + value)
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
                    lines.append('赋值 ' + value.render(append=op.kind == 'append-text'))
                elif op.kind == 'reset-stain':
                    lines.append('重置污渍 ' + value.bank)
                elif op.kind == 'character-column':
                    dest, column, byte = value
                    lines.append(f'全员写列 {dest.bank}, {render(column)}, {byte}')
                elif op.kind == 'timed-input':
                    lines.append('限时输入整数 ' + ', '.join(map(str, value)))
                elif op.kind == 'timed-wait':
                    lines.append(f'限时等候 {value[0]}, {value[1]}')
                elif op.kind == 'times':
                    dest, factor = value
                    # The factor is the source decimal token, not a binary float.
                    lines.append(f'倍率写入 {dest.render()}, {factor}')
                elif op.kind == 'power':
                    dest, base, exponent = value
                    lines.append(f'求幂写入 {dest.render()}, {render(base)}, {render(exponent)}')
                elif isinstance(value, (Call, Store)):
                    word = {'call': '调用', 'jump': '转入', 'trycall': '尝试调用',
                            'tryjump': '尝试转入', 'store': '赋值', 'character-update': '赋值', 'indexed-store': '赋值'}[op.kind]
                    lines.append(f'{word} {value.render()}')
                elif op.kind == 'save':
                    number, note = value
                    title = render(Literal(note)) if self.symbols.native else f'"{note}"'
                    lines.append(f'存档 {number}, {title}')
                elif op.kind == 'custom-bar':
                    lines.append(f'自定分隔线 {value}')
                elif isinstance(value, BitWrite):
                    word = {'setbit': '置位', 'clearbit': '清位', 'invertbit': '翻位'}[op.kind]
                    lines.append(f'{word} {value.dest.render()}, ' + ', '.join(map(render, value.bits)))
                elif op.kind == 'case':
                    items = (render(v) if isinstance(v, (Literal, GetNum, Slot, Method, Expr)) else str(v) for v in value)
                    lines.append('取值 ' + ', '.join(items))
                elif op.kind == 'begin':
                    lines.append('切换场景 ' + value)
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

        def operand(v):
            # lower() only has lexical evidence, not the linked callee. A bare
            # actual must round-trip as such; an explicit :0 must not compare equal.
            if type(v) is Call and type(v.args) is BareTextPair:
                return Call(v.name, tuple(BorrowedTextVector(a.bank) for a in v.args))
            if type(v) is Call and type(v.args) is BareFirst:
                borrow = BorrowedTextVector if type(v.args[0]) is SharedTextSlot else BorrowedIntVector
                return Call(v.name, (borrow(v.args[0].bank), *v.args[1:]))
            return v

        def semantics(units):
            return [(u.source_name, u.params, u.returns, u.local_size, u.locals_size,
                     [(type(d), d._replace(at=None)) for d in u.private],
                     [(op.kind, operand(op.value)) for op in u.ops]) for u in units]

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


def same_body(first: Unit, other: Unit) -> bool:
    """Compare all semantic fields, never coordinates. Named tuples of
    distinct IR types can otherwise compare equal as plain tuples.
    """
    if (first.name != other.name or first.source_name != other.source_name
            or first.name in SYSTEM or SYSTEM_NUMBER.fullmatch(first.name)
            or first.method or other.method or first.private or other.private
            or first.local_size != other.local_size or first.locals_size != other.locals_size
            or any(op.kind == 'placeholder' for op in first.ops)
            or first.issues or other.issues or not first.ops or len(first.ops) != len(other.ops)):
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


def _format_method(root: Unit, files, names, package: PackageNames) -> bool:
    if _format_leaf(root):
        return True
    # Not a purity proof. Keep live calls, including local writes, in source order.
    # Only a two-integer string method can opt into this closed, acyclic subgraph.
    if (root.returns != 'str' or len(root.params) != 2
            or any(is_text(p.dest) or type(p.default) is not int for p in root.params)):
        return False
    return _closed_method_graph(root, files, names, package)


def _closed_method_graph(root: Unit, files, names, package: PackageNames) -> bool:
    """Mirror CheckFormatGraph: static, acyclic by-value calls, including nested operands."""
    active, done = set(), set()
    stack = [(root, False)]
    while stack:
        unit, leaving = stack.pop()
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
        stack.append((unit, True))
        local = {'LOCAL', 'LOCALS', 'ARG', 'ARGS'} | {d.name for d in unit.private}
        for op in unit.ops:
            if op.kind in ('store', 'text-store', 'string-store', 'append-text'):
                if op.value.dest.bank not in local or not stable_index(op.value.dest):
                    return False
            elif op.kind not in ('if', 'if-flag', 'elseif', 'else', 'end', 'select', 'case', 'default',
                                 'end-select', 'call-method', 'return-method', 'return-text-method', 'throw'):
                return False
            for edge in calls(op.value):
                targets = names.get(edge.name, ())
                if not isinstance(edge, Method) or len(targets) != 1 or package.labels[edge.name] != 1:
                    return False
                path, index = targets[0]
                stack.append((files[path][index], False))
    return True


def _ref_indices(value):
    """Literal reads and removal positions in a locally certified integer REF body.

    Live axes stay on the original operand for host bounds checks.
    """
    if type(value) is SharedTextSlot:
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


def bind(files: dict[str, tuple[Unit, ...]], *, package: PackageNames | None = None,
         writer_symbols: Symbols | None = None,
         sources: dict[str, bytes | None] | None = None,
         method_groups: dict[str, tuple[tuple[str, int], ...]] | None = None) -> dict[str, tuple[Unit, ...]]:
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

    player_procedures = set()
    ref_targets = set()
    for path, group in files.items():
        for slot, unit in enumerate(group):
            if unit.name:
                names[unit.name].append((path, slot))
            if not unit.method and len(unit.params) == 1 and unit.params[0].dest.bank == 'PLAYER':
                if not package or package.opaque or package.labels[unit.name] != 1:
                    fail((path, slot), Issue('dispatch', unit.header))
                player_procedures.add((path, slot))
            if (any(p.default is None and p.dest.bank not in ('TARGET', 'PLAYER') for p in unit.params)
                    or any(isinstance(d, PrivateRef) for d in unit.private)):
                ref_targets.add((path, slot))
            if unit.issues:
                pending.append((path, slot))
    # Both roles share the same vector. Include literal reads in the leaf
    # even if it follows its caller in the manifest. Ambiguity and missing
    # edges are still rejected by ordinary linking below.
    # Recount the two borrows against the same package declarations as lower().
    writers = {(p, i): _writer_extent(u.ops, u.params, symbols=writer_symbols) for p, i in ref_targets
               if not (u := files[p][i]).method and not u.issues}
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
        if compound:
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
                locations = names.get(name, ())
                if len(locations) != 1 or (package.labels[name] != 1 and name not in equivalent_methods):
                    fail(loc, Issue('dynamic-coverage', op.at))
                    return
                path, slot = locations[0]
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
                    locations = names.get(name, ())
                    if (package.labels[name] != 1 and name not in equivalent_methods) or len(locations) != 1:
                        fail(loc, Issue('dynamic-coverage', op.at))
                        return
                    path, slot = locations[0]
                    spellings[name] = files[path][slot].source_name
                    original.append((spellings[name], name))
                exact_templates[exact] = tuple((name, spellings[name])
                                               for name in _candidates(exact, sorted(original)))
            # The cached envelope has already passed whole-package uniqueness
            # and ordinal spelling checks. The form's value domain is site-local.
            candidates = tuple(name for name, spelling in exact_templates[exact] if may_name(form, spelling))
        elif op.kind == 'call-form-args':
            # Procedure lookup folds case; only the integer suffix is site-specific.
            # A digit run such as 01 is not evidence that the call can resolve.
            folded = Format((template[0], form.fragments[1]))
            candidates = tuple(name for name in candidates if may_name(folded, name.upper()))
        # Only TRY forms allow a genuinely empty, fully scanned candidate set.
        if not candidates and (method or required):
            fail(loc, Issue('unresolved-call', op.at))
            return
        # A rejected site has no usable dispatch graph. Publishing a prefix
        # would make reverse reachability depend on the first bad spelling.
        resolved = []
        for name in candidates:
            targets = names.get(name, ())
            if (package.labels[name] != 1 and name not in equivalent) or len(targets) != 1:
                fail(loc, Issue('dynamic-coverage', op.at))
                return
            dest, i = targets[0]
            target = files[dest][i]
            if (name in EVENTS or bool(target.method) != method or (dest, i) in ref_targets
                    or (dest, i) in player_procedures
                    or ((required or compound) and (name in SYSTEM or SYSTEM_NUMBER.fullmatch(name)))):
                fail(loc, Issue('dispatch', op.at, via=(dest, i)))
                return
            # All accepted parameters are fixed by-value and have defaults.
            # Signature/implementation failures travel through the same queue
            # as ordinary calls. Do not turn a blocked match into a TRY miss.
            if not target.issues:
                try:
                    # Check every possible signature without adding defaults to
                    # the IR: only the selected target can supply its defaults.
                    Call(name, op.value.args if has_args else ()).values_for(target.params)
                except Invalid as exc:
                    fail(loc, Issue(str(exc), op.at, via=(dest, i)))
                    return
            resolved.append((dest, i))
        for target_loc in resolved:
            callers[target_loc].append((loc, op.at))

    for path, group in files.items():
        for slot, unit in enumerate(group):
            loc = (path, slot)
            if (unit.name and len(names[unit.name]) > 1
                    or unit.method and package and package.labels[unit.name] != 1 and unit.name not in equivalent_methods):
                fail(loc, Issue('ambiguous', unit.header))
            if unit.ops and unit.ops[0].kind == 'placeholder' and loc not in placeholders:
                fail(loc, Issue('invalid-placeholder', unit.header))
            tails = {}
            for op_index, op in enumerate(unit.ops):
                if op.kind == 'begin':
                    # A package dependency, NOT a CALL. The host schedules it
                    # only when Return reaches the system dispatcher.
                    entry = BEGIN_ENTRIES[op.value]
                    matches = names.get(entry.casefold(), ())
                    if len(matches) != 1:
                        fail(loc, Issue('begin-entry', op.at))
                    else:
                        dest, index = matches[0]
                        target = files[dest][index]
                        if target.method or target.params or target.source_name != entry:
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
                    if len(targets) != 1:
                        fail(loc, Issue('unresolved-call', op.at))
                    else:
                        dest, index = targets[0]
                        target = files[dest][index]
                        if call is op.value and op.exact_target and op.exact_target != target.source_name:
                            # No evidence that the host would fold case for this label.
                            fail(loc, Issue('target-spelling', op.at, via=(dest, index)))
                        elif ((dest, index) in player_procedures and
                              (op.kind != 'call' or call is not op.value or op.exact_target is not None)):
                            fail(loc, Issue('dispatch', op.at, via=(dest, index)))
                        elif (call.name in EVENTS or isinstance(call, Method) != bool(target.method)
                              or isinstance(call, TextMethod) != (target.returns == 'str')):
                            fail(loc, Issue('dispatch', op.at))
                        elif (op.kind == 'indexed-store' and (not package or package.opaque
                              or package.labels[call.name] != 1 or (dest, index) in ref_targets
                              or len(target.params) != 2 or is_text(target.params[0].dest)
                              or not is_text(target.params[1].dest))):
                            fail(loc, Issue('index-method', op.at, via=(dest, index)))
                        elif (not target.issues and isinstance(call.args, FormArgs)
                              and (not package or package.opaque or package.labels[call.name] != 1
                                   or len(call.args) != len(target.params)
                                   or not _format_method(target, files, names, package))):
                            fail(loc, Issue('format-method', op.at, via=(dest, index)))
                        elif (op.kind == 'character-update' and op.value.operator == '|='
                              and op.value.dest.bank != 'STAIN' and (dest, index) in ref_targets):
                            fail(loc, Issue('ref-argument', op.at, via=(dest, index)))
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
                        elif not target.issues:
                            try:
                                if loc in ref_targets or (dest, index) in ref_targets:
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
                                # Only direct CASE equality methods are imported as zero-argument
                                # calls. A draft may spell out their defaults, not change them.
                                if (op.kind == 'case' and args and method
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
                                    if method and bare and target.params[0].default is None:
                                        fixed = {**holes, 0: BareTextSlot(*call.args[0])}
                                    tails[id(call)] = text_positions, defaults, fixed
                            except Invalid as exc:
                                fail(loc, Issue(str(exc), op.at, via=(dest, index)))
                        callers[targets[0]].append((loc, op.at))
            if tails and not linked[path][slot].issues:
                linked[path][slot] = replace(unit, ops=_explicit_methods(unit.ops, tails))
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
    return {path: tuple(group) for path, group in linked.items()}


def _const_integer(text: str, scope: Symbols) -> int:
    """Reduce only exact scalar CONST reads and checked integer +, -, * trees."""
    text = text.strip(' \t')
    if integer_literal(text):
        return int(text)
    # Reject live slots, token rewrites, increments, calls and non-decimal literals.
    tokens = TOKEN.findall(text)
    if (not tokens or len(tokens) > 128 or any(
            part not in ('(', ')', '+', '-', '*') and not integer_literal(part)
            and scope.constant(part) is None for part in tokens)):
        raise Invalid('const-expression')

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
        snapshot: dict[Source, bytes | None] = {}
        inert: dict[str, str] = {}
        views = None
        skipped = set()
        package = PackageNames() if profile.adapted else None
        symbols = Symbols(native=profile.adapted, system_no_target=profile.system_no_target, compati_rand=profile.compati_rand,
                          methods=tuple(n.casefold() for n in profile.verified_methods))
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
            def shared_conflict(name: str) -> bool:
                key = name.casefold().upper()
                return (package.opaque or not symbols.headers_known or key in forbidden or name.upper() in forbidden
                        or key in label_keys or package.declarations[key] != 1)

            for name, decl in list(symbols.shared.items()):
                if shared_conflict(name):
                    if native:
                        source = tuple(snapshot)[decl.source]
                        raise ValueError(f'{source.path}:{decl.line}: shared name conflict')
                    del symbols.shared[name]
            # Process disables macro expansion in ERH. Only a conflict-checked
            # integer CONST can restructure into a size; a bare vector reads [0].
            for name, extent, path, source, line in symbols.saved_text_rows:
                size = symbols.constant(extent)
                vector = symbols.shared.get(extent)
                if vector is not None and vector.const_values:
                    size = vector.const_values[0]
                if (shared_conflict(name) or shared_conflict(extent) or symbols.macro_names is None
                        or any(n.upper() in symbols.macro_names or n.casefold() in symbols.methods
                               or n in symbols.numeric_renames for n in (name, extent))
                        or size is None or not 1 <= size <= 65536):
                    if native:
                        raise ValueError(f'{path}:{line}: unresolved or conflicting character text size')
                    continue
                symbols.shared[name] = Shared(name, 'str', size, True, source, line, chara=True)
            symbols.saved_text_rows.clear()
            symbols.methods = package.methods(symbols.reserved | PRIVATE_RESERVED | SYSTEM_VARIABLES,
                                              macro_names=symbols.macro_names if symbols.headers_known else None)
            symbols.text_methods = symbols.methods & package.strings
        # Parsing permission is not a binding. Never normalize the declaration
        # count; the linker and dynamic coverage need the entire envelope.
        grants = method_candidates(package, symbols, sources) if package and IR_VERSION >= 34 else {}
        if grants:
            symbols.methods |= frozenset(grants)
        context = (COMPILER, IR_VERSION, profile, dependencies, symbols.builtins, symbols.methods,
                   symbols.text_methods, tuple(symbols.shared.values()), frozenset(symbols.constants),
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
        linked = bind(files, package=package, sources=sources, method_groups=groups, writer_symbols=symbols)
        if any(s.digest is None for s in dependencies):
            linked = {path: tuple(replace(u, ops=(), issues=u.issues + (Issue('dependency', u.header),))
                                  for u in group) for path, group in linked.items()}
        result = Build(tuple(snapshot), profile, linked, hits, symbols, inert=inert, inactive=views,
                       method_groups=groups)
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
        report = Session().build(args.root, profile, method_source=method_source).summary()
    except (OSError, ValueError):
        print('inventory unavailable')
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0 if report['inventory']['erb'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
