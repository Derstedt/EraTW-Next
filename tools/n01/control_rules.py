"""Ordered control capabilities. Source-only separators never reach the packet."""

import re


# Process.SystemProc: mandatory procedures, optional procedures, event groups.
# TRAIN also dispatches the actual numbered COM/COM_ABLE declarations.
ORDERED_SCENES = {
    'SHOP': (('SHOW_SHOP', 'USERSHOP'), ('SYSTEM_AUTOSAVE', 'SAVEINFO'), ('EVENTSHOP', 'EVENTBUY')),
    'TRAIN': (('SHOW_STATUS', 'SHOW_USERCOM', 'USERCOM', 'SOURCE_CHECK'), ('CALLTRAINEND',),
              ('EVENTTRAIN', 'EVENTCOM', 'EVENTCOMEND')),
}
LOGICAL = frozenset({'&&', '||'})
COUNT_ARITHMETIC = frozenset({'+', '-', '*', '/'})
COUNT_COMPARISONS = frozenset({'==', '!=', '<', '<=', '>', '>='})
COUNT_EXTREMA = frozenset({'MIN', 'MAX'})
COUNT_FIXED_BANKS = frozenset({'ARG', 'LOCAL', 'RESULT', 'CFLAG'})
COUNT_EXTRA_EXTENTS = frozenset({'FLAG', 'TFLAG', 'ITEM', 'STR', 'CSTR', 'TSTR', 'TRAINNAME'})
ORDERED_SIZE_BANKS = frozenset({'MAXBASE', 'JUEL', 'RELATION', 'GOTJUEL', 'NOWEX'})
# Permit a single old-style separator only at a complete statement boundary.
CR_PAIRS = {'FOR': {'IF'}, 'ENDIF': {'store', 'PRINTFORML'}, 'store': {'store', 'SIF'}}
CR_STORE = re.compile(r'[^\W\d]\w*[ \t]*(?:\+=|=)[ \t]*[0-9]*')
DEBUG_ARM_BODY = re.compile(r'(?ai:TRYCall|CALL)[ \t]+.+|[^\W\d]\w*[ \t]*=.*')
