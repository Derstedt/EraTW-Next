"""Wave-10 binding checks for live method indices and price expressions."""
import unittest

from tools.n01.symbols import Shared, Symbols
from tools.n01.terms import (Expr, Index, Method, Slot, Unsupported, expression,
                             price_read, render)


class Wave10BindingTests(unittest.TestCase):
    def symbols(self, **overrides):
        values = dict(
            native=True, headers_known=True, macro_names=set(), builtins=frozenset(),
            methods=('now_period', 'irai_slot_to_item'),
            private={'割引': 1, 'CHK_SLOT': 1, 'PRICERANGE': 2},
            private_parameters=('PriceRange',),
            shared={'CHARISMA_RATE': Shared('CHARISMA_RATE', 'int', 190, True, 'a.erb', 1)},
            sum_sizes={'ITEMPRICE': 1000, 'ARG': 1000, 'LOCAL': 1000, 'MONEY': 1000},
        )
        values.update(overrides)
        return Symbols(**values)

    def test_zero_arg_method_index_author_roundtrip(self):
        sym = self.symbols()
        value = expression('CHARISMA_RATE:NOW_PERIOD()', sym, actual=True, percent_field=True)
        expected = Slot('CHARISMA_RATE', (Index(Method('now_period', ())),))
        self.assertEqual(value, expected)
        self.assertEqual(expression(render(value), sym, actual=True, percent_field=True), expected)

    def test_method_call_with_args_as_live_index(self):
        sym = self.symbols()
        value = expression('ITEM:IRAI_SLOT_TO_ITEM(CHK_SLOT)', sym, actual=True, percent_field=True)
        expected = Slot('ITEM', (Index(Method('irai_slot_to_item', (Slot('CHK_SLOT', (0,)),))),))
        self.assertEqual(value, expected)

    def test_price_discount_expression_and_condition(self):
        sym = self.symbols()
        rhs = price_read('ITEMPRICE:ARG * (100 - 割引) / 100', sym, comparison=False)
        self.assertIsInstance(rhs, Expr)
        self.assertEqual(rhs.op, '/')
        cond = price_read('ITEMPRICE:ARG * (100 - 割引) / 100 <= MONEY', sym, comparison=True)
        self.assertIsInstance(cond, Expr)
        self.assertEqual(cond.op, '<=')

    def test_price_private_threshold_and_rejects(self):
        sym = self.symbols()
        self.assertEqual(
            price_read('ITEMPRICE:LOCAL > PriceRange:0', sym, comparison=True),
            Expr('>', (Slot('ITEMPRICE', ('LOCAL',)), Slot('PriceRange', (0,)))))
        with self.assertRaises(Unsupported):
            price_read('ITEMPRICE:ARG + 1', sym, comparison=False)
        shadowed = self.symbols(private={'割引': 1, 'ARG': 1})
        with self.assertRaises(Unsupported):
            price_read('ITEMPRICE:ARG * (100 - 割引) / 100', shadowed, comparison=False)


if __name__ == '__main__':
    unittest.main()
