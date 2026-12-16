"""Build-local upper bounds for suffix dispatch. Never change a runtime operand."""
from __future__ import annotations

from collections import Counter
import re

from .compiler import SYSTEM, SYSTEM_NUMBER, PrivateText, Unit
from .dispatch import may_name, normal_text_outputs
from .gates import gate_prefixes
from .symbols import PackageNames
from .terms import (Call, Invalid, Literal, Method, SharedTextSlot, Slot, TextMethod,
                    calls, stable_index)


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
    return actual == expected


def _prefixes(unit, index, value, units, package):
    if isinstance(value, Literal):
        return frozenset((value.text,))
    if isinstance(value, TextMethod):
        mapper = units.get(value.name)
        if mapper is not None and len(value.args) == 1 and value.args[0] is not None:
            return normal_text_outputs(mapper)
    if isinstance(value, Slot):
        return gate_prefixes(unit, index, value, units, package)
    return None


def _prove(target, shape, entries, dynamic, units, package):
    selector, seen, sites = shape
    # Keep the selector and its prefix correlated. A method outside this group
    # may supply a normal return bound, but is never replaced or evaluated here.
    domains = {i: set() for i in sites}
    protected = {target.name: target.source_name}
    for caller, index in entries:
        if caller.issues or caller is target or units.get(caller.name) is not caller:
            return {}
        protected[caller.name] = caller.source_name
        call = caller.ops[index].value
        if type(call) is not Method or len(call.args) > len(target.params):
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
            values = _prefixes(caller, index, args[param], units, package)
            if not values:
                return {}
            domains[i].update(v + suffix for v in values)

    # External dynamic roots must be impossible. The target's own wide edges are
    # discharged together only if *every* seed misses the dispatcher and wrappers.
    for owner, form in dynamic:
        if owner is not target and any(may_name(form, spelling) for spelling in protected.values()):
            return {}
    blocked = {k.upper() for k in protected}
    for spellings in domains.values():
        if not spellings:
            return {}
        for spelling in spellings:
            key = spelling.casefold()
            dest = units.get(key)
            if key.upper() in blocked or dest is None or dest.source_name != spelling:
                return {}
    return {(target.name, i): frozenset(names) for i, names in domains.items()}


def method_domains(files: dict[str, tuple[Unit, ...]], sources: dict[str, bytes | None],
                   package: PackageNames) -> dict[tuple[str, int], frozenset[str]]:
    """Evidence is local to the effective snapshot, never Session._cache or a template."""
    if package.opaque or files.keys() != {p for p in sources if not p.lower().endswith('.erh')}:
        return {}
    dynamic = []
    direct = []
    expected = Counter()
    shapes = {}
    for path, group in files.items():
        for u in group:
            for i, op in enumerate(u.ops):
                if op.kind == 'call-method':
                    direct.append((path, u, i))
                elif op.kind == 'call-form-method':
                    dynamic.append((u, op.value.form))
                    expected[path, op.at.line, 'dynamic'] += 1
                    if u.name not in shapes and (shape := _sites(u)):
                        shapes[u.name] = (path, u, shape)
    if not shapes:
        return {}
    counts = Counter(u.name for group in files.values() for u in group)
    units = {u.name: u for group in files.values() for u in group
             if u.name and counts[u.name] == package.labels[u.name] == 1}
    result = {}
    for key, (path, target, shape) in shapes.items():
        if units.get(key) is not target or key not in package.integer or key in package.strings:
            continue
        inventory = expected.copy()
        inventory[path, target.header.line, 'direct'] += 1
        entries = []
        for source, caller, index in direct:
            op = caller.ops[index]
            if op.value.name == key:
                inventory[source, op.at.line, 'direct'] += 1
                entries.append((caller, index))
        if entries and _complete(sources, key, inventory):
            result.update(_prove(target, shape, entries, dynamic, units, package))
    return result
