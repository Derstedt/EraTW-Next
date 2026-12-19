"""Ordered SET spellings. Keep dialect recognition out of the packet."""
import re

from .ref_rules import CELL_NAME
from .symbols import _IDENTIFIER


PRIVATE_CELL = rf'(?:{CELL_NAME}％?|『\w+』)'
UPDATE_OPERATORS = frozenset({'+=', '-=', '&='})
LIST_BUILTINS = frozenset({'GETDEFCOLOR', 'TOINT'})
LIST_OPERATORS = frozenset({'-', '*'})
ROW_RANKS = {2: 'second', 3: 'third'}


def ordered_assignment(group: str) -> re.Pattern:
    # A complete method argument is one subscript, even with nested commas.
    axis = rf'(?:{_IDENTIFIER.pattern}(?:{group})?|{group})'
    return re.compile(rf'({PRIVATE_CELL}(?::{axis})*)[ \t]*(==|[+\-*/%&]?=)(?!=)(.*)')
