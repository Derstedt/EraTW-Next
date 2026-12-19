"""F07: ordered text initial lists terminate only on the trailing comma."""
import unittest

from tests.test_n01_f09_arrays import build, unit


class OrderedTextInitialTests(unittest.TestCase):
    ROWS = (('"one","two",', True), ('"one",,"two"', False))

    def test_initial_lists(self):
        for rhs, accepted in self.ROWS:
            with self.subTest(rhs=rhs):
                result = build({'a.erb': '@SYSTEM_TITLE\n#DIMS DYNAMIC TextBag,3=' + rhs
                                        + '\nRETURN\n'})
                target = unit(result)
                if accepted:
                    self.assertFalse(target.issues, target.issues)
                    decl = target.private[0]
                    self.assertTrue(decl.dynamic)
                    self.assertEqual(decl.size, 3)
                    self.assertEqual(decl.initial, ('one', 'two'))
                else:
                    self.assertTrue(target.issues)
