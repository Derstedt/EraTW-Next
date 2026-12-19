"""Wave-14 three-dimensional shared storage and reference-axis binding."""
import unittest

from tools.n01.symbols import BUILTINS, Shared, Symbols
from tools.n01.terms import Invalid, Slot, Unsupported, expression, render


def ref_symbols(**overrides):
    values = dict(
        native=True, headers_known=True, engine_ordered=True, macro_names=set(),
        builtins=BUILTINS, methods=frozenset(), text_methods=frozenset(),
        private={'MID': 1, 'カラーマトリクス': (1_000_000, 1_000_000), 'BUF': None},
        shared={'Base': Shared('Base', 'int', 22, False, 'a', 1, 5, third=5)},
    )
    values.update(overrides)
    return Symbols(**values)


class Wave14BindingTests(unittest.TestCase):
    def test_three_dimensional_shared_declaration_and_cells(self):
        sym = Symbols(native=True, headers_known=True, macro_names=set())
        sym.header(
            'ERB/check.erh',
            ('#DIM Base,22,5,5\n'
             '#DIM TooBig,101,100,100\n'
             '#DIM Zero,22,5,0\n'
             '#DIM SAVEDATA SavedBase,22,5,5\n').encode('utf-8'),
        )
        base = sym.shared_decl('Base')
        self.assertIsNotNone(base)
        self.assertEqual((base.size, base.second, base.third), (22, 5, 5))
        self.assertEqual(base.cells, 550)
        self.assertEqual(base.wire()['third'], 5)
        self.assertIsNone(sym.shared_decl('TooBig'))
        self.assertIsNone(sym.shared_decl('Zero'))
        self.assertIsNone(sym.shared_decl('SavedBase'))
        plain = Shared('Plain', 'int', 4, False, 'a', 1, second=3)
        self.assertNotIn('third', plain.wire())
        self.assertEqual(plain.cells, 12)

    def test_three_axis_live_and_static_ranges(self):
        sym = ref_symbols()
        value = expression('Base:MID:LOCAL:(LOCAL:1)', sym, actual=True)
        self.assertIsInstance(value, Slot)
        self.assertEqual(value.bank, 'Base')
        self.assertEqual(len(value.indices), 3)
        self.assertEqual(render(value), 'Base:(MID:0):(LOCAL:0):(LOCAL:1)')
        with self.assertRaises((Invalid, Unsupported)):
            expression('Base:22:0:0', sym, actual=True)
        with self.assertRaises((Invalid, Unsupported)):
            expression('Base:0:5:0', sym, actual=True)
        with self.assertRaises((Invalid, Unsupported)):
            expression('Base:0:0:5', sym, actual=True)

    def test_rank_two_ref_matrix_read_write_binding(self):
        sym = ref_symbols()
        value = expression('カラーマトリクス:LOCAL:(LOCAL:1)', sym, actual=True)
        self.assertIsInstance(value, Slot)
        self.assertEqual(value.bank, 'カラーマトリクス')
        self.assertEqual(len(value.indices), 2)
        with self.assertRaises((Invalid, Unsupported)):
            expression('カラーマトリクス:1_000_000:0', sym, actual=True)

    def test_one_dimensional_ref_ordinary_write_binding(self):
        sym = ref_symbols()
        value = expression('BUF:LOCAL', sym, actual=True)
        self.assertIsInstance(value, Slot)
        self.assertEqual(value.bank, 'BUF')
        self.assertEqual(len(value.indices), 1)
        self.assertEqual(expression('BUF:999999', sym, actual=True), Slot('BUF', (999999,)))
        with self.assertRaises((Invalid, Unsupported)):
            expression('BUF:1000000', sym, actual=True)


if __name__ == '__main__':
    unittest.main()
