"""Explicit author-side selection of a single pair of ERB method sources."""
from __future__ import annotations

from codecs import BOM_UTF8
from collections import defaultdict
from dataclasses import dataclass
import re

from .compiler import PRIVATE_RESERVED, SYSTEM, SYSTEM_NUMBER, SYSTEM_VARIABLES, lower
from .symbols import HOST_FUNCTIONS, PackageNames, Symbols, builtin_conflicts
from .terms import NAME, strip_comment


@dataclass(frozen=True)
class _Block:
    name: str
    line: int
    start: int
    stop: int


def _blocks(path: str, raw: bytes) -> dict[str, _Block]:
    """Only cut at unconditional physical headers. Never consume a joined or skipped label."""
    offset = len(BOM_UTF8) if raw.startswith(BOM_UTF8) else 0
    headers = []
    seen = set()
    for row, physical in enumerate(raw.decode('utf-8-sig').split('\n'), 1):
        line = physical.removesuffix('\r').lstrip(' \t')
        if ('\r' in line or '\x00' in line or '\ufeff' in line or '[[' in line
                or ';!;' in line or ';#;' in line or line.lstrip().startswith(('[', '{', '}'))
                or (line != line.lstrip() and line.lstrip().startswith(('@', '#')))):
            raise ValueError(f'{path}:{row}: uncertain variant boundary')
        if line.startswith('@'):
            label = strip_comment(line[1:]).strip(' \t')
            match = NAME.match(label)
            if not match or (match.end() < len(label) and not label[match.end():].lstrip(' \t').startswith(('(', ','))):
                raise ValueError(f'{path}:{row}: uncertain variant header')
            name = match[0]
            key = name.casefold().upper()
            if key in seen:
                raise ValueError(f'{path}:{row}: repeated variant declaration')
            seen.add(key)
            headers.append((name, row, offset))
        offset += len(physical.encode('utf-8')) + 1
    ends = [start for _, _, start in headers[1:]] + [len(raw)]
    return {name.casefold().upper(): _Block(name, row, start, end)
            for (name, row, start), end in zip(headers, ends)}


def _signature(path: str, raw: bytes, block: _Block):
    # Bind just the declaration prefix through the native front end. The body
    # needs the complete package environment and is checked by the normal linker.
    name = block.name.casefold()
    error = f'{path}:{block.line}: expected an unambiguous user method'
    if (name in SYSTEM or SYSTEM_NUMBER.fullmatch(name) or name.upper() in _RESERVED
            or block.name.upper() in _RESERVED or name != block.name.lower()
            or len(name) != len(block.name) or len(name) > 512
            or any(ord(c) > 0xffff or not (c.isalpha() or c.isdecimal() or c == '_') for c in block.name)):
        raise ValueError(error)
    lines = raw[block.start:block.stop].split(b'\n')
    end = len(lines)
    text = False
    for i, part in enumerate(lines[1:], 1):
        code = part.strip(b' \t\r')
        if not code or code.startswith(b';'):
            continue
        if not code.startswith(b'#'):
            end = min(end, i)
        elif i >= end:
            raise ValueError(error)  # late declaration, even in the inactive body
        elif code.partition(b';')[0].rstrip(b' \t').upper() == b'#FUNCTIONS':
            text = True
    symbols = Symbols(native=True, methods=(name,), text_methods=frozenset({name} if text else ()))
    units = lower(b'\n'.join(lines[:end]), author=False, aliases={}, symbols=symbols)
    if len(units) != 1 or units[0].issues or not units[0].method or units[0].source_name != block.name:
        raise ValueError(error)
    return units[0].returns, units[0].params


_RESERVED = HOST_FUNCTIONS | PRIVATE_RESERVED | SYSTEM_VARIABLES


def method_path_key(path: str) -> str:
    """Collision key only. Never rewrite the manifest or the selected path."""
    # The host permits internal ideographic spaces. Reject leading/trailing
    # ones and even aliases differing solely by ASCII vs ideographic spaces.
    key = path.replace('\u3000', ' ').casefold()
    if (not path.lower().endswith('.erb') or not key.isprintable() or ':' in path or '\\' in path
            or any(not part or part.startswith('\u3000') or part.endswith((' ', '.', '\u3000'))
                   for part in path.split('/'))):
        raise ValueError('invalid ERB path')
    return key


def select_methods(inputs: dict[str, bytes], selected: str) -> dict[str, bytes]:
    """Mask only the other source's conflicting methods, preserving byte coordinates."""
    if not isinstance(selected, str) or selected not in inputs:
        raise ValueError('expected an exact method source path')
    owners = defaultdict(list)
    declarations = set()
    paths = set()
    for path, raw in inputs.items():
        path_key = method_path_key(path)
        if path_key in paths:
            raise ValueError('ambiguous ERB path')
        paths.add(path_key)
        # Count possible declarations even inside disabled regions: they cannot
        # be used to establish the uniqueness of an explicit selection.
        package = PackageNames()
        builtin_conflicts(raw, package)
        if package.opaque:
            raise ValueError(f'{path}:1: uncertain variant declarations')
        declarations.update(package.declarations)
        for key, count in package.labels.items():
            owners[key.upper()].extend([path] * min(count, 2))

    active = _blocks(selected, inputs[selected])
    peers = set()
    for key in active:
        paths_for_name = owners[key]
        if paths_for_name.count(selected) != 1 or len(paths_for_name) > 2:
            raise ValueError('ambiguous method source group')
        peers.update(path for path in paths_for_name if path != selected)
    if len(peers) != 1:
        raise ValueError('expected one matching method source group')
    peer, = peers
    inactive = _blocks(peer, inputs[peer])
    shared = active.keys() & inactive.keys()
    if not shared or not shared.isdisjoint(declarations):
        raise ValueError('missing or shadowed method pair')
    for path, blocks in ((selected, active), (peer, inactive)):
        indexed = {key for key, group in owners.items() if path in group}
        if indexed != blocks.keys() or any(len(owners[key]) != 1 for key in indexed - shared):
            raise ValueError('ambiguous or overlapping method source groups')
    masked = bytearray(inputs[peer])
    for key, right in inactive.items():
        if key not in shared:
            continue
        left = active[key]
        if (left.name != right.name or _signature(selected, inputs[selected], left)
                != _signature(peer, inputs[peer], right)):
            raise ValueError(f'{peer}:{right.line}: incompatible method variants')
        masked[right.start:right.stop] = re.sub(rb'[^\r\n]', b' ', inputs[peer][right.start:right.stop])
    return {**inputs, peer: bytes(masked)}
