"""Declarative tables for the ordered array instructions (F09).

Emuera binds these statements by variable family, not by individual spelling.
Each table records that binding once, and compiler.py consumes a row instead of
testing banks or statement spellings one at a time.
"""
from __future__ import annotations

from typing import NamedTuple

from .symbols import Symbols, canonical_key
from .terms import ARRAYS, CHAR_ARRAYS, TEXT_BANKS, Slot


# UserDefinedVariableData.Create: a reference takes one slot per axis and only
# an omitted or zero size. Emuera counts the comma even when the slot is empty,
# so `#DIM REF X, , ` is the rank-two form of `#DIM REF X, 0, 0`.
REF_SLOT_WORDS = frozenset(('', '0'))
REF_MAX_RANK = 2

# FLAG/TFLAG/LOCAL can use the existing small-range unroll. Wider rows
# need an explicit native capability. No general host-vector fallback.
HOST_SHORT_RANGE = frozenset({'FLAG', 'TFLAG', 'LOCAL'})
ORDERED_VECTOR_RANGES = frozenset({'FLAG', 'ITEM', 'RESULT'})


class FillShape(NamedTuple):
    """One normalised VARSET destination family.

    whole  -- op for `VARSET target`
    value  -- op for `VARSET target, value`
    bounds -- `VARSET target, value, start, end` is representable
    text   -- the destination stores strings
    """
    family: str
    whole: str
    value: str
    bounds: bool
    text: bool


FILL_SHAPES = {
    # Declared integer vector: clear/fill through the shared or private bank.
    'int-vector': FillShape('int-vector', 'clear-array', 'fill', True, False),
    # Declared text vector: same, with an empty-string default.
    'text-vector': FillShape('text-vector', 'clear-array', 'fill', True, True),
    # Character row: the destination carries [character, column] and VARSET
    # iterates the column axis for one character.
    'chara-row': FillShape('chara-row', 'fill-row', 'fill-row', True, False),
    'chara-text': FillShape('chara-row', 'fill-row', 'fill-row', False, True),
    # Live text columns use the host length, not a guessed declared capacity.
    'host-text': FillShape('host-text', 'fill', 'fill', False, True),
    # Matrix cell: VARSET ignores the axes and rewrites every cell, which the
    # host only accepts for the zero default.
    'matrix': FillShape('matrix', 'clear-array', 'fill-row', False, False),
    # Live engine vector: no declared spelling, so only a whole fill or a
    # bounded row fill can name it.
    'host-vector': FillShape('host-vector', 'fill', 'fill', True, False),
}


def ref_rank(tail: str) -> int | None:
    """Rank of a `#DIM REF` dimension tail, or None when a size is declared."""
    text = tail.strip(' \t')
    if not text:
        return 1
    if not text.startswith(','):
        return None
    slots = text[1:].split(',')
    if len(slots) > REF_MAX_RANK or any(slot.strip(' \t') not in REF_SLOT_WORDS for slot in slots):
        return None
    return len(slots)


def declared_kind(bank: str, symbols: Symbols) -> str | None:
    """'int'/'str' for a bank this manifest declares or the engine owns."""
    decl = symbols.shared_decl(bank)
    if decl is not None:
        return decl.kind
    key = canonical_key(bank)
    if key in symbols.private_text:
        return 'str'
    if key in symbols.private:
        return 'int'
    if key in TEXT_BANKS:
        return 'str'
    if key in ARRAYS | CHAR_ARRAYS:
        return 'int'
    return None


def fill_shape(dest: Slot, symbols: Symbols) -> FillShape | None:
    """Classify a resolved VARSET destination, or None when it cannot bind."""
    if not isinstance(dest, Slot):
        return None
    bank = dest.bank
    axes = len(dest.indices)
    decl = symbols.shared_decl(bank)
    if decl is not None:
        if decl.third is None and decl.const_values is None and decl.const_strings is None:
            if decl.chara and decl.second is None and axes == 2:
                if decl.kind == 'int':
                    return FILL_SHAPES['chara-row']
                if symbols.engine_ordered and decl.kind == 'str':
                    return FILL_SHAPES['chara-text']
            if decl.kind == 'int' and not decl.chara and decl.second is None and axes == 1:
                return FILL_SHAPES['int-vector']
            if decl.kind == 'str' and not decl.chara and decl.second is None and axes == 1:
                return FILL_SHAPES['text-vector']
            if decl.kind == 'int' and not decl.chara and decl.second is not None and axes == 2:
                return FILL_SHAPES['matrix']
        return None
    key = canonical_key(bank)
    if key in symbols.private_text:
        return FILL_SHAPES['text-vector'] if axes == 1 else None
    if key in symbols.private:
        size = symbols.private[key]
        if type(size) is int:
            return FILL_SHAPES['int-vector'] if axes == 1 else None
        if type(size) is tuple:
            return FILL_SHAPES['matrix'] if axes == 2 else None
        return None
    if symbols.engine_ordered and key in TEXT_BANKS - {'CSTR'}:
        return FILL_SHAPES['host-text'] if dest.indices == (0,) else None
    if key in CHAR_ARRAYS:
        return FILL_SHAPES['chara-row'] if axes == 2 else None
    if key in ARRAYS:
        return FILL_SHAPES['host-vector'] if axes == 1 else None
    return None


def vector_capacity(dest: Slot, symbols: Symbols, shape: FillShape) -> int | None:
    """Declared capacity of a 1D destination, or None when it is not proven."""
    if dest.indices != (0,):
        return None
    decl = symbols.shared_decl(dest.bank)
    if decl is not None:
        if decl.chara or decl.second is not None or decl.third is not None:
            return None
        return decl.size
    key = canonical_key(dest.bank)
    if key in symbols.private_text or key in symbols.private:
        size = symbols.private.get(key)
        return size if type(size) is int else None
    if shape.family == 'host-vector':
        return symbols.sum_sizes.get(key)
    return None
