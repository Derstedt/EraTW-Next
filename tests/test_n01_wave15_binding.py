"""Wave-15 runtime VARSIZE, lowercase builtins and bound array heads."""
import unittest

from tools.n01.symbols import BUILTINS, Shared, Symbols
from tools.n01.terms import (Builtin, Expr, Invalid, Literal, Method, SharedTextSlot,
                             Slot, Unsupported, expression, render)


def base_symbols(**overrides):
    values = dict(
        native=True, headers_known=True, engine_ordered=True, macro_names=set(),
        builtins=BUILTINS, methods=frozenset(), text_methods=frozenset(),
    )
    values.update(overrides)
    return Symbols(**values)


class Wave15BindingTests(unittest.TestCase):
    def test_varsize_private_ref_stays_live(self):
        sym = base_symbols(
            private={'REFCHOICES': None, 'CONSTVEC': 4},
            private_text={'REFCHOICES': 'refChoices'},
            const_int={'CONSTVEC'},
        )
        value = expression('VARSIZE("refChoices")', sym, actual=True)
        self.assertIsInstance(value, Builtin)
        self.assertEqual(value.name, 'VARSIZE')
        self.assertEqual(value.args, (Literal('refChoices'),))
        self.assertIn('VARSIZE("refChoices")', render(value))
        with self.assertRaises((Invalid, Unsupported)):
            expression('VARSIZE("missing")', sym, actual=True)
        with self.assertRaises((Invalid, Unsupported)):
            expression('VARSIZE(REFCHOICES)', sym, actual=True)

    def test_lowercase_builtins_canonicalize_without_relaxing_shadowing(self):
        sym = base_symbols()
        for source, name in (
            ('min(99, 1)', 'MIN'),
            ('max(1, 2)', 'MAX'),
            ('strfind("abc", "b")', 'STRFIND'),
            ('strlens("abc")', 'STRLENS'),
        ):
            value = expression(source, sym, actual=True)
            self.assertIsInstance(value, Builtin)
            self.assertEqual(value.name, name)
            self.assertTrue(render(value).startswith(name + '('))
        shadowed = base_symbols(builtins=BUILTINS - {'MIN'})
        with self.assertRaises((Invalid, Unsupported)):
            expression('min(1, 2)', shadowed, actual=True)

    def test_match_system_and_shared_arrays(self):
        sym = base_symbols(shared={
            'PLAYERS': Shared('PLAYERS', 'int', 10, False, 'a', 1),
        })
        for source in (
            'MATCH(LOCAL, 31, 32, 33)',
            'MATCH(ARGS, "VOID")',
            'MATCH(TARGET, RESULT)',
            'MATCH(PLAYERS, TARGET)',
            'MATCH(PLAYERS, 1, 0, 10)',
        ):
            value = expression(source, sym, actual=True)
            self.assertIsInstance(value, Builtin)
            self.assertEqual(value.name, 'MATCH')
            self.assertIsInstance(value.args[0], Slot)
        with self.assertRaises((Invalid, Unsupported)):
            expression('MATCH(PLAYERS, 1, 0, 11)', sym, actual=True)
        with self.assertRaises((Invalid, Unsupported)):
            expression('MATCH(PLAYERS, "wrong")', sym, actual=True)

    def test_maxarray_sumcarray_and_item_search(self):
        sym = base_symbols(shared={
            'DIRT': Shared('DIRT', 'int', 2000, False, 'a', 1),
        })
        value = expression('MAXARRAY(DIRT, 1, 6)', sym, actual=True)
        self.assertEqual(value, Builtin('MAXARRAY', (Slot('DIRT', (0,)), 1, 6)))
        nested = expression('FINDELEMENT(DIRT, MAXARRAY(DIRT, 1, 6), 1, 6)', sym, actual=True)
        self.assertIsInstance(nested, Builtin)
        self.assertEqual(nested.name, 'FINDELEMENT')
        self.assertIsInstance(nested.args[1], Builtin)
        item = expression('FINDELEMENT(ITEM, 1, 101, 111)', sym, actual=True)
        self.assertEqual(item.name, 'FINDELEMENT')
        self.assertEqual(item.args[0], Slot('ITEM', (0,)))
        total = expression('SUMCARRAY(CFLAG:LOCAL:3, 1, CHARANUM)', sym, actual=True)
        self.assertIsInstance(total, Builtin)
        self.assertEqual(total.name, 'SUMCARRAY')
        self.assertEqual(total.args[0], Slot('CFLAG', ('LOCAL', 3)))
        with self.assertRaises((Invalid, Unsupported)):
            expression('MAXARRAY(DIRT, 1, 2001)', sym, actual=True)

    def test_nested_format_keeps_user_method_and_shared_matrix(self):
        sym = base_symbols(
            methods={'check_box'}, private={'ROW': 1, 'COL': 1},
            shared={
                'BoxText': Shared('BoxText', 'str', 5, False, 'a', 1, second=3),
                'Kind': Shared('Kind', 'str', 4, False, 'a', 1),
            },
        )
        value = expression('CHECK_BOX(BoxText:Row:Col, @"_%Kind:(LOCAL:1)%_")',
                           sym, actual=True, percent_field=True)
        self.assertIsInstance(value, Method)
        self.assertEqual(value.name, 'check_box')
        self.assertEqual(len(value.args), 2)
        self.assertIsInstance(value.args[0], SharedTextSlot)
        self.assertEqual(value.args[0].bank, 'BoxText')
        self.assertEqual(len(value.args[0].indices), 2)
        self.assertIsInstance(value.args[1], Expr)
        self.assertIn('Kind', render(value.args[1]))

    def test_nested_format_rejects_invalid_shared_index(self):
        sym = base_symbols(
            methods={'check_box'}, private={'ROW': 1, 'COL': 1},
            shared={'BoxText': Shared('BoxText', 'str', 5, False, 'a', 1, second=3)},
        )
        with self.assertRaises((Invalid, Unsupported)):
            expression('CHECK_BOX(BoxText:5:1, "x")', sym, actual=True, percent_field=True)


if __name__ == '__main__':
    unittest.main()
