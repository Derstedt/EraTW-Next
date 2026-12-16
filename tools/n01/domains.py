"""Build-local upper bounds for suffix dispatch. Never change a runtime operand."""
from __future__ import annotations

from collections import Counter
import re

from .compiler import SYSTEM, SYSTEM_NUMBER, Private, PrivateMatrix, PrivateText, Unit
from .dispatch import may_name, normal_text_outputs, rejected_literal_entries
from .equivalence import equal_ir
from .gates import gate_targets
from .numeric import dispatch_query, project_numeric, registration_gate
from .symbols import PackageNames
from .terms import (Builtin, Call, Expr, Format, Index, Invalid, Literal, Method, SharedTextSlot, Slot, Store,
                    TextMethod, TextStore, calls, stable_index)


def _parameter(unit: Unit, slot) -> int | None:
    # An owned, by-value scalar. Do not infer a value from a static initializer.
    if not isinstance(slot, Slot) or len(slot.indices) != 1 or type(slot.indices[0]) is not int:
        return None
    matches = [i for i, p in enumerate(unit.params) if type(p.dest) is type(slot) and p.dest == slot]
    if len(matches) != 1 or not isinstance(unit.params[matches[0]].default, Literal):
        return None
    if type(slot) is Slot and slot.bank == 'ARGS':
        return matches[0]
    if (isinstance(slot, SharedTextSlot) and slot.indices == (0,)
            and any(isinstance(d, PrivateText) and d.name == slot.bank and d.size == 1
                    and not d.const and not d.initial for d in unit.private)):
        return matches[0]
    return None


def _private_write(unit: Unit, store: Store | TextStore) -> bool:
    # Only a disjoint, owned vector is scratch storage. Check the whole index
    # and RHS, including non-literal format fragments, without evaluating them.
    dest = store.dest
    key = dest.bank.casefold().upper()
    if (len(dest.indices) != 1 or not stable_index(dest)
            or any(p.dest.bank.casefold().upper() == key for p in unit.params)):
        return False
    owned = [d for d in unit.private if d.name.casefold().upper() == key]
    text = isinstance(store, TextStore)
    if (len(owned) != 1 or owned[0].name != dest.bank or type(owned[0]) is not (PrivateText if text else Private)
            or owned[0].const or type(dest) is not (SharedTextSlot if text else Slot)):
        return False
    values = store.value.fragments if isinstance(store.value, Format) else (store.value,)
    return all(isinstance(v, str) or stable_index(v) for v in values)


def _sites(unit: Unit):
    """One straight-line dispatch, or at most one dispatch per literal SELECT arm."""
    if (unit.issues or not unit.method or unit.returns != 'int' or unit.name in SYSTEM
            or SYSTEM_NUMBER.fullmatch(unit.name) or any(p.default is None for p in unit.params)):
        return None
    selector = None
    if unit.ops[0].kind == 'select':
        selector = _parameter(unit, unit.ops[0].value)
        if selector is None:
            return None
    cases = None
    seen = set()
    sites = {}
    used = closed = False
    for i, op in enumerate(unit.ops):
        if not i and selector is not None:
            continue
        if op.kind in ('case', 'default'):
            if selector is None or closed:
                return None
            used = False
            if op.kind == 'case':
                if not all(isinstance(v, Literal) for v in op.value):
                    return None
                cases = frozenset(v.text for v in op.value)
                seen.update(cases)
            else:
                cases = None
        elif op.kind == 'end-select':
            closed = True
        elif op.kind == 'call-form-method':
            parts = op.value.form.fragments
            if (used or closed or len(parts) != 2 or not isinstance(parts[1], str) or not parts[1]
                    or not all(map(stable_index, op.value.args))):
                return None
            prefix = _parameter(unit, parts[0])
            if prefix is None:
                return None
            sites[i] = (prefix, parts[1], cases)
            used = True
        elif op.kind in ('store', 'text-store', 'string-store', 'append-text'):
            if not _private_write(unit, op.value):
                return None
        elif op.kind == 'return-method' and type(op.value) is Method:
            # A final arm's terminal call cannot precede another dispatch read.
            # It remains a real call with normal linking and runtime effects.
            if (not used or closed or selector is None or i + 1 >= len(unit.ops)
                    or unit.ops[i + 1].kind != 'end-select'):
                return None
        elif op.kind in ('return-method', 'throw', 'if', 'if-flag', 'elseif', 'else', 'end'):
            if any(calls(op.value)):
                return None
        elif op.kind == 'split-text':
            # SPLIT writes a separate buffer; its count destination is numeric.
            if any(p.dest.bank == op.value.dest for p in unit.params) or any(calls(op.value)):
                return None
        else:
            # No loops, transfers, aliasing stores or user calls before a name read.
            return None
    if not sites or (selector is not None and not closed):
        return None
    return selector, seen, sites


def _complete(sources, key, expected):
    """Independently account for each possible reference, including rejected bodies.

    Only whole ordinary comments are discarded. Extra mentions, even in disabled
    text, cost coverage rather than being mistaken for proof of absence.
    """
    actual = Counter()
    token = re.compile(r'(?<!\w)' + re.escape(key) + r'(?!\w)')
    for path, raw in sources.items():
        if raw is None:
            return False
        try:
            text = raw.decode('utf-8-sig').casefold()
        except UnicodeDecodeError:
            return False
        dynamic = '插值执行方法' if path.lower().endswith('.story') else 'callformf'
        if key not in text and dynamic not in text:
            continue
        joined = False
        for line, row in enumerate(text.split('\n'), 1):
            # Inside a joined PRINTFORML, a leading semicolon is literal text
            # and may be followed by an executable interpolation on that line.
            if row.strip(' \t\r') in ('{', '}'):
                joined = '{' in row
                continue
            if key not in row and dynamic not in row:
                continue
            if '\r' in row.removesuffix('\r') or '\x00' in row:
                return False
            row = row.lstrip(' \t')
            if not joined and row.startswith(';') and not row.startswith((';#;', ';!;')):
                continue
            if dynamic in row:
                actual[path, line, 'dynamic'] += row.count(dynamic)
            if key in row:
                for _ in token.finditer(row):
                    actual[path, line, 'direct'] += 1
    # A line number alone cannot pair two occurrences with two argument trees.
    # Never let one direct/embedded or recovered entry cover another at that site.
    return (actual == expected and all(n == 1 for n in actual.values())
            and len({(path, line) for path, line, _ in actual}) == len(actual))


def _project_rejected(files, sources, target, shape, inventory, entries):
    selector, _, sites = shape
    prefixes = {p for p, _, _ in sites.values()}
    if selector is None or len(prefixes) != 1 or selector in prefixes:
        return True  # No projection: _complete must still account for every hit.
    prefix, = prefixes
    arity = len(target.params)
    for path, group in files.items():
        if not path.lower().endswith('.erb'):
            continue
        raw = sources[path]
        if raw is None:
            return False
        for j, unit in enumerate(group):
            if not unit.issues:
                continue
            following = group[j + 1] if j + 1 < len(group) else None
            stop = following.header.start if following else len(raw)
            recovered = rejected_literal_entries(raw, unit, stop, target.name, selector, prefix, arity)
            if recovered is None:
                return False
            for line, call in recovered:
                if (line <= unit.header.line or (following and line >= following.header.line)
                        or type(call) is not Method or call.name != target.name or len(call.args) != arity
                        or not isinstance(call.args[selector], Literal) or not isinstance(call.args[prefix], Literal)):
                    return False
                inventory[path, line, 'direct'] += 1
                entries.append((unit, None, call))  # evidence only, never a linked operation
    return True


def _targets(unit, index, call, value, suffix, units, package):
    if isinstance(value, Literal):
        return frozenset((value.text + suffix,))
    if isinstance(value, TextMethod):
        mapper = units.get(value.name)
        if mapper is not None and len(value.args) == 1 and value.args[0] is not None:
            outputs = normal_text_outputs(mapper)
            if outputs is not None:
                return frozenset(v + suffix for v in outputs)
    # A successful gate constrains only the direct call it guards, not an
    # arbitrary child expression sharing that operation or source position.
    if (isinstance(value, Slot) and index is not None and unit.ops[index].kind == 'call-method'
            and unit.ops[index].value is call):
        return gate_targets(unit, index, value, units, package, suffix)
    return None


def _prove(target, shape, entries, dynamic, units, package):
    selector, seen, sites = shape
    # Keep the selector and its prefix correlated. A method outside this group
    # may supply a normal return bound, but is never replaced or evaluated here.
    domains = {i: set() for i in sites}
    protected = {target.name: target.source_name}
    wrappers = set()
    for caller, index, call in entries:
        if caller is target or units.get(caller.name) is not caller or type(call) is not Method:
            return {}
        wrappers.add(caller.name)
        if index is None:
            # Only the selector and prefix were recovered. Other None values
            # are unknowns, NOT omitted arguments or evidence of a valid call.
            args = call.args
        else:
            if caller.issues or len(call.args) > len(target.params):
                return {}
            supplied = tuple(p.default if a is None else a for p, a in zip(target.params, call.args))
            try:
                args = Call(call.name, supplied).values_for(target.params)
            except Invalid:
                return {}
        if selector is not None and not isinstance(args[selector], Literal):
            return {}
        for i, (param, suffix, cases) in sites.items():
            if selector is not None:
                choice = args[selector].text
                if (choice in seen if cases is None else choice not in cases):
                    continue
            targets = _targets(caller, index, call, args[param], suffix, units, package)
            if not targets:
                return {}
            # A dynamic entry into a wrapper cannot change an explicit literal
            # at this call site. Protect the whole wrapper if ANY routing read
            # depends on its state. Keep all wrappers in the self-edge check.
            if not isinstance(args[param], Literal):
                protected[caller.name] = caller.source_name
            domains[i].update(targets)

    # External dynamic roots must be impossible. The target's own wide edges are
    # discharged together only if *every* seed misses the dispatcher and wrappers.
    for owner, form in dynamic:
        if owner is not target and any(may_name(form, spelling) for spelling in protected.values()):
            return {}
    blocked = {k.upper() for k in wrappers | {target.name}}
    for spellings in domains.values():
        if not spellings:
            return {}
        for spelling in spellings:
            key = spelling.casefold()
            dest = units.get(key)
            if key.upper() in blocked or dest is None or dest.source_name != spelling:
                return {}
    return {(target.name, i): frozenset(names) for i, names in domains.items()}


def _table_roles(unit: Unit, high: int):
    """Recognize a private append-only string index and zero-initialized bit matrix.

    Recover the operation tags from the arms, never from source identifiers.
    A successful exact search for an escaped key identifies the same row in
    the setter and reader. No other operations may mutate or export the table.
    """
    if (unit.issues or not unit.method or unit.returns != 'int' or len(unit.params) != 3
            or len(unit.private) != 4 or any(d.dynamic or d.initial or getattr(d, 'const', False)
                                          for d in unit.private if type(d) in (Private, PrivateText, PrivateMatrix))):
        return None
    mode, key, number = (p.dest for p in unit.params)
    if (_parameter(unit, mode) != 0 or key != Slot('ARGS', (0,)) or number != Slot('ARG', (0,))
            or any(p.default is None for p in unit.params)):
        return None
    tables = [d for d in unit.private if type(d) is PrivateMatrix]
    vectors = [d for d in unit.private if type(d) is PrivateText and d.name != mode.bank]
    counters = [d for d in unit.private if type(d) is Private and d.size == 1]
    if not len(tables) == len(vectors) == len(counters) == 1:
        return None
    matrix, names = tables[0], vectors[0]
    if names.size != matrix.size or names.size < 2 or matrix.second != high + 1:
        return None
    count = Slot(counters[0].name, (0,))
    row = Slot('LOCAL', (0,))
    cell = Slot(matrix.name, (Index(row), Index(number)))
    search = Builtin('FINDELEMENT', (SharedTextSlot(names.name, (0,)), Builtin('ESCAPE', (key,)), 1, None, 1))
    append = TextStore(SharedTextSlot(names.name, (Index(count),)), Format((key,)))
    tags = [op.value[0] for op in unit.ops if op.kind == 'case' and len(op.value) == 1
            and isinstance(op.value[0], Literal)]
    if len(tags) != 3 or len(set(tags)) != 3:
        return None

    def guard(test):
        return (('if', test), ('throw', None), ('end', None))

    nonempty = guard(Expr('!', (Builtin('STRLENS', (key,)),)))
    locate = (*guard(Expr('!', (Builtin('INRANGE', (number, 0, high)),))), *nonempty,
              ('store', Store(row, search)), *guard(Expr('<', (row, 0))))
    expected = (('select', mode), ('case', (tags[0],)), *nonempty, *guard(Expr('>', (search, 0))),
                *guard(Expr('==', (count, names.size - 1))), ('store', Store(count, 1, '+=')),
                ('text-store', append), ('case', (tags[1],)), *locate, ('store', Store(cell, 1)),
                ('case', (tags[2],)), *locate, ('return-method', cell), ('default', None),
                ('throw', None), ('end-select', None), ('return-method', 0))
    # Diagnostic messages are irrelevant, but even a call in a message could reenter.
    if any(any(calls(op.value)) for op in unit.ops):
        return None
    actual = tuple((op.kind, None if op.kind == 'throw' else op.value) for op in unit.ops)
    return tuple(tags) if equal_ir(actual, expected) else None


def _forwarded(unit: Unit, table: Unit | None = None):
    """Only a by-value, literal-command wrapper with no other operation."""
    if (unit.issues or not unit.method or unit.returns != 'int' or len(unit.ops) != 1
            or unit.ops[0].kind != 'return-method' or len(unit.params) not in (1, 2)
            or any(p.default is None for p in unit.params)):
        return None
    call = unit.ops[0].value
    if type(call) is not Method or not call.args or not isinstance(call.args[0], Literal):
        return None
    forwarded = tuple(p.dest for p in unit.params)
    # Drafts spell out the trailing default of the one-key append wrapper.
    if table and len(forwarded) == 1 and len(call.args) == 3:
        forwarded += (table.params[2].default,)
    if not equal_ir(call.args[1:], forwarded):
        return None
    return call


def _numeric_domain(query, high, units, files, sources, dynamic, expected, package):
    lookup = units.get(query.name)
    read = _forwarded(lookup) if lookup else None
    if not read or len(lookup.params) != 2 or read.name not in units:
        return None
    table = units[read.name]
    roles = _table_roles(table, high)
    if not roles or read.args[0] != roles[2]:
        return None
    # All direct table calls must be transparent wrappers, including in
    # rejected bodies. No dynamic call may bypass the guarded setter.
    inventory = expected.copy()
    wrappers = {}
    for path, group in files.items():
        for unit in group:
            if unit is table:
                inventory[path, unit.header.line, 'direct'] += 1
            call = _forwarded(unit, table)
            if not call or call.name != table.name:
                continue
            tag = call.args[0]
            if (units.get(unit.name) is not unit or tag not in roles or tag in wrappers
                    or len(unit.params) != (1 if tag == roles[0] else 2)):
                return None
            wrappers[tag] = (path, unit)
            inventory[path, unit.ops[0].at.line, 'direct'] += 1
    if len(wrappers) != 3 or not _complete(sources, table.name, inventory):
        return None
    path, setter = wrappers[roles[1]]
    if any(may_name(form, method.source_name) for _, form in dynamic for method in (table, setter)):
        return None
    inventory = expected.copy()
    inventory[path, setter.header.line, 'direct'] += 1
    pattern = None
    for path, group in files.items():
        for unit in group:
            for i, op in enumerate(unit.ops):
                if op.kind == 'call-method' and op.value.name == setter.name:
                    if pattern is not None or units.get(unit.name) is not unit:
                        return None
                    pattern = registration_gate(unit, i)
                    if pattern is None:
                        return None
                    inventory[path, op.at.line, 'direct'] += 1
    if pattern is None or not _complete(sources, setter.name, inventory):
        return None
    return project_numeric(pattern, high, files, package)


def method_domains(files: dict[str, tuple[Unit, ...]], sources: dict[str, bytes | None],
                   package: PackageNames) -> dict[tuple[str, int], frozenset[str]]:
    """Evidence is local to the effective snapshot, never Session._cache or a template."""
    if package.opaque or files.keys() != {p for p in sources if not p.lower().endswith('.erh')}:
        return {}
    dynamic = []
    expected = Counter()
    shapes = {}
    numeric = []
    for path, group in files.items():
        for u in group:
            for i, op in enumerate(u.ops):
                if op.kind == 'call-form-method':
                    dynamic.append((u, op.value.form))
                    expected[path, op.at.line, 'dynamic'] += 1
                    if u.name not in shapes and (shape := _sites(u)):
                        shapes[u.name] = (path, u, shape)
                    elif proof := dispatch_query(u, i):
                        numeric.append((u, i, proof))
    if not shapes and not numeric:
        return {}
    counts = Counter(u.name for group in files.values() for u in group)
    units = {u.name: u for group in files.values() for u in group
             if u.name and counts[u.name] == package.labels[u.name] == 1}
    result = {}
    for unit, i, (query, high) in numeric:
        if units.get(unit.name) is unit:
            hits = _numeric_domain(query, high, units, files, sources, dynamic, expected, package)
            if hits is not None:  # Empty means a missing counterpart, not an unknown domain.
                result[unit.name, i] = hits
    if not shapes:
        return result
    # Store only relevant callees, but walk every operand just like bind().
    # An inner Method is not interchangeable with the outer call at its span.
    direct = {key: [] for key in shapes}
    for source, group in files.items():
        for caller in group:
            for index, op in enumerate(caller.ops):
                operands = (op.value.dest, op.value.value) if op.kind == 'character-update' else op.value
                for call in calls(operands):
                    if isinstance(call, Method) and call.name in direct:
                        direct[call.name].append((source, caller, index, call))
    for key, (path, target, shape) in shapes.items():
        if units.get(key) is not target or key not in package.integer or key in package.strings:
            continue
        inventory = expected.copy()
        inventory[path, target.header.line, 'direct'] += 1
        entries = []
        for source, caller, index, call in direct[key]:
            inventory[source, caller.ops[index].at.line, 'direct'] += 1
            entries.append((caller, index, call))
        if (entries and _project_rejected(files, sources, target, shape, inventory, entries)
                and _complete(sources, key, inventory)):
            result.update(_prove(target, shape, entries, dynamic, units, package))
    return result
