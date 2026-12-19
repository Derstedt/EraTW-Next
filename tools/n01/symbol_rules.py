"""Import-only rules; never serialize source aliases or declaration modifiers."""

# After a DIM(S) head only. These are sets of flags, not changes of identity.
MODIFIER_ORDER = {
    ('SAVEDATA', 'GLOBAL'): ('GLOBAL', 'SAVEDATA'),
    ('SAVEDATA', 'CHARADATA'): ('CHARADATA', 'SAVEDATA'),
}

# (keyword, modifier, rank) -> (kind, persisted). A named extent requires a
# conflict-filtered integer CONST, not a macro, mutable cell or default size.
NAMED_EXTENTS = {
    ('DIM', '', 1): ('int', False),
    ('DIMS', '', 1): ('str', False),
    ('DIM', 'SAVEDATA', 1): ('int', True),
    ('DIMS', 'SAVEDATA', 1): ('str', True),
    ('DIM', '', 2): ('int', False),
    ('DIMS', '', 2): ('str', False),
    ('DIM', 'SAVEDATA', 2): ('int', True),
    ('DIMS', 'SAVEDATA', 2): ('str', True),
}

# Ordered decimal CONST identifiers: keep width significant, even after case
# folding. Do not admit other Unicode numerals or arbitrary paired symbols.
FULLWIDTH_WORD_CLASSES = {'Nd': ('０', '９'), 'Lu': ('Ａ', 'Ｚ'), 'Ll': ('ａ', 'ｚ')}
CONST_QUOTE_PAIRS = {'「': '」'}

# ConstantData builds the reverse map in array-index order, not file order.
# Only these ordered tables accept repeated labels at distinct indices.
FIRST_INDEX_TABLES = frozenset({'BASE'})

# Ordered conditional operands only. Explicit _RENAME wins. Missing, duplicate
# or conflicting character evidence leaves the marker unresolved. Identity:
# filename suffix, CSV number, full name, call name (= explicit _RENAME key).
CHARACTER_ALIASES = (
    ('さとり', '49', '古明地 覚', '覚'),
)

# Ordered scalar storage classes. GLOBAL selects the lifetime, not persistence.
GLOBAL_FLAGS = {('GLOBAL',): False, ('GLOBAL', 'SAVEDATA'): True}

# Ordered non-constant DIM lists; no arithmetic, calls, or token expansion.
VECTOR_LITERAL = r'(?:0[xX][0-9A-Fa-f]{1,16}|0|[1-9][0-9]{0,18})'
MASK_COUNT = r'\(\s*1\s*<<\s*([^\W\d]\w*)\s*\)\s*-\s*1'
