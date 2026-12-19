"""Ordered header and borrow capabilities. No source-specific labels."""

# The wire and label loader both cap actuals and formals at 256.
ORDERED_ARITY = 256
ROLE_PARAMETERS = frozenset({'TARGET', 'PLAYER'})
# LOCAL/LOCALS come from the caller frame; TARGET is the native integer array.
LOCAL_BORROWS = {'LOCAL': (1, False), 'LOCALS': (1, True), 'TARGET': (1, False)}
# Explicit arguments, compound names, or a native command selector identify
# a full ordered procedure domain. A lone generic numeric suffix does not.
COMMAND_SELECTORS = frozenset({'SELECTCOM'})
ROUTED_CALLS = frozenset({'try-form', 'try-form-args', 'try-catch-form', 'try-catch-form-args'})
TRY_STEPS = {
    ('int', 'int'): 'pass', ('str', 'str'): 'pass',
    ('int', 'str'): 'text', ('str', 'int'): None,
    ('int', None): 'drop', ('str', None): 'drop',
    (None, 'int'): 'default', (None, 'str'): 'default',
    ('str', 'text-ref'): 'borrow',
}
# (rank, text) is checked before emitting an identity-only borrow.
BORROW_SHAPES = frozenset({(1, False), (1, True), (2, False)})
# UnicodeMethod is a single UTF-16 code unit, not a Unicode scalar converter.
# Exclude warning/control and unpaired surrogate values from constant folding.
TEXT_DEFAULT_RANGES = {'UNICODE': ((0x20, 0x7E), (0xA0, 0xD7FF), (0xE000, 0xFFFF))}

# Scope-local identifier grammar. A full-width slash is not an ASCII operator.
CELL_NAME = r'[^\W\d]\w*(?:／\w+)*'
