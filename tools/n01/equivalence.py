"""Build-local evidence for native integer method aliases. Never cache a decision."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import fields, is_dataclass
import re

from .compiler import PRIVATE_RESERVED, SYSTEM, SYSTEM_NUMBER, SYSTEM_VARIABLES, Private, PrivateText, Span, Unit
from .symbols import BUILTINS, HOST_FUNCTIONS, PackageNames, Symbols
from .terms import Builtin, Literal, NAME, SharedTextSlot, Slot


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
        if re.search(r'^[ \t]*(?:#LOCALS?SIZE|局部(?:字符串)?容量)[ \t]+(?!1\b)[0-9]',
                     block.decode('utf-8'), re.MULTILINE | re.IGNORECASE | re.ASCII):
            continue
        grants[key] = tuple(sites)
    return grants


def _eligible(unit: Unit) -> bool:
    if (not unit.method or unit.returns != 'int' or unit.issues or not unit.ops
            or unit.local_size not in (None, 1) or unit.locals_size not in (None, 1)
            or unit.name != unit.source_name.lower() or len(unit.name) != len(unit.source_name)
            or any(type(d) not in (Private, PrivateText) or d.dynamic or d.const or d.initial or d.size != 1
                   for d in unit.private)):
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
