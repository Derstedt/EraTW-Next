"""Compile one closed source tree to the internal N01 native wire format."""
from __future__ import annotations

import argparse
from dataclasses import asdict, fields, is_dataclass
import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

from .batch import Profile, Session
from .compiler import SYSTEM_VARIABLES, Span
from .terms import Call, Method


def _encode(value, targets: dict[str, int]):
    if isinstance(value, Span):
        return list(value)
    if is_dataclass(value):
        members = (f.name for f in fields(value))
    elif hasattr(value, '_fields'):
        members = value._fields
    elif isinstance(value, tuple):
        return [_encode(v, targets) for v in value]
    elif value is None or type(value) in (str, int, bool):
        return value
    else:
        raise ValueError('unsupported IR operand')
    result = {'type': type(value).__name__}
    for key in members:
        result[key] = _encode(getattr(value, key), targets)
    if isinstance(value, (Call, Method)):
        # Session.bind already checked dispatch, spelling, arity and uniqueness.
        result['target'] = targets[value.name]
    return result


def compile_pack(root: Path, *, drafts: bool = False, profile: Profile = Profile()) -> bytes:
    build = Session().build(root, profile, drafts=drafts, native=True)
    # Native builds already enforce printable, unique paths. Only direct CSV
    # children can be resolved by the runtime; never flatten nested tables.
    for source in build.manifest:
        if source.kind == 'csv' and source.path.rpartition('/')[0].upper() != 'CSV':
            raise ValueError(f'{source.path}:1: expected CSV/<table>.csv')
    # Preflight declarations in every unit, not just the entry point or reachable calls.
    for key, definition in build.symbols.macros.items():
        if key in SYSTEM_VARIABLES:
            raise ValueError(f'{definition.path}:{definition.line}: system variable macro')
    ordered = []
    targets = {}
    for index, source in enumerate(build.manifest):
        for unit in build.files.get(source.path, ()):
            if unit.issues:
                issue = unit.issues[0]
                raise ValueError(f'{source.path}:{issue.at.line}: {issue.code}')
            if unit.name in ('system_title', 'system_loadend') and unit.params:
                raise ValueError(f'{source.path}:{unit.header.line}: system entry cannot take arguments')
            if unit.name != unit.source_name.casefold() or unit.name in targets:
                raise ValueError(f'{source.path}:{unit.header.line}: ambiguous label')
            for decl in unit.private:
                if decl.name.upper() in SYSTEM_VARIABLES or decl.name.casefold().upper() in SYSTEM_VARIABLES:
                    raise ValueError(f'{source.path}:{decl.at.line}: system variable collision')
            targets[unit.name] = len(ordered)
            ordered.append((index, unit))
    if 'system_title' not in targets:
        raise ValueError('one SYSTEM_TITLE is required for a native pack')
    units = []
    for index, unit in ordered:
        ops = [dict(kind=op.kind, value=_encode(op.value, targets), at=list(op.at),
                    exact_target=op.exact_target) for op in unit.ops]
        units.append(dict(source=index, name=unit.source_name, header=list(unit.header),
                          params=_encode(unit.params, targets), private=_encode(unit.private, targets),
                          method=_encode(unit.method, targets), ops=ops))
    packet = dict(format='n01-native-1', compiler=build.compiler, ir=build.ir_version,
                  sources=[asdict(s) for s in build.manifest], units=units)
    return json.dumps(packet, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def _publish(output: Path, data: bytes) -> None:
    # Publish only a closed, complete file. Atomic no-clobber, even if another
    # writer wins the name during compilation. Never remove a previous result.
    out = NamedTemporaryFile(dir=output.parent, delete=False)
    temp = Path(out.name)
    try:
        with out:
            out.write(data)
        os.link(temp, output)
    finally:
        temp.unlink()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--drafts', action='store_true')
    args = parser.parse_args()
    try:
        if args.output.suffix.lower() in ('.story', '.erb', '.erh', '.csv', '.sav'):
            raise ValueError('output must not be a source or save file')
        _publish(args.output, compile_pack(args.root, drafts=args.drafts))
    except (ValueError, OSError, RecursionError) as exc:
        print(f'N01: pack failed: {exc}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
