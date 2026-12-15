"""Original CALLFORMF name domains, without running the host."""
import unittest

from tools.n01.compiler import _form_method
from tools.n01.dispatch import may_name
from tools.n01.symbols import Symbols
from tools.n01.terms import Format, Slot


class DispatchTests(unittest.TestCase):
    def test_possible_spellings(self):
        def parse(suffix):
            return _form_method('Bud%ARGS%_' + suffix + '()', Symbols(native=True)).form

        # Same coarse template, different domains. An unknown text slot may be
        # empty, contain separators, or consume digits before the integer.
        number = parse('{ARG}')
        choice = parse('{ARG ? 3 # 7}')
        names = ('Bud_3', 'Bud_A2_7', 'Bud_8', 'Bud_03', 'bud_3', 'Bud_9223372036854775808')
        self.assertEqual([n for n in names if may_name(number, n)], list(names[:3]))
        self.assertEqual([n for n in names if may_name(choice, n)], list(names[:2]))
        self.assertTrue(may_name(number, 'Bud_9223372036854775807'))
        self.assertTrue(may_name(number, 'Bud_0'))
        self.assertTrue(may_name(parse('{ARG}{3}'), 'Bud_03'))
        self.assertTrue(may_name(parse('{ARG}{3}'), 'Bud_123'))
        self.assertFalse(may_name(parse('{-1}'), 'Bud_1'))
        self.assertFalse(may_name(parse('{0 ? 3 # 7}'), 'Bud_3'))
        text = parse(r'%\@ARG?X#Y\@%_{ARG}')
        self.assertTrue(may_name(text, 'Bud_Y_0'))
        self.assertFalse(may_name(text, 'Bud_Z_0'))

        # The trailing literal cannot match. Exhaustion must nevertheless
        # retain the candidate instead of returning a partial negative result.
        many = Format((Slot('ARGS', (0,)),) * 40 + ('Z',))
        self.assertTrue(may_name(many, 'A' * 512))
