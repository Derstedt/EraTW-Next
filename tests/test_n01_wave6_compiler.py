"""Wave-6 compiler checks for single integer REF leaf methods."""
import unittest

from tools.n01.compiler import PrivateRef, lower
from tools.n01.symbols import BUILTINS, Symbols
from tools.n01.terms import Slot


def compile_unit(text: str, *, author=False, **symbols_kwargs):
    options = dict(native=True, macro_names=set(), builtins=BUILTINS,
                   compati_rand=False, system_no_target=False,
                   methods=('pick',))
    options.update(symbols_kwargs)
    symbols = Symbols(**options)
    unit, = lower(text.encode('utf-8'), author=author, aliases={}, symbols=symbols)
    return unit


class Wave6CompilerTests(unittest.TestCase):
    def test_leaf_source_shape(self):
        unit = compile_unit(
            '@Pick(VEC)\n#FUNCTION\n#DIM REF VEC\n'
            'SELECTCASE VEC\nCASE 1 TO 3\nRETURNF 5\n'
            'CASE 4, 5\nRETURNF 6\nCASEELSE\nRETURNF 0\nENDSELECT\n')
        self.assertFalse(unit.issues, unit.issues)
        self.assertEqual(unit.params[0].dest, Slot('VEC', (0,)))
        self.assertIsNone(unit.params[0].default)
        self.assertEqual(unit.private, (PrivateRef('VEC', False, unit.private[0].at),))
        self.assertEqual([op.kind for op in unit.ops],
                         ['select', 'case', 'return-method', 'case', 'return-method',
                          'default', 'return-method', 'end-select', 'return-method'])
        self.assertEqual(unit.ops[-1].value, 0)

    def test_leaf_author_shape(self):
        unit = compile_unit(
            '场景 Pick(VEC)\n方法\n私有 REF VEC\n'
            '选择 VEC\n取值 1 TO 3\n方法返回 5\n'
            '取值 4, 5\n方法返回 6\n其余\n方法返回 0\n结束选择\n',
            author=True)
        self.assertFalse(unit.issues, unit.issues)
        self.assertEqual(unit.params[0].dest, Slot('VEC', (0,)))
        self.assertIsNone(unit.params[0].default)
        self.assertEqual(unit.private, (PrivateRef('VEC', False, unit.private[0].at),))
        self.assertEqual(unit.ops[-1].kind, 'return-method')
        self.assertEqual(unit.ops[-1].value, 0)

    def test_leaf_rejects_extra_private_and_unsafe_body(self):
        cases = (
            '@Pick(VEC)\n#FUNCTION\n#DIM REF VEC\n#DIM EXTRA\n'
            'SELECTCASE VEC\nCASE 1\nRETURNF 1\nCASEELSE\nRETURNF 0\nENDSELECT\n',
            '@Pick(VEC)\n#FUNCTION\n#DIM REF VEC\n'
            'SELECTCASE VEC\nCASE 1\nRETURNF 1\nENDSELECT\n',
            '@Pick(VEC)\n#FUNCTION\n#DIM REF VEC\n'
            'SELECTCASE VEC\nCASE 1\nVEC:0 = 2\nRETURNF 1\nCASEELSE\nRETURNF 0\nENDSELECT\n',
            '@Pick(VEC)\n#FUNCTION\n#DIM REF VEC\n'
            'SELECTCASE VEC\nCASE 1\nRETURNF RAND:2\nCASEELSE\nRETURNF 0\nENDSELECT\n',
        )
        for text in cases:
            with self.subTest(text=text):
                unit = compile_unit(text)
                self.assertTrue(unit.issues, text)

    def test_existing_ref_contracts_stay_closed(self):
        scope = Symbols(native=True, macro_names=set(), builtins=BUILTINS,
                        compati_rand=False, system_no_target=False,
                        methods=('pick',))
        unit, = lower(('@Writer(VEC)\n#DIM REF VEC\nVEC:0 = RAND:3\nRETURN\n').encode(),
                      author=False, aliases={}, symbols=scope)
        self.assertTrue(unit.issues, unit.issues)


if __name__ == '__main__':
    unittest.main()
