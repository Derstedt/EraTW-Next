"""F02: ordered REPEAT bounds."""
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.terms import Expr, Slot


class OrderedRepeatBoundsTests(unittest.TestCase):
    def test_repeat_bounds(self):
        rows = (('2+LOCAL:1', True), ('ARGS:1', False))
        for expression, accepted in rows:
            with self.subTest(expression=expression):
                result = build({'a.erb': '@SYSTEM_TITLE\nREPEAT ' + expression
                                        + '\nREND\nRETURN\n'})
                target = unit(result)
                if not accepted:
                    self.assertTrue(target.issues)
                    continue
                self.assertFalse(target.issues, target.issues)
                self.assertEqual([op.kind for op in target.ops[:2]], ['repeat', 'rend'])
                counted = target.ops[0].value
                self.assertEqual(counted.counter, Slot('COUNT', (0,)))
                self.assertEqual((counted.start, counted.step), (0, 1))
                self.assertEqual(counted.limit,
                                 Expr('+', (2, Slot('LOCAL', (1,)))))
