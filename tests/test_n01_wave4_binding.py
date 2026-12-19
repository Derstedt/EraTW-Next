"""Wave-4 lexical, shared-slot and VARSIZE binding tests."""
import unittest

from tools.n01.compiler import lower
from tools.n01.symbols import BUILTINS, Shared, Symbols
from tools.n01.terms import Builtin, Expr, Index, Invalid, Literal, Slot, Unsupported, expression


def native(**kwargs):
    kwargs.setdefault('builtins', BUILTINS)
    kwargs.setdefault('headers_known', True)
    kwargs.setdefault('macro_names', set())
    return Symbols(native=True, **kwargs)


class Wave4BindingTests(unittest.TestCase):
    def test_leading_zero_decimal_expressions(self):
        symbols = native()
        self.assertEqual(expression('0300000000', symbols), 300000000)
        self.assertEqual(expression('14 + 00', symbols), Expr('+', (14, 0)))
        self.assertEqual(expression('(010 + 5) * 2', symbols),
                         Expr('*', (Expr('+', (10, 5)), 2)))
        # Existing CASE logical rejection remains unchanged.
        unit, = lower(b'@E\nSELECTCASE ARG\nCASE 01 || 2\nRETURN 1\nENDSELECT\n', author=False,
                      aliases={}, symbols=native())
        self.assertEqual(unit.issues[0].code, 'case-value')

    def test_shared_character_array_implicit_target(self):
        symbols = native(system_no_target=False)
        symbols.shared['PATTERN'] = Shared('PATTERN', 'int', 3, False, 0, 1, chara=True)
        value = expression('PATTERN:(LOCAL:0)', symbols)
        self.assertEqual(value.bank, 'PATTERN')
        self.assertEqual(len(value.indices), 2)
        self.assertEqual(value.indices[0], Index(Slot('TARGET', (0,))))
        no_policy = native()
        no_policy.shared['PATTERN'] = Shared('PATTERN', 'int', 3, False, 0, 1, chara=True)
        with self.assertRaises((Invalid, Unsupported)):
            expression('PATTERN:(LOCAL:0)', no_policy)

    def test_varsize_shared_fixed_vector(self):
        symbols = native()
        symbols.shared['LAYER_LOG'] = Shared('LAYER_LOG', 'str', 100, False, 0, 1)
        self.assertEqual(expression('VARSIZE("LAYER_LOG")', symbols),
                         Builtin('VARSIZE', (Literal('LAYER_LOG'),)))
        symbols.shared['INT_LOG'] = Shared('INT_LOG', 'int', 24, False, 0, 1)
        self.assertEqual(expression('VARSIZE("INT_LOG", 0)', symbols),
                         Builtin('VARSIZE', (Literal('INT_LOG'), 0)))
        private_only = native(private={'MEMO': 2})
        with self.assertRaises((Invalid, Unsupported)):
            expression('VARSIZE("MEMO")', private_only)
        shadow = native()
        shadow.shared['LAYER_LOG'] = Shared('LAYER_LOG', 'str', 100, False, 0, 1)
        shadow.reserved.add('LAYER_LOG')
        with self.assertRaises((Invalid, Unsupported)):
            expression('VARSIZE("LAYER_LOG")', shadow)


if __name__ == '__main__':
    unittest.main()
