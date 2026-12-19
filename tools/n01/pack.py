"""Compile one closed source tree to the internal N01 native wire format."""
from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import asdict, dataclass, fields, is_dataclass, replace
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

from .batch import Build, Profile, Session, same_body
from .equivalence import equal_ir
from .compiler import COMPILER, IR_VERSION, SYSTEM_VARIABLES, BitWrite, Inclusive, PrivateMatrix, PrivateRef, Span
from .review import input_id
from .expression_rules import FOLD_MAX, FOLD_MIN, FOLD_OPERATORS, GUARD_MAX, LeftFold
from .terms import BorrowedTextVector, Call, Expr, FormCall, FormMethod, Method, Slot, is_text


def _fold_spine(tree):
    # Only flatten consecutive left children. A grouped right operand keeps
    # its own type, evaluation order and short-circuit boundary.
    if type(tree) is not Expr or tree.op not in FOLD_OPERATORS:
        return tree
    args = []
    node = tree
    while type(node) is Expr and node.op == tree.op and len(node.args) == 2:
        node, right = node.args
        args.append(right)
    args.append(node)
    limit = FOLD_MAX if tree.op == '+' else GUARD_MAX
    if not FOLD_MIN <= len(args) <= limit or any(map(is_text, args)):
        return tree
    return LeftFold(tree.op, tuple(reversed(args)))


def _encode(value, targets: dict[str, tuple[int, str]], location: str, depth: int = 3):
    # JsonDocument.Parse counts open objects and arrays, not tokens or IR nodes.
    # Unit fields start inside packet / units[] / unit; operations add ops[] / op.
    if value is None or type(value) in (str, int, bool):
        return value
    if depth >= 64:
        raise ValueError(f'{location}: JSON depth exceeds 64')
    if isinstance(value, Span):
        return list(value)
    # Only literal bounds are comparable here. The host evaluates live bounds at CASE.
    if (isinstance(value, Inclusive) and type(value.low) is type(value.high) is int
            and value.low > value.high):
        raise ValueError(f'{location}: reversed CASE bounds')
    if isinstance(value, BitWrite) and not 1 <= len(value.bits) <= 64:
        raise ValueError(f'{location}: expected 1 to 64 bit positions')
    if isinstance(value, (Call, FormCall, FormMethod, Method)) and any(a is None for a in value.args):
        raise ValueError(f'{location}: unbound argument')
    if is_dataclass(value):
        members = (f.name for f in fields(value))
    elif hasattr(value, '_fields'):
        members = value._fields
    elif isinstance(value, tuple):
        return [_encode(v, targets, location, depth + 1) for v in value]
    else:
        raise ValueError(f'{location}: unsupported IR operand')
    result = {'type': 'Slot' if isinstance(value, Slot) else type(value).__name__}
    for key in members:
        result[key] = _encode(getattr(value, key), targets, location, depth + 1)
    if isinstance(value, PrivateRef) and value.rank == 1:
        del result['rank']  # Preserve the original rank-one wire format.
    if isinstance(value, (Call, Method)):
        # N01Instructions.Bind compares the bound name to the declaration's
        # invariant lowercase. Reject expansions and folds unlike simple casing.
        index, spelling = targets[value.name]
        if len(spelling) != len(value.name) or any(c.lower() != k for c, k in zip(spelling, value.name)):
            raise ValueError(f'{location}: incompatible native call spelling')
        result['target'] = index
    return result


def compile_pack(root: Path, *, drafts: bool = False, profile: Profile = Profile(),
                 method_source: str | tuple[str, ...] | None = None) -> bytes:
    build = Session().build(root, profile, drafts=drafts, native=True, method_source=method_source)
    return _pack(build)


@dataclass(frozen=True)
class PackReceipt:
    """Author-side evidence only. Not a signature, a selection grant or a wire field."""
    input_id: str
    variants: str
    compiler: str
    ir: int
    pack_sha256: str

    def matches(self, data: bytes, *, expected_input: str, expected_variants: str) -> bool:
        """Check trusted, independently pinned identities against the exact delivered bytes."""
        return (self.input_id == expected_input and self.variants == expected_variants
                and self.compiler == COMPILER and self.ir == IR_VERSION
                and self.pack_sha256 == sha256(data).hexdigest())


def compile_pack_with_receipt(root: Path, *, method_source: str | tuple[str, ...] | None = None
                              ) -> tuple[bytes, PackReceipt]:
    """Compile an explicitly selected native ERB view once. Never consume a previous receipt."""
    if method_source is None:
        raise ValueError('explicit method source required for a selection receipt')
    profile = Profile.native_rules()
    build = Session().build(root, profile, native=True, method_source=method_source)
    data = _pack(build)
    return data, PackReceipt(input_id(build.manifest), build.profile.variants, build.compiler,
                             build.ir_version, sha256(data).hexdigest())


def _pack(build: Build) -> bytes:
    profile = build.profile
    build.check_inert()
    # Native builds already enforce printable, unique paths. Only direct CSV
    # children can be resolved by the runtime; never flatten nested tables.
    for source in build.manifest:
        if source.kind == 'csv' and source.path.rpartition('/')[0].upper() != 'CSV':
            raise ValueError(f'{source.path}:1: expected CSV/<table>.csv')
    # Preflight declarations in every unit, not just the entry point or reachable calls.
    for key, definition in build.symbols.macros.items():
        if key in SYSTEM_VARIABLES:
            raise ValueError(f'{definition.path}:{definition.line}: system variable macro')
    cells = 0
    for count, shared in enumerate(build.symbols.shared.values(), 1):
        cells += shared.cells
        if count > 100_000 or cells > 8_000_000:
            path = build.manifest[shared.source].path
            raise ValueError(f'{path}:{shared.line}: shared limits')
    ordered = []
    targets = {}
    origins = {}
    placeholders = {}
    ordered_winners = {}
    if build.ordered_labels:
        if profile.load_order == 'unknown':
            raise ValueError('missing load-order policy')
        engine_rank = {path: position for position, path in enumerate(build.engine_order)}
        locations = defaultdict(list)
        for path, group in build.files.items():
            for slot, unit in enumerate(group):
                if unit.name in build.ordered_labels:
                    locations[unit.name].append((path, slot))
        for key, sites in locations.items():
            if len(sites) > 1 and all(path in engine_rank for path, _ in sites):
                ordered_winners[key] = min(sites, key=lambda loc: (
                    engine_rank[loc[0]], build.files[loc[0]][loc[1]].header.line, loc[1]))
    if set(ordered_winners) != build.ordered_labels:
        raise ValueError('incomplete ordered labels')
    inactive = build.inactive_paths
    for index, source in enumerate(build.manifest):
        if source.path in build.inert or source.path in inactive:
            continue  # Still present in sources, never a callable unit or origin.
        for slot, unit in enumerate(build.files.get(source.path, ())):
            if unit.issues:
                issue = unit.issues[0]
                raise ValueError(f'{source.path}:{issue.at.line}: {issue.code}')
            if unit.name in ('system_title', 'system_loadend') and unit.params:
                raise ValueError(f'{source.path}:{unit.header.line}: system entry cannot take arguments')
            if unit.name != unit.source_name.casefold():
                raise ValueError(f'{source.path}:{unit.header.line}: ambiguous label')
            ranked = unit.name in ordered_winners
            if ranked and (unit.method and (unit.returns != 'str' or any(p.default is None for p in unit.params))
                           or unit.ops[0].kind == 'placeholder'):
                raise ValueError(f'{source.path}:{unit.header.line}: invalid ordered label')
            if unit.ops[0].kind == 'placeholder':
                if not profile.adapted or unit.name in placeholders:
                    raise ValueError(f'{source.path}:{unit.header.line}: invalid placeholder')
                placeholders[unit.name] = [dict(source=index, header=list(unit.header))]
                continue
            group = build.method_groups.get(unit.name)
            if group:
                pos = 1 + len(origins[unit.name]) if unit.name in targets else 0
                if not profile.adapted or not unit.method or pos >= len(group) or group[pos] != (source.path, slot):
                    raise ValueError(f'{source.path}:{unit.header.line}: invalid method group')
            if unit.name in targets and not ranked:
                primary = ordered[targets[unit.name][0]][1]
                # Compare again after argument completion. Origins are metadata,
                # not additional executions, frame allocations or label entries.
                if not profile.adapted or not (equal_ir(primary, unit) if group else same_body(primary, unit)):
                    raise ValueError(f'{source.path}:{unit.header.line}: ambiguous label')
                origin = dict(source=index, header=list(unit.header), ops=[list(op.at) for op in unit.ops])
                if group:
                    origin.update(method=list(unit.method), private=[list(d.at) for d in unit.private])
                elif unit.private:
                    # same_body above rechecks private lifetimes after argument completion.
                    origin['private'] = [list(d.at) for d in unit.private]
                origins[unit.name].append(origin)
                continue
            origins[unit.name] = []
            cells += (unit.local_size or 0) + (unit.locals_size or 0)
            if cells > 8_000_000:
                raise ValueError(f'{source.path}:{unit.header.line}: local limits')
            for decl in unit.private:
                # A reference borrows the caller's array; its storage was counted there.
                if not isinstance(decl, PrivateRef):
                    cells += decl.size * decl.second if isinstance(decl, PrivateMatrix) else decl.size
                if cells > 8_000_000:
                    raise ValueError(f'{source.path}:{decl.at.line}: private limits')
                if decl.name.upper() in SYSTEM_VARIABLES or decl.name.casefold().upper() in SYSTEM_VARIABLES:
                    raise ValueError(f'{source.path}:{decl.at.line}: system variable collision')
            if not ranked or ordered_winners[unit.name] == (source.path, slot):
                targets[unit.name] = (len(ordered), unit.source_name)
            ordered.append((index, unit))
    if any(len(origins.get(k, ())) + 1 != len(g) for k, g in build.method_groups.items()):
        raise ValueError('incomplete method origins')
    if 'system_title' not in targets:
        raise ValueError('one SYSTEM_TITLE is required for a native pack')
    units = []
    for index, unit in ordered:
        path = build.manifest[index].path
        header = f'{path}:{unit.header.line}'
        ops = []
        for op in unit.ops:
            where = f'{path}:{op.at.line}'
            exact = op.exact_target
            if (build.engine_order and type(op.value) is Call
                    and (op.kind in ('trycall', 'tryjump') or op.kind == 'call' and not op.value.args)
                    and op.value.name not in targets):
                exact = exact or op.value.name
                if exact.lower() != op.value.name or any(a is None for a in op.value.args):
                    raise ValueError(f'{where}: invalid missing call')
                value = dict(type='Call', name=op.value.name, target=None,
                             args=_encode(op.value.args, targets, where, depth=6))
            elif (build.engine_order and op.kind == 'call-form-args'
                  and (len(op.value.form.fragments) == 1 or len(op.value.form.fragments) == 2
                       and op.value.form.fragments[1] == Slot('ARGS', (0,)))):
                if op.routes is None or any(steps != () for _, steps in op.routes):
                    raise ValueError(f'{where}: unbound callback')
                value = _encode(op.value, targets, where, depth=5)
                if op.routes:
                    value['targets'] = [targets[name][0] for name, _ in op.routes]
                elif len(op.value.form.fragments) == 1 and len(op.value.args) == 1:
                    value['lookup'] = 'indexed-text'
                else:
                    raise ValueError(f'{where}: unbound callback')
            elif (build.engine_order and op.kind in ('call-form-args', 'call-compound-args', 'try-form-args', 'try-catch-form-args')
                  and (op.kind == 'call-compound-args' and len(op.value.args) == 2
                       or (any(type(a) is BorrowedTextVector for a in op.value.args)
                           and not any(steps and 'borrow' in steps for _, steps in op.routes or ())))):
                if (not op.routes or any(steps != () for _, steps in op.routes)
                        or not all(type(a) is BorrowedTextVector for a in op.value.args)):
                    raise ValueError(f'{where}: unbound reference targets')
                value = _encode(op.value, targets, where, depth=5)
                value['targets'] = [targets[name][0] for name, _ in op.routes]
            elif build.engine_order and op.kind in ('try-form', 'try-form-args', 'try-catch-form', 'try-catch-form-args',
                                                    'try-catch-jump-form', 'try-catch-jump-form-args'):
                if op.routes is None:
                    raise ValueError(f'{where}: unbound TRY routes')
                form = op.value if isinstance(op.value, FormCall) else FormCall(op.value, ())
                value = _encode(form, targets, where, depth=5)
                value['routes'] = [dict(target=targets[name][0], steps=steps) for name, steps in op.routes]
            else:
                operand = op.value
                if build.engine_order:
                    if op.kind in ('if', 'elseif'):
                        operand = _fold_spine(operand)
                    elif op.kind == 'store' and operand.operator == '=':
                        operand = operand._replace(value=_fold_spine(operand.value))
                value = _encode(operand, targets, where, depth=5)
            kind = 'trycall' if op.kind == 'try-original-name' else op.kind
            if kind in ('trycall', 'tryjump') and op.value.name in targets:
                exact = targets[op.value.name][1]
            ops.append(dict(kind=kind, value=value, at=list(op.at), exact_target=exact))
        units.append(dict(source=index, name=unit.source_name, header=list(unit.header),
                          localSize=unit.local_size, localsSize=unit.locals_size,
                          params=_encode(unit.params, targets, header), private=_encode(unit.private, targets, header),
                          method=_encode(unit.method, targets, header), returns=unit.returns,
                          origins=origins[unit.name],
                          placeholders=placeholders.get(unit.name, []), ops=ops))
    packet = dict(format='n01-native-1', compiler=build.compiler, ir=build.ir_version,
                  sources=[asdict(s) for s in build.manifest], units=units,
                  shared=[d.wire() for d in build.symbols.shared.values()])
    if profile.load_order != 'unknown':
        if not build.engine_order:
            raise ValueError('missing engine order')
        scripts = {source.path for source in build.manifest if source.kind in ('erb', 'story')}
        if (len(build.engine_order) != len(set(build.engine_order))
                or set(build.engine_order) != scripts):
            raise ValueError('invalid engine order')
        by_path = {source.path: index for index, source in enumerate(build.manifest)}
        try:
            files = [by_path[path] for path in build.engine_order]
        except KeyError:
            raise ValueError('invalid engine order') from None
        packet['engineOrder'] = {'sorted': profile.load_order == 'emuera-sorted-v1', 'files': files}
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
    parser.add_argument('--native-rules', action='store_true')
    parser.add_argument('--method-source', action='append', help='One exact relative ERB path per independent method pair (native import only)')
    args = parser.parse_args()
    try:
        method_source = tuple(args.method_source) if args.method_source else None
        if args.output.suffix.lower() in ('.story', '.erb', '.erh', '.csv', '.sav'):
            raise ValueError('output must not be a source or save file')
        profile = Profile.native_rules() if args.native_rules else Profile()
        data = compile_pack(args.root, drafts=args.drafts, profile=profile, method_source=method_source)
        _publish(args.output, data)
    except (ValueError, OSError, RecursionError) as exc:
        message = 'invalid method selection or package' if args.method_source else str(exc)
        print(f'N01: pack failed: {message}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
