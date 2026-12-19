"""Resolve one immutable integer reference after whole-package conflict filtering."""
from __future__ import annotations

from collections import Counter

from .symbols import Definition, PackageNames, Symbols


def resolve_aliases(symbols: Symbols, package: PackageNames, forbidden: set[str] | frozenset[str],
                    *, strict: bool) -> None:
    """Publish proven aliases together, retaining the location of each alias declaration."""
    if not symbols.native or not symbols.alias_rows:
        return

    # Match PackageNames.declarations for collision checks. Value lookup below
    # still requires the exact spelling recorded in the header.
    def key(name: str) -> str:
        return name.casefold().upper()

    targets = Counter(key(name) for name, _, _, _ in symbols.alias_rows)
    blocked = set(forbidden)
    for names in (package.labels, symbols.methods, symbols.shared, symbols.macros, symbols.numeric_renames):
        blocked.update(map(key, names))

    def unique(name: str) -> bool:
        folded = key(name)
        return (not package.opaque and symbols.headers_known and folded not in blocked
                and name.upper() not in blocked and package.declarations[folded] == 1)

    # The host defers DIM processing. Never use row order to select a writer
    # or let a newly resolved value become the source of a second hop.
    pending = {}
    for name, ref, path, line in symbols.alias_rows:
        source = symbols.constants.get(ref)
        if (targets[key(name)] != 1 or key(ref) in targets or not unique(name) or not unique(ref)
                or name in symbols.constants or source is None):
            if strict:
                raise ValueError(f'{path}:{line}: unresolved or conflicting constant alias')
            continue
        pending[name] = Definition(path, line, source.number)
    symbols.constants.update(pending)
