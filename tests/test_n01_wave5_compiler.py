"""Wave-5 compiler checks for native list/range/update forms."""
import unittest

from tools.n01.compiler import lower
from tools.n01.symbols import BUILTINS, Shared, Symbols
from tools.n01.terms import Expr, Format, Slot


def compile_unit(text: str, *, author=False, **symbols_kwargs):
    options = dict(native=True, macro_names=set(), builtins=BUILTINS,
                   compati_rand=False, system_no_target=False)
    options.update(symbols_kwargs)
    symbols = Symbols(**options)
    unit, = lower(text.encode('utf-8'), author=author, aliases={}, symbols=symbols)
    return unit


class Wave5CompilerTests(unittest.TestCase):
    def test_row_fill_nonzero_axis(self):
        unit = compile_unit('@Work\nVARSET BASE:LOCAL:40, 0, 40, 86\nRETURN\n',
                            shared={})
        self.assertFalse(unit.issues, unit.issues)
        fill = unit.ops[0]
        self.assertEqual(fill.kind, 'fill-row')
        self.assertEqual(fill.value.dest.bank, 'BASE')
        self.assertEqual(fill.value.dest.indices[1], 40)
        self.assertEqual((fill.value.start, fill.value.end), (40, 86))

    def test_bit_remainder_and_negatives(self):
        unit = compile_unit('@Work\nSETBIT FLAG:0, LOCAL:1 % 64\nRETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        self.assertEqual(unit.ops[0].kind, 'setbit')
        self.assertEqual(unit.ops[0].value.bits[0], Expr('%', (Slot('LOCAL', (1,)), 64)))

        bad = compile_unit('@Work\nSETBIT FLAG:0, LOCAL:1 + 1\nRETURN\n')
        self.assertTrue(any(i.code == 'bit-position' for i in bad.issues), bad.issues)
        high = compile_unit('@Work\nSETBIT FLAG:0, 64\nRETURN\n')
        self.assertTrue(any(i.code == 'bit-position' for i in high.issues), high.issues)

    def test_character_updates_and_shared_random_expression(self):
        scope = Symbols(native=True, macro_names=set(), builtins=BUILTINS,
                        compati_rand=False, system_no_target=False,
                        methods=('demand',),
                        shared={'YOGORE': Shared('YOGORE', 'int', 2000, True, 0, 1)})
        unit, = lower(
            ('@Work\n#DIM ACTOR\n'
             'PALAM:TARGET:0 += 2000 + RAND:750\n'
             'JUEL:(ACTOR):(LOCAL:1) -= DEMAND(1)\n'
             'YOGORE:(CFLAG:30:0) += RAND:15 + 15\n'
             'RETURN\n').encode(),
            author=False, aliases={}, symbols=scope)
        self.assertFalse(unit.issues, unit.issues)
        updates = [op for op in unit.ops if op.kind == 'character-update']
        self.assertEqual([op.value.dest.bank for op in updates], ['PALAM', 'JUEL'])
        stores = [op for op in unit.ops if op.kind == 'store']
        self.assertEqual(len(stores), 1)
        self.assertEqual(stores[0].value.dest.bank, 'YOGORE')

        bad_scope = Symbols(native=True, macro_names=set(), builtins=BUILTINS,
                            compati_rand=False, system_no_target=False, methods=('demand',),
                            shared={'YOGORE': Shared('YOGORE', 'int', 2000, True, 0, 1)})
        bad, = lower(('@Work\nYOGORE:LOCAL += DEMAND(1)\nRETURN\n').encode(),
                     author=False, aliases={}, symbols=bad_scope)
        self.assertTrue(any(i.code == 'update-index' for i in bad.issues), bad.issues)

    def test_cvarset_range(self):
        unit = compile_unit('@Work\nCVARSET CFLAG, GETNUM(CFLAG, "x"), 0, 1\nRETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        op = unit.ops[0]
        self.assertEqual(op.kind, 'character-column')
        self.assertEqual(len(op.value), 5)
        self.assertEqual((op.value[2], op.value[3], op.value[4]), (0, 1, None))

    def test_integer_list_store_and_short_local_path(self):
        unit = compile_unit(
            '@Work\n#DIM SCORE, 3\n#DIM DYNAMIC HOST, 20\n'
            'SCORE = -1, -1, -1\nHOST = 28, 80, 67\nLOCAL = 1, 2, 3\nRETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        lists = [op for op in unit.ops if op.kind == 'integer-list-store']
        self.assertEqual(len(lists), 2)
        self.assertEqual(lists[0].value, (Slot('SCORE', (0,)), (-1, -1, -1)))
        self.assertEqual(lists[1].value, (Slot('HOST', (0,)), (28, 80, 67)))
        self.assertEqual(len([op for op in unit.ops if op.kind == 'store']), 3)

    def test_integer_list_shared_and_author(self):
        scope = Symbols(native=True, macro_names=set(), builtins=BUILTINS,
                        compati_rand=False, system_no_target=False,
                        shared={'SHAREDV': Shared('SHAREDV', 'int', 5, False, 0, 1)})
        unit, = lower('@Work\nSHAREDV = 4, -2\nRETURN\n'.encode(),
                      author=False, aliases={}, symbols=scope)
        self.assertFalse(unit.issues, unit.issues)
        self.assertEqual(unit.ops[0].value, (Slot('SHAREDV', (0,)), (4, -2)))

        authored, = lower('场景 Work\n写整数列 SHAREDV:0, 4, -2\n返回 0\n'.encode(),
                          author=True, aliases={}, symbols=scope)
        self.assertFalse(authored.issues, authored.issues)
        self.assertEqual(authored.ops[0].value, (Slot('SHAREDV', (0,)), (4, -2)))

    def test_text_list_dynamic_templates(self):
        unit = compile_unit(
            "@Work\n#DIMS ZXCV, 2\nLOCALS:0 '= \"\", @\"a%ZXCV:0%\", @\"b%ZXCV:1%\"\nRETURN\n")
        self.assertFalse(unit.issues, unit.issues)
        op = unit.ops[0]
        self.assertEqual(op.kind, 'text-list-store')
        values = op.value[1]
        self.assertEqual(values[0], '')
        self.assertIsInstance(values[1], Format)
        self.assertIsInstance(values[2], Format)

        bad = compile_unit("@Work\nLOCALS:0 '= \"\", LOCAL\nRETURN\n")
        self.assertTrue(any(i.code == 'text-list' for i in bad.issues), bad.issues)

    def test_old_update_and_dynamic_list_rejections_remain(self):
        unit = compile_unit('@Work\nFLAG:ARG += DEMAND(1)\nRETURN\n',
                            methods=('demand',))
        self.assertTrue(any(i.code == 'update-index' for i in unit.issues), unit.issues)
        dynamic = compile_unit('@Work(ARG)\nLOCAL = ARG, 1\nRETURN\n')
        self.assertTrue(any(i.code == 'trailing' for i in dynamic.issues)
                        or any(i.code == 'assignment' for i in dynamic.issues), dynamic.issues)


if __name__ == '__main__':
    unittest.main()
