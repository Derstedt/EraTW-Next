"""Read-only N01 inventory. CLI prints counters only, never source or local names."""
from __future__ import annotations

import json
import stat
import sys
from codecs import BOM_UTF8
from collections import Counter, defaultdict, deque
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
from pathlib import Path

from .compiler import COMPILER, IR_VERSION, Issue, Span, State, Unit, lower


@dataclass(frozen=True)
class Profile:
    baseline: str = 'unknown'
    dialect: str = 'literal-v1'
    config: str = 'unknown'
    load_order: str = 'unknown'
    overlay: str = 'unknown'
    variants: str = 'unknown'
    aliases: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True)
class Source:
    path: str
    digest: str | None
    encoding: str

    @property
    def kind(self) -> str:
        return self.path.rsplit('.', 1)[-1].lower()


@dataclass(frozen=True)
class Build:
    manifest: tuple[Source, ...]
    profile: Profile
    files: dict[str, tuple[Unit, ...]]
    reused: int
    ir_version: int = IR_VERSION
    compiler: str = COMPILER

    def summary(self) -> dict:
        def counts(states):
            totals = Counter(states)
            return {state.name: totals[state] for state in State}

        def inventory(sources):
            groups = [self.files[s.path] for s in sources if s.kind == 'erb']
            return {
                'erb': len(groups),
                'erh': sum(s.kind == 'erh' for s in sources),
                'csv': sum(s.kind == 'csv' for s in sources),
                'files': counts(max(u.state for u in group) for group in groups),
                'units': counts(u.state for group in groups for u in group),
                'diagnostics': dict(Counter(i.code for g in groups for u in g for i in u.issues)),
            }

        return {'stage': 'frontend-only', 'inventory': inventory(self.manifest),
                'erb_subtree': inventory([s for s in self.manifest if s.path.casefold().startswith('erb/')]),
                'reused': self.reused}

    def draft(self, path: str) -> str:
        """Produce an editable copy only for a wholly lowered item. Never patch its source."""
        group = self.files[path]
        if any(u.state != State.GENERATED for u in group):
            raise ValueError('incomplete source')
        aliases = {value: key for key, value in self.profile.aliases}
        simple = {'wait': '等候', 'else': '否则', 'end': '结束'}
        lines = []
        for unit in group:
            lines.append(f'场景 {unit.name}')
            for i, op in enumerate(unit.ops):
                if op.kind == 'text':
                    newline = i + 1 < len(unit.ops) and unit.ops[i + 1].kind == 'newline'
                    lines.append(('说 ' if newline else '接写 ') + str(op.value))
                elif op.kind == 'if-flag':
                    if op.value not in aliases:
                        raise ValueError('missing author alias')
                    lines.append(f'若 {aliases[op.value]}')
                elif op.kind in ('call', 'return'):
                    lines.append(('调用 ' if op.kind == 'call' else '返回 ') + str(op.value))
                elif op.kind != 'newline':
                    lines.append(simple[op.kind])
        text = '\n'.join(lines) + '\n'
        check = lower(text.encode(), author=True, aliases=dict(self.profile.aliases))

        def semantics(units):
            return [(u.name, [(op.kind, op.value) for op in u.ops]) for u in units]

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


def bind(files: dict[str, tuple[Unit, ...]]) -> dict[str, tuple[Unit, ...]]:
    """Link afresh, never cache a resolution. Propagate failures through calls, including cycles."""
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

    for path, group in files.items():
        for slot, unit in enumerate(group):
            if unit.name:
                names[unit.name].append((path, slot))
            if unit.issues:
                pending.append((path, slot))
    for path, group in files.items():
        for slot, unit in enumerate(group):
            loc = (path, slot)
            if unit.name and len(names[unit.name]) > 1:
                fail(loc, Issue('ambiguous', unit.header))
            for op in unit.ops:
                if op.kind == 'call':
                    targets = names.get(op.value, [])
                    if len(targets) != 1:
                        fail(loc, Issue('unresolved-call', op.at))
                    else:
                        callers[targets[0]].append((loc, op.at))
    while pending:
        path, slot = pending.popleft()
        for caller, at in callers.get((path, slot), ()):
            fail(caller, Issue('callee', at, linked[path][slot].state))
    return {path: tuple(group) for path, group in linked.items()}


class Session:
    """One-generation, in-memory cache of source-local lowering only."""

    def __init__(self):
        self._context = None
        self._cache: dict[Source, tuple[Unit, ...]] = {}

    def build(self, root: Path, profile: Profile = Profile(), *, drafts: bool = False) -> Build:
        aliases = dict(profile.aliases)
        if (len(aliases) != len(profile.aliases) or len(set(aliases.values())) != len(aliases)
                or any(not k or k != k.strip() or not k.isprintable() or type(v) is not int
                       or not 0 <= v < 10**9 for k, v in profile.aliases)):
            raise ValueError('invalid alias table')
        if not root.is_dir():
            raise ValueError('directory required')
        # Freeze the full list and read each selected file once, before parsing any unit.
        paths = enumerate_inputs(root, drafts)
        snapshot: dict[Source, bytes | None] = {}
        for path in paths:
            name = path.relative_to(root).as_posix()
            try:
                raw = path.read_bytes()
            except OSError:
                snapshot[Source(name, None, 'unreadable')] = None
                continue
            encoding = 'utf-8-sig' if raw.startswith(BOM_UTF8) else 'utf-8'
            dependency = path.suffix.lower() in ('.csv', '.erh')
            src = Source(name, sha256(raw).hexdigest(), 'opaque' if dependency else encoding)
            snapshot[src] = None if dependency else raw
        dependencies = tuple(s for s in snapshot if s.kind in ('erh', 'csv'))
        context = (COMPILER, IR_VERSION, profile, dependencies)
        previous = self._cache if context == self._context else {}
        fresh = {}
        hits = 0
        for src, data in snapshot.items():
            if src.kind not in ('erb', 'story'):
                continue
            if data is None:
                pos = Span(1, 0, 0)
                units = (Unit('', pos, (), (Issue('read', pos),)),)
            elif src in previous:
                units = previous[src]
                hits += 1
            else:
                units = lower(data, author=src.kind == 'story', aliases=aliases)
            fresh[src] = units
        linked = bind({s.path: units for s, units in fresh.items()})
        if any(s.digest is None for s in dependencies):
            linked = {path: tuple(replace(u, ops=(), issues=u.issues + (Issue('dependency', u.header),))
                                  for u in group) for path, group in linked.items()}
        result = Build(tuple(snapshot), profile, linked, hits)
        self._context, self._cache = context, fresh
        return result


def main() -> int:
    if len(sys.argv) != 2:
        print('usage: python -m tools.n01.batch ROOT')
        return 2
    try:
        report = Session().build(Path(sys.argv[1])).summary()
    except (OSError, ValueError):
        print('inventory unavailable')
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0 if report['inventory']['erb'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
