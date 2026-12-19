"""Build-local evidence for native integer method aliases. Never cache a decision."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import fields, is_dataclass
import re

from .compiler import PRIVATE_RESERVED, SYSTEM, SYSTEM_NUMBER, SYSTEM_VARIABLES, Private, PrivateText, Span, Unit
from .symbols import BUILTINS, HOST_FUNCTIONS, PackageNames, Symbols
from .terms import (BareFirst, BorrowedIntVector, BorrowedTextVector, Builtin, Call, Counted, Fill,
                    FormArgs, FormCall, FormMethod, Index, Literal, Method, NAME, SharedTextSlot, Slot, Store)


def equal_ir(a, b) -> bool:
    # NamedTuples of different IR kinds otherwise compare as plain tuples.
    if type(a) is not type(b):
        return False
    if isinstance(a, Span):
        return True
    if isinstance(a, tuple):
        return len(a) == len(b) and all(equal_ir(x, y) for x, y in zip(a, b))
    if is_dataclass(a):
        return all(equal_ir(getattr(a, f.name), getattr(b, f.name)) for f in fields(a))
    return a == b


# Independently witness physical block boundaries in the effective view. A label
# hidden inside a join or a skip may prevent a proof, never select a winner.
_HEAD = {ext: re.compile(rb'(?m)^(?:\xef\xbb\xbf)?([ \t]*' + marker + rb'[ \t]*)([^\r\n]*)')
         for ext, marker in (('erb', b'@'), ('story', '场景[ \\t]'.encode()))}


def method_candidates(package: PackageNames, symbols: Symbols, sources):
    """Phase 1: return parse-only grants with every (path, start, stop) witness."""
    if package.opaque or not symbols.native or not symbols.headers_known:
        return {}
    forbidden = HOST_FUNCTIONS | BUILTINS | PRIVATE_RESERVED | SYSTEM_VARIABLES | symbols.reserved
    possible = {k for k in package.integer - package.strings
                if package.labels[k] > 1 and not package.declarations[k.upper()]
                and k not in SYSTEM and not SYSTEM_NUMBER.fullmatch(k) and k.upper() not in forbidden}
    if not possible:
        return {}
    folded = Counter(k.upper() for k in package.labels)
    seen = defaultdict(list)
    for path, raw in sources.items():
        if raw is None:
            return {}
        pattern = _HEAD.get(path.rsplit('.', 1)[-1].lower())
        if not pattern:
            continue  # ERH declarations still contribute to package.labels and conflicts.
        heads = list(pattern.finditer(raw))
        for i, head in enumerate(heads):
            name = NAME.match(head[2].decode('utf-8'))
            if (name and (key := name[0].casefold()) in possible and folded[key.upper()] == 1
                    and name[0].upper() not in forbidden and not package.declarations[name[0].upper()]):
                stop = heads[i + 1].start(1) if i + 1 < len(heads) else len(raw)
                seen[key].append((path, head.start(1), stop))
    grants = {}
    for key, sites in seen.items():
        if len(sites) != package.labels[key] or len({p.casefold() for p, _, _ in sites}) != len(sites):
            continue
        # No whitespace, comment, trailing-newline or encoding normalization.
        blocks = {sources[p][start:stop] for p, start, stop in sites}
        if len(blocks) != 1:
            continue
        # Private scalars may be value parameters. Only phase 2 can distinguish
        # them from persistent state; uncertified grants are revoked before bind.
        block, = blocks
        local_ok = True
        for match in re.finditer(r'^[ \t]*(?P<key>#LOCALS?SIZE|局部(?:字符串)?容量)[ \t]+(?P<num>[0-9]+)\b',
                                 block.decode('utf-8'), re.MULTILINE | re.IGNORECASE | re.ASCII):
            if len(match['num']) > 3:
                local_ok = False
                break
            size = int(match['num'])
            if 'SSIZE' in match['key'].upper() or '字符串' in match['key']:
                if size != 1:
                    local_ok = False
                    break
            elif not 1 <= size <= 256:
                local_ok = False
                break
        if not local_ok:
            continue
        grants[key] = tuple(sites)
    return grants


def _eligible(unit: Unit) -> bool:
    if (not unit.method or unit.returns != 'int' or unit.issues or not unit.ops
            or unit.name != unit.source_name.lower() or len(unit.name) != len(unit.source_name)):
        return False
    if unit.local_size in (None, 1) and unit.locals_size in (None, 1) and _stateless_eligible(unit):
        return True
    return _restricted_integer_method(unit)


def _stateless_eligible(unit: Unit) -> bool:
    if any(type(d) not in (Private, PrivateText) or d.dynamic or d.const or d.initial or d.size != 1
           for d in unit.private):
        return False
    # Every private cell must be assigned by value on each method entry.
    private = {d.name: (Slot if type(d) is Private else SharedTextSlot) for d in unit.private}
    bound = set()
    for param in unit.params:
        dest = param.dest
        if (len(dest.indices) != 1 or type(dest.indices[0]) is not int or dest in bound
                or type(param.default) is not (Literal if dest.bank == 'ARGS' or type(dest) is SharedTextSlot else int)):
            return False
        if dest.bank in private and dest.indices == (0,) and type(dest) is private[dest.bank]:
            del private[dest.bank]
        elif type(dest) is not Slot or dest.bank not in ('ARG', 'ARGS'):
            return False
        bound.add(dest)
    # A nominal LOCAL capacity does not prove that its cells are stateless.
    # Reject implicit or bulk access to function-relative storage. Calls and
    # random operands are traversed as data; neither is folded or evaluated.
    def safe(value):
        if isinstance(value, Slot):
            if value.bank in ('ARG', 'ARGS'):
                return value in bound
            return value.bank not in ('LOCAL', 'LOCALS') and safe(value.indices)
        if isinstance(value, Literal):
            return True
        if (isinstance(value, Builtin) and value.name in ('FINDELEMENT', 'SUMARRAY')
                and value.args[0].bank in ('ARG', 'ARGS')):
            return False
        if isinstance(value, str):
            return value not in ('LOCAL', 'LOCALS', 'ARG', 'ARGS')
        if isinstance(value, tuple):
            return all(map(safe, value))
        return not is_dataclass(value) or all(safe(getattr(value, f.name)) for f in fields(value))

    return not private and all(safe(op.value) for op in unit.ops)


def _restricted_integer_method(unit: Unit) -> bool:
    if (unit.locals_size is not None or type(unit.local_size) is not int
            or not 1 <= unit.local_size <= 256 or unit.params or len(unit.private) != 3):
        return False
    if any(type(d) is not Private or d.dynamic or d.const or d.size < 1 for d in unit.private):
        return False
    multi = [d for d in unit.private if d.size > 1]
    singles = [d for d in unit.private if d.size == 1]
    if len(multi) != 1 or len(singles) != 2:
        return False
    read_only, = multi
    if (type(read_only.initial) is not tuple or len(read_only.initial) != read_only.size
            or any(type(v) is not int for v in read_only.initial)):
        return False
    if any(d.initial != () for d in singles):
        return False
    single_names = {d.name for d in singles}
    ops = unit.ops
    if len(ops) < 3:
        return False
    first = ops[0]
    if not (first.kind == 'fill' and type(first.value) is Fill and first.value.bank == 'LOCAL'
            and type(first.value.value) is int and first.value.value == 0):
        return False

    def safe(value, initialized):
        if isinstance(value, (Call, FormCall, FormMethod, FormArgs, BareFirst, BorrowedIntVector, BorrowedTextVector)):
            return False
        if type(value) is Slot:
            if value.bank in ('LOCALS', 'ARG', 'ARGS'):
                return False
            if value.bank in single_names and value.bank not in initialized:
                return False
            return safe(tuple(value.indices), initialized)
        if value is None:
            return True
        if type(value) is int:
            return True
        if type(value) is str:
            return value not in ('LOCALS', 'ARG', 'ARGS')
        if isinstance(value, Literal):
            return True
        if isinstance(value, Builtin):
            return False
        if isinstance(value, Method):
            return type(value) is Method and all(safe(arg, initialized) for arg in value.args)
        if isinstance(value, tuple):
            return all(safe(item, initialized) for item in value)
        if is_dataclass(value):
            return all(safe(getattr(value, f.name), initialized) for f in fields(value))
        return False

    initialized = {read_only.name}
    used = set()
    for op in ops[1:3]:
        if (op.kind != 'store' or type(op.value) is not Store or op.value.operator != '='
                or type(op.value.dest) is not Slot):
            return False
        dest = op.value.dest
        if dest.bank not in single_names or dest.indices != (0,) or dest.bank in used:
            return False
        if not safe(op.value.value, initialized):
            return False
        used.add(dest.bank)
        initialized.add(dest.bank)
    if used != single_names:
        return False
    allowed = {'store', 'if', 'elseif', 'else', 'end', 'for', 'next', 'while', 'loop',
               'continue', 'break', 'select', 'case', 'default', 'end-select', 'return-method'}
    for op in ops[3:]:
        if op.kind not in allowed:
            return False
        if op.kind == 'for' and (type(op.value) is not Counted or op.value.counter != Slot('COUNT', (0,))):
            return False
        if op.kind == 'store':
            store = op.value
            if type(store) is not Store or type(store.dest) is not Slot:
                return False
            dest = store.dest
            if dest.bank in single_names:
                if dest.indices != (0,) or store.operator not in ('=', '+='):
                    return False
            elif dest.bank == 'LOCAL':
                if store.operator != '=' or len(dest.indices) != 1:
                    return False
                index = dest.indices[0]
                if not (type(index) is Index and type(index.value) is Slot
                        and index.value.bank in single_names and index.value.indices == (0,)):
                    return False
                if index.value.bank not in initialized:
                    return False
            else:
                return False
            if not safe(store.value, initialized):
                return False
        elif not safe(op.value, initialized):
            return False
    return True


def certify_methods(grants, files, sources):
    """Phase 2: correlate every Unit, including errors, with its original block."""
    if not grants:
        return {}
    found = defaultdict(list)
    for path, group in files.items():
        for i, unit in enumerate(group):
            if unit.name in grants:
                stop = group[i + 1].header.start if i + 1 < len(group) else len(sources[path])
                found[unit.name].append((path, i, unit.header.start, stop))
    groups = {}
    for key, sites in found.items():
        if tuple((p, start, stop) for p, _, start, stop in sites) != grants[key]:
            continue
        peers = [files[p][i] for p, i, _, _ in sites]
        if len(peers) > 1 and _eligible(peers[0]) and all(equal_ir(peers[0], other) for other in peers[1:]):
            groups[key] = tuple((p, i) for p, i, _, _ in sites)
    return groups
