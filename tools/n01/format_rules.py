"""Ordered native field grammar. The wire never carries author delimiters."""
import re

# Import only, at an actual field boundary in ordinary dialogue. Do not
# re-scan a quoted argument, an escaped percent or the result of a method.
WRAPPED_CELL = re.compile(r'\{((?ai:CFLAG):[0-9]+:[0-9]+)\}%')
OPEN_TEXT_CALL = re.compile(r'([^\W\d]\w*\(\))(?=[^\w\s%{}()\\";]+[ \t]*\Z)')

# Ordered imports only. Rebind a complete field, never translate the literal buffers.
INTEGER_CELL = re.compile(r'(?ai:CFLAG):[0-9]+:(\w+)')
MISPLACED_PREFIX = {'在': re.compile(r'([^\W\d]\w*)\(\)%')}
TEXT_PARAMETER = {'礼物': '贈り物'}

# Missing in the ordered source pack. Only this complete, side-effect-free
# field shape can retain the native unresolved-identifier fault at the line.
MISSING_DISPLAY = {
    'GIRL_SOUBI_NAME': re.compile(
        r'%CALLNAME:\w+%[^%{}\\]*%GIRL_SOUBI_NAME\(\d+,\s*CFLAG:\(FLAG:\d+\):\d+\)%[^%{}\\]*')
}

# A scalar field and its optional width share the same operand parser.
# The native formatter selects the width algorithm from the value's type.
FIELD_TYPES = {'{': 'int', '%': 'str'}
ALIGNMENTS = frozenset(('LEFT', 'RIGHT'))
MAX_WIDTH = 4096
