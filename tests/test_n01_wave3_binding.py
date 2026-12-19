"""Wave-3 binding and conditional rename fixes for the shared N01 core."""
import unittest

from tools.n01.symbols import BUILTINS, Symbols
from tools.n01.terms import Builtin, Invalid, Literal, Slot, Unsupported, expression, resolve_conditional_renames


def native(**kwargs):
    kwargs.setdefault('builtins', BUILTINS)
    kwargs.setdefault('headers_known', True)
    kwargs.setdefault('macro_names', set())
    return Symbols(native=True, **kwargs)


class Wave3BindingTests(unittest.TestCase):
    def test_sif_conditional_colon_rename(self):
        symbols = native()
        symbols.numeric_renames.update({'ALPHA': '101', 'BETA': '202'})
        line = ('SIF CFLAG:[[ALPHA]]:VALUE == CODE_A && !CFLAG:[[ALPHA]]:OTHER '
                '&& CHECK([[ALPHA]])')
        self.assertEqual(
            resolve_conditional_renames(line, symbols),
            'SIF CFLAG:101:VALUE == CODE_A && !CFLAG:101:OTHER && CHECK(101)')
        line2 = 'SIF YOUBI_MATCH(DAY, "TEXT") && CFLAG:[[BETA]]:OTHER && CHECK([[BETA]])'
        self.assertEqual(
            resolve_conditional_renames(line2, symbols),
            'SIF YOUBI_MATCH(DAY, "TEXT") && CFLAG:202:OTHER && CHECK(202)')

        for form in (r'PRINTFORML head%ARGS%\@ ABL:[[BETA]]:SKILL < 3 ? yes # no\@',
                     'TALENT:[[BETA]]:KEY = MIN(TALENT:[[BETA]]:KEY, 0)'):
            self.assertEqual(resolve_conditional_renames(form, symbols), form.replace('[[BETA]]', '202'))
        arm = r'PRINTFORMW \@ CFLAG:[[BETA]]:1 ? [[BETA]] # no\@'
        self.assertEqual(resolve_conditional_renames(arm, symbols), arm)

    def test_rename_rejects_literals_unknown_heads_and_output(self):
        symbols = native()
        symbols.numeric_renames.update({'ALPHA': '101'})
        literal = 'SIF CFLAG:[[ALPHA]]:VALUE == "[[ALPHA]]"'
        self.assertEqual(resolve_conditional_renames(literal, symbols), literal)
        unknown = 'SIF CFLAG:[[UNKNOWN]]:VALUE == 1'
        self.assertEqual(resolve_conditional_renames(unknown, symbols), unknown)
        output = 'PRINTFORML CFLAG:[[ALPHA]]:VALUE'
        self.assertEqual(resolve_conditional_renames(output, symbols), output)

    def test_match_fixed_cflag_shape(self):
        symbols = native(private={'TYPE': 1})
        self.assertEqual(expression('MATCH(CFLAG:113:0, TYPE, 1011, 1020)', symbols),
                         Builtin('MATCH', (Slot('CFLAG', (113, 0)), Slot('TYPE', (0,)), 1011, 1020)))
        # Existing private-array and error contracts remain enforced.
        scores = Symbols(native=True, private={'SCORES': 5}, builtins=BUILTINS,
                         headers_known=True, macro_names=set())
        self.assertEqual(expression('MATCH(Scores, ARG, 0, 4)', scores).name, 'MATCH')
        for bad in ('MATCH(TALENT:1:0, TYPE, 0, 4)',
                    'MATCH(CFLAG:1:1, TYPE, 0, 4)',
                    'MATCH(CFLAG:1:0, GETTIME(), 0, 4)',
                    'MATCH(CFLAG:1:0, TYPE, -1, 4)',
                    'MATCH(CFLAG:1:0, TYPE, 0, 0)',
                    'MATCH(CFLAG:1:0, TYPE, 5, 4)',
                    'MATCH(CFLAG:1:0, "x", 0, 4)'):
            with self.assertRaises((Invalid, Unsupported), msg=bad):
                expression(bad, symbols, actual=True)
        with self.assertRaises((Invalid, Unsupported)):
            expression('MATCH(CFLAG:113:0, TYPE, 0, 4)', native(private={'TYPE': 1}, reserved={'CFLAG'}))

    def test_csvtalent_direct_arg_shape(self):
        symbols = native()
        self.assertEqual(expression('CSVTALENT(ARG:0, 27)', symbols),
                         Builtin('CSVTALENT', (Slot('ARG', (0,)), 27)))
        self.assertEqual(expression('CSVTALENT(ARG, 0)', symbols),
                         Builtin('CSVTALENT', (Slot('ARG', (0,)), 0)))
        self.assertEqual(expression('CSVTALENT(9, GETNUM(TALENT, "Clear"))', symbols).name, 'CSVTALENT')
        for bad in ('CSVTALENT(ARG:1, 0)', 'CSVTALENT(ARG:0, -1)', 'CSVTALENT(ARG:0, COL)',
                    'CSVTALENT(OTHER:0, 3)'):
            with self.assertRaises((Invalid, Unsupported), msg=bad):
                expression(bad, symbols)
        with self.assertRaises((Invalid, Unsupported)):
            expression('CSVTALENT(ARG:0, 3)', native(reserved={'ARG'}))


if __name__ == '__main__':
    unittest.main()
