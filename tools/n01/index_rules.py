"""Ordered import rules for a single variable argument; not wire opcodes."""

# Consume one primary at binding power above every binary operator. The common
# expression parser still owns signatures, types, registry and RAND policy.
INTEGER_PRIMARIES = frozenset({'MIN', 'MAX', 'TOINT', 'GETNUM', 'FINDELEMENT', 'RAND'})

# VariableStrArgTerm looks up these *column* operands at execution time. The
# owner axis is never a keyword. TCVAR writes retain their own destination proof.
LIVE_COLUMNS = {'ABL': 1, 'TCVAR': 1}

# A spelling change in the localized CSTR table. Exact published keys take
# precedence. Only the named, verified target column is eligible, never a
# default numeric column or a replacement inside the text being assigned.
COLUMN_ALIASES = {
    ('CSTR', 'ファーストキス喪失履歴'): ('初吻喪失履歴', 45),
}
