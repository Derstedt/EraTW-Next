"""Wave-5 list-store draft, shared VARSIZE and duplicate-procedure tests."""
import unittest

from tools.n01.batch import _integer_list_store_draft, same_body
from tools.n01.compiler import Op, lower
from tools.n01.symbols import BUILTINS, Symbols
from tools.n01.terms import Builtin, Invalid, Literal, Slot, Unsupported, expression


def native(**kwargs):
    kwargs.setdefault('builtins', BUILTINS)
    kwargs.setdefault('headers_known', True)
    kwargs.setdefault('macro_names', set())
    return Symbols(native=True, **kwargs)


class Wave5BindingTests(unittest.TestCase):
    def test_integer_list_store_draft(self):
        op = Op('integer-list-store', (Slot('LOCAL', (0,)), (-1, 0, 42)), None)
        self.assertEqual(_integer_list_store_draft(op), '写整数列 LOCAL:0, -1, 0, 42')
        op2 = Op('integer-list-store', (Slot('GLOBAL', (2,)), (7,)), None)
        self.assertEqual(_integer_list_store_draft(op2), '写整数列 GLOBAL:2, 7')
        self.assertEqual(_integer_list_store_draft(op), '写整数列 LOCAL:0, -1, 0, 42')
        self.assertIsNone(_integer_list_store_draft(Op('text-list-store', None, None)))

    def test_varsize_real_shared_text_self_reserved(self):
        symbols = native()
        symbols.header('layer.erh', b'#DIMS LAYER_LOG, 100\n', strict=True)
        self.assertIn('LAYER_LOG', symbols.reserved)
        self.assertEqual(expression('VARSIZE("LAYER_LOG")', symbols),
                         Builtin('VARSIZE', (Literal('LAYER_LOG'),)))
        # Another owner still blocks the same spelling.
        shadow = native()
        shadow.header('layer.erh', b'#DIMS LAYER_LOG, 100\n', strict=True)
        shadow.macro_names.add('LAYER_LOG')
        with self.assertRaises((Invalid, Unsupported)):
            expression('VARSIZE("LAYER_LOG")', shadow)
        # Mutable shared integer is not admitted by the fixed-text rule.
        integer = native()
        integer.header('layer.erh', b'#DIM LAYER_INT, 100\n', strict=True)
        with self.assertRaises((Invalid, Unsupported)):
            expression('VARSIZE("LAYER_INT")', integer)
        with self.assertRaises((Invalid, Unsupported)):
            expression('VARSIZE("LAYER_INT", 0)', integer)

    def test_native_lists_and_sign_roundtrip(self):
        from tools.n01.batch import Build, Profile
        symbols = native(system_no_target=False)
        raw = (b'@Work\n#DIM NUMBERS, 3\n#DIMS TAGS,2\nNUMBERS = -1, 2, 3\n'
               b'LOCALS:0 \'= "", @"a%TAGS:0%", @"b%TAGS:1%"\n'
               b'CVARSET CFLAG, GETNUM(CFLAG, "x"), 0, 1\nRETURN SIGN(ARG)\n')
        units = lower(raw, author=False, aliases={}, symbols=symbols)
        self.assertFalse(units[0].issues)
        self.assertEqual(units[0].ops[-1].value, Builtin('SIGN', (Slot('ARG', (0,)),)))
        draft = Build((), Profile.native_rules(), {'a.erb': units}, 0, symbols).draft('a.erb')
        self.assertIn('写整数列 NUMBERS:0, -1, 2, 3', draft)
        self.assertIn('全员写列 CFLAG, GETNUM(CFLAG, "x"), 0, 1', draft)

    def test_duplicate_two_parameter_static_body(self):
        src = '''@ZZ_DUP(判定値, 基準値 = 10)
#DIM 判定値
#DIM 基準値
LOCAL = MAX(判定値 / 基準値, 1)
PRINTFORM 壁
SIF 判定値 % 基準値 > (基準値 / 2)
\tPRINTL 印
SETCOLOR 1, 2, 3
RESETCOLOR
SETCOLOR LOCAL
'''
        symbols = native(system_no_target=False)
        first, = lower(src.encode(), author=False, aliases={}, symbols=symbols)
        second, = lower(src.encode(), author=False, aliases={}, symbols=symbols)
        self.assertEqual(first.issues, ())
        self.assertTrue(same_body(first, second))
        extra, = lower(src.replace('#DIM 基準値\n', '#DIM 基準値\n#DIM 追加状態\n').encode(),
                       author=False, aliases={}, symbols=symbols)
        self.assertFalse(same_body(first, extra))


if __name__ == '__main__':
    unittest.main()
