"""F13: ordered SETCOLOR conditional colour keeps its Choice node."""
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.terms import Choice, Slot


class OrderedColorChoiceTests(unittest.TestCase):
    def test_color_choice(self):
        rows = [('ARG:1', True), ('ARGS:1', False)]
        for arm, accepted in rows:
            with self.subTest(arm=arm):
                result = build({'a.erb': '@SYSTEM_TITLE\n'
                                         'SETCOLOR GETBGCOLOR() == ARG:2 ? '
                                        + arm + ' # ARG:2\nRETURN\n'})
                u = unit(result)
                if not accepted:
                    self.assertTrue(u.issues)
                    continue
                self.assertFalse(u.issues, u.issues)
                self.assertIsInstance(result.draft('a.erb'), str)
                op = u.ops[0]
                self.assertEqual(op.kind, 'foreground')
                choice = op.value
                self.assertIsInstance(choice, Choice)
                self.assertEqual(choice.test.op, '==')
                self.assertEqual(choice.test.args[0].name, 'GETBGCOLOR')
                self.assertEqual(choice.test.args[1], Slot('ARG', (2,)))
                self.assertEqual(choice.no, Slot('ARG', (2,)))
                self.assertEqual(choice.yes, Slot('ARG', (1,)))
