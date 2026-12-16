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
from pathlib import Path

from .aliases import resolve_aliases
from .dispatch import may_name
from .domains import method_domains
from .equivalence import certify_methods, equal_ir, method_candidates
from .inert import INERT_REASONS, inert_reason
from .compiler import (BitWrite, COMPILER, DEFAULT_OUTPUT, EVENTS, IR_VERSION, OUTPUT_WORDS, PRIVATE_RESERVED, SYSTEM, SYSTEM_NUMBER,
                       SYSTEM_VARIABLES, Issue, Op, Private, PrivateMatrix, PrivateRef, PrivateText, Span, State, Unit, lower)
from .symbols import BUILTINS, HOST_FUNCTIONS, PackageNames, Symbols, builtin_conflicts
from .terms import (Builtin, Button, Call, CopyArray, Counted, DataGroups, Expr, Fill, Format, FormCall, FormMethod, GetNum, Invalid, Literal, Method,
                    LEVEL, NAME, PaddedLiteral, RemoveArray, SharedTextSlot, Slot, SplitText, Store, TextMethod, TextStore,
                    TOKEN, calls, is_text, render)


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

    def identity(self) -> str:
        key = self.selected.encode() + b'\0' + self.source.path.encode() + b'\0' + self.view_digest
        return 'method-source:' + sha256(key).hexdigest()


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
    inactive: InactiveSource | None = None
    method_groups: dict[str, tuple[tuple[str, int], ...]] = field(default_factory=dict)

    def check_inert(self) -> None:
        empty = {path for path, units in self.files.items() if not units}
        expected = set(self.inert)
        skipped = self.inactive
        if skipped is not None:
            if (not isinstance(skipped, InactiveSource) or skipped.source not in self.manifest
                    or skipped.source.path in expected or not self.files.get(skipped.selected)
                    or skipped.identity() != self.profile.variants):
                raise ValueError('invalid inactive evidence')
            expected.add(skipped.source.path)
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
            if self.inactive is not None and self.inactive.source in sources:
                file_votes['INACTIVE'] = 1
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
        return ''.join(('#DIMS ' if d.kind == 'str' else '#DIM ')
                       + ('CHARADATA ' if d.chara else '') + ('SAVEDATA ' if d.save else '')
                       + f'{d.name}, {d.size}' + (f', {d.second}' if d.second is not None else '') + '\n'
                       for d in self.symbols.shared.values())

    def draft(self, path: str) -> str:
        """Produce an editable copy only for a wholly lowered item. Never patch its source."""
        group = self.files[path]
        if not group or path in self.inert or any(u.state != State.GENERATED for u in group):
            raise ValueError('incomplete source')
        aliases = {value: key for key, value in self.profile.aliases}
        simple = {'debug-if': '调试开始', 'debug-end': '调试结束', 'catch': '捕获', 'end-catch': '结束捕获',
                  'wait': '等候', 'else': '否则', 'end': '结束', 'default': '其余', 'end-select': '结束选择',
                  'reset-foreground': '恢复字色', 'reset-background': '恢复底色', 'separator-line': '分隔线',
                  'add-bold': '加粗', 'add-italic': '倾斜', 'input-int': '输入整数', 'input-text': '输入文本',
                  'next': '下次', 'rend': '结束重复', 'wend': '结束当', 'do': '执行', 'restart-method': '重启方法',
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
                if decl.dynamic and (decl.initial or decl.const):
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
                if op.kind in value_words:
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
                elif op.kind in ('try-form', 'try-catch-form'):
                    word = '尝试插值调用' if op.kind == 'try-form' else '捕获插值调用'
                    lines.append(word + ' ' + value.render())
                elif isinstance(value, (FormMethod, FormCall)):
                    word = {'call-form-method': '插值执行方法', 'call-form-args': '插值调用',
                            'try-form-args': '尝试插值调用', 'try-catch-form-args': '捕获插值调用'}[op.kind]
                    args = ', '.join(map(render, value.args))
                    lines.append(f'{word} {value.form.render()}({args})')
                elif isinstance(value, RemoveArray):
                    lines.append(f'移除数组段 {value.bank}, {render(value.start)}, {render(value.count)}')
                elif op.kind == 'throw':
                    form = value if isinstance(value, Format) else Format((value,))
                    lines.append('抛错 ' + form.render() if value else '抛错')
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
                elif isinstance(value, SplitText):
                    lines.append('拆分 ' + value.render())
                elif isinstance(value, CopyArray):
                    lines.append(f'复制数组 "{value.source}", "{value.dest}"')
                elif op.kind == 'clear-array':
                    lines.append('清空数组 ' + value)
                elif op.kind == 'clear-text':
                    lines.append('清空整列 ' + value)
                elif isinstance(value, Fill):
                    lines.append('整列 ' + value.render())
                elif isinstance(value, Counted):
                    lines.append('重复 ' + render(value.limit) if op.kind == 'repeat' else '计数 ' + value.render())
                elif isinstance(value, TextStore):
                    lines.append('赋值 ' + value.render(append=op.kind == 'append-text'))
                elif op.kind == 'times':
                    dest, factor = value
                    # The factor is the source decimal token, not a binary float.
                    lines.append(f'倍率写入 {dest.render()}, {factor}')
                elif op.kind == 'power':
                    dest, base, exponent = value
                    lines.append(f'求幂写入 {dest.render()}, {render(base)}, {render(exponent)}')
                elif isinstance(value, (Call, Store)):
                    word = {'call': '调用', 'jump': '转入', 'trycall': '尝试调用',
                            'tryjump': '尝试转入', 'store': '赋值', 'character-update': '赋值'}[op.kind]
                    lines.append(f'{word} {value.render()}')
                elif op.kind == 'save':
                    number, note = value
                    lines.append(f'存档 {number}, "{note}"')
                elif op.kind == 'custom-bar':
                    lines.append(f'自定分隔线 {value}')
                elif isinstance(value, BitWrite):
                    word = {'setbit': '置位', 'clearbit': '清位', 'invertbit': '翻位'}[op.kind]
                    lines.append(f'{word} {value.dest.render()}, ' + ', '.join(map(render, value.bits)))
                elif op.kind == 'case':
                    items = (render(v) if isinstance(v, (Literal, GetNum, Slot, Method)) else str(v) for v in value)
                    lines.append('取值 ' + ', '.join(items))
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

        def semantics(units):
            return [(u.source_name, u.params, u.returns, u.local_size, u.locals_size,
                     [(type(d), d._replace(at=None)) for d in u.private],
                     [(op.kind, op.value) for op in u.ops]) for u in units]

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


def _explicit_methods(value, tails: dict[int, tuple]):
    """Rewrite only linked IR. Walk children first so outer calls keep completed inner arguments."""
    if isinstance(value, Call) and id(value) in tails:
        _, _, holes = tails[id(value)]
        return Call(value.name, tuple(holes[i] if arg is None else _explicit_methods(arg, tails)
                                      for i, arg in enumerate(value.args)))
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
        text_positions, defaults, holes = tails[id(value)]
        args = changes.get('args', value.args)
        changes['args'] = tuple(holes[i] if arg is None else Builtin('TOSTR', (arg,)) if i in text_positions else arg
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

    ref_targets = set()
    for path, group in files.items():
        for slot, unit in enumerate(group):
            if unit.name:
                names[unit.name].append((path, slot))
            if (any(p.default is None for p in unit.params)
                    or any(isinstance(d, PrivateRef) for d in unit.private)):
                ref_targets.add((path, slot))
            if unit.issues:
                pending.append((path, slot))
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
    exact_templates = {}
    procedure_guards = {}

    def link_form(loc, op, op_index):
        if not package or package.opaque:
            fail(loc, Issue('dynamic-coverage', op.at))
            return
        method = isinstance(op.value, FormMethod)
        has_args = isinstance(op.value, (FormMethod, FormCall))
        form = op.value.form if has_args else op.value
        if method:
            form = _method_domain(files[loc[0]][loc[1]], form)
        template = _template(form)
        if template not in templates:
            templates[template] = tuple(_candidates(template, index_names))
        candidates = templates[template]
        domain = domains.get((files[loc[0]][loc[1]].name, op_index)) if method else None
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
        if not candidates and (method or op.kind == 'call-form-args'):
            fail(loc, Issue('unresolved-call', op.at))
            return
        for name in candidates:
            targets = names.get(name, ())
            if (package.labels[name] != 1 and name not in equivalent) or len(targets) != 1:
                fail(loc, Issue('dynamic-coverage', op.at))
                return
            dest, i = targets[0]
            target = files[dest][i]
            if (name in EVENTS or bool(target.method) != method or (dest, i) in ref_targets
                    or (op.kind == 'call-form-args' and (name in SYSTEM or SYSTEM_NUMBER.fullmatch(name)))):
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
            callers[dest, i].append((loc, op.at))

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
                if op.kind in ('try-form', 'try-catch-form', 'try-form-args', 'try-catch-form-args',
                               'call-form-args', 'call-form-method'):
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
                        elif (call.name in EVENTS or isinstance(call, Method) != bool(target.method)
                              or isinstance(call, TextMethod) != (target.returns == 'str')):
                            fail(loc, Issue('dispatch', op.at))
                        elif not target.issues and (dest, index) in ref_targets:
                            # Never default, convert or copy a reference. Keep the normal
                            # caller edge below so a later callee failure still propagates.
                            if (not package or package.opaque or package.labels[call.name] != 1
                                    or op.kind != 'call-method' or call is not op.value
                                    or type(call) is not TextMethod or not _ref_arguments(unit, target, call)):
                                fail(loc, Issue('ref-argument', op.at, via=(dest, index)))
                        elif not target.issues:
                            try:
                                method = isinstance(call, Method)
                                if method and package is None and len(call.args) != len(target.params):
                                    raise Invalid('arity')
                                # Only native methods can opt into integer -> string.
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
                                if method and package and 'TOSTR' in package.builtins and not package.opaque:
                                    text_positions = {i for i, (arg, param) in enumerate(zip(args, target.params))
                                                      if is_text(param.dest) and not is_text(arg)}
                                    if text_positions:
                                        args = tuple(Builtin('TOSTR', (arg,)) if i in text_positions else arg
                                                     for i, arg in enumerate(args))
                                values = Call(call.name, args).values_for(target.params)
                                if holes or (method and (text_positions or len(values) > len(args))):
                                    defaults = tuple(Expr('-', (-v,)) if isinstance(v, int) and v < 0 else v
                                                     for v in values[len(args):])
                                    tails[id(call)] = text_positions, defaults, holes
                            except Invalid as exc:
                                fail(loc, Issue(str(exc), op.at, via=(dest, index)))
                        callers[targets[0]].append((loc, op.at))
            if tails and not linked[path][slot].issues:
                linked[path][slot] = replace(unit, ops=_explicit_methods(unit.ops, tails))
    while pending:
        path, slot = pending.popleft()
        for caller, at in callers.get((path, slot), ()):
            fail(caller, Issue('callee', at, linked[path][slot].state, (path, slot)))
    return {path: tuple(group) for path, group in linked.items()}


class Session:
    """One-generation, in-memory cache of source-local lowering only."""

    def __init__(self):
        self._context = None
        self._cache: dict[Source, tuple[Unit, ...]] = {}

    def build(self, root: Path, profile: Profile = Profile(), *, drafts: bool = False,
              native: bool = False, method_source: str | None = None) -> Build:
        selecting = method_source is not None
        if selecting and (not profile.adapted or drafts or type(method_source) is not str or not method_source):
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
            from .variants import method_path_key, select_methods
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
        skipped = None
        package = PackageNames() if profile.adapted else None
        symbols = Symbols(native=profile.adapted, system_no_target=profile.system_no_target, compati_rand=profile.compati_rand,
                          methods=tuple(n.casefold() for n in profile.verified_methods))
        conflicts = {n.upper() for n in symbols.methods}
        for path in paths:
            name = path.relative_to(root).as_posix()
            try:
                raw = path.read_bytes()
            except OSError:
                if native or selecting:
                    raise ValueError(f'{name}:1: unreadable input') from None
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
            if method_source not in inputs or profile.variants != 'unknown':
                raise ValueError('invalid or conflicting method source')
            view = select_methods(inputs, method_source)
            masked = [s for s in snapshot if s.kind == 'erb' and view.get(s.path) != snapshot[s]]
            if view.keys() != inputs.keys() or len(masked) != 1 or masked[0].path == method_source:
                raise ValueError('expected one inactive method source')
            inactive = masked[0]
            data = view[inactive.path]
            if len(data) != len(snapshot[inactive]):
                raise ValueError('method selection changed source offsets')
            snapshot[inactive] = data
            # A change in another file may move the masked ranges of an otherwise
            # unchanged source. Include the effective mask in the cache key too.
            receipt = InactiveSource(method_source, inactive, sha256(data).digest())
            profile = replace(profile, variants=receipt.identity())
            # Only the selector-proved peer may have no labels left. An inert
            # original or any unexplained active content is not such a peer.
            if inactive.path not in inert and inert_reason(data) in ('blank', 'comments'):
                skipped = receipt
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
            for name, decl in list(symbols.shared.items()):
                key = name.casefold().upper()
                if (package.opaque or not symbols.headers_known or key in forbidden or name.upper() in forbidden
                        or key in label_keys or package.declarations[key] != 1):
                    if native:
                        source = tuple(snapshot)[decl.source]
                        raise ValueError(f'{source.path}:{decl.line}: shared name conflict')
                    del symbols.shared[name]
            symbols.methods = package.methods(symbols.reserved | PRIVATE_RESERVED | SYSTEM_VARIABLES)
            symbols.text_methods = symbols.methods & package.strings
        # Parsing permission is not a binding. Never normalize the declaration
        # count; the linker and dynamic coverage need the entire envelope.
        grants = method_candidates(package, symbols, sources) if package and IR_VERSION >= 34 else {}
        if grants:
            symbols.methods |= frozenset(grants)
        context = (COMPILER, IR_VERSION, profile, dependencies, symbols.builtins, symbols.methods,
                   symbols.text_methods, tuple(symbols.shared.values()), frozenset(symbols.constants),
                   frozenset(symbols.time_macros.items()))
        previous = self._cache if context == self._context else {}
        fresh = {}
        hits = 0
        for src, data in snapshot.items():
            if src.kind not in ('erb', 'story'):
                continue
            if src.path in inert or (skipped is not None and src == skipped.source):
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
        linked = bind(files, package=package, sources=sources, method_groups=groups)
        if any(s.digest is None for s in dependencies):
            linked = {path: tuple(replace(u, ops=(), issues=u.issues + (Issue('dependency', u.header),))
                                  for u in group) for path, group in linked.items()}
        result = Build(tuple(snapshot), profile, linked, hits, symbols, inert=inert, inactive=skipped,
                       method_groups=groups)
        result.check_inert()
        self._context, self._cache = context, fresh
        return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--native-rules', action='store_true')
    parser.add_argument('--method-source', action='append', help='One exact relative ERB path (native import only)')
    args = parser.parse_args()
    try:
        # Unpack exactly one choice; never let a later option override the first.
        method_source, = args.method_source or (None,)
        profile = Profile.native_rules() if args.native_rules else Profile()
        report = Session().build(args.root, profile, method_source=method_source).summary()
    except (OSError, ValueError):
        print('inventory unavailable')
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0 if report['inventory']['erb'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
