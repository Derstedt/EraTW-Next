"""Ordered native expression shapes shared by import and packet lowering."""
from typing import NamedTuple


# The wire keeps the left spine in source order, never a balanced reassociation.
FOLD_OPERATORS = frozenset({'+', '&&', '||'})
FOLD_MIN, FOLD_MAX, GUARD_MAX = 16, 32, 48
BOUND_ARITY = {'+': 2, '-': 2, '*': 2, 'LIMIT': 3}
BIT_OFFSET = {'-': (1, 63), '%': (1, 64)}
LIST_BANKS = {'LOCAL': '#LOCALSIZE', 'RESULT': None}
POSTFIX_AXES = {'LOCAL': 1, 'TCVAR': 2}
INTEGER_ACTIONS = {'RANDOMIZE': ('randomize', '设随机种子')}


class LeftFold(NamedTuple):
    op: str
    args: tuple
