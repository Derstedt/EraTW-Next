"""Ordered native expressions. Signatures describe operands, never evaluated values."""

# argument shapes, result, CanRestructure. LOG10 admits only the integer overload here.
SCALARS = {
    'HTML_ESCAPE': (('s',), 's', False),
    'HTML_TOPLAINTEXT': (('s',), 's', False),
    'CONVERT': (('ii',), 's', True),
    'COLOR_FROMRGB': (('iii',), 'i', True),
    'PRINTCPERLINE': (('',), 'i', True),
    'CLIENTWIDTH': (('',), 'i', False),
    'LOG10': (('i',), 'i', True),
    'GETCHARA': (('i', 'ii'), 'i', False),
    'CHKDATA': (('i',), 'i', False),
    'FIND_CHARADATA': (('', 's'), 'i', False),
}

# Command spellings with the same RESULT:0 effect as a checked integer call.
# VARSIZE must stay one-dimensional: higher ranks also write RESULT:1/2.
RESULT_QUERIES = {'VARSIZE': ('TFLAG',), 'FINDELEMENT': ('text-head', 'text-cell')}

# (native head family, required and optional integer operands after the head)
ARRAY_QUERIES = {
    'MINARRAY': ('vector', 0, 2),
    'FINDLASTELEMENT': ('search', 1, 4),
    'INRANGEARRAY': ('row', 2, 4),
    'INRANGECARRAY': ('character', 2, 4),
}
ORDERED_BUILTINS = frozenset(SCALARS) | ARRAY_QUERIES.keys()
LIVE_BUILTINS = frozenset(k for k, (_, _, fold) in SCALARS.items() if not fold) | {
    'MINARRAY', 'INRANGEARRAY', 'INRANGECARRAY',
}
