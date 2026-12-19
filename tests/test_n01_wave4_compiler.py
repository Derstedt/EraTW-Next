"""Wave-4 compiler checks for shared native INSTRUCTION/CASE/VARSET forms."""
import unittest

from tools.n01.compiler import lower
from tools.n01.symbols import BUILTINS, Definition, Shared, Symbols
from tools.n01.terms import Builtin, Draw, KeywordIndex, Slot


def compile_unit(text: str, **symbols_kwargs):
    options = dict(native=True, macro_names=set(), builtins=BUILTINS, compati_rand=False)
    options.update(symbols_kwargs)
    symbols = Symbols(**options)
    unit, = lower(text.encode('utf-8'), author=False, aliases={}, symbols=symbols)
    return unit


class Wave4CompilerTests(unittest.TestCase):
    def test_gcreate_draft_roundtrip(self):
        from tools.n01.batch import Build, Profile
        symbols = Symbols(native=True, builtins=BUILTINS, macro_names=set())
        raw = (b'@Work\n#DIM GID\nGCREATE GID, 1, 8192\n'
               b'GDRAWSPRITE GID, "sprite"\nGDISPOSE GID\nRETURN\n')
        units = lower(raw, author=False, aliases={}, symbols=symbols)
        self.assertFalse(units[0].issues)
        draft = Build((), Profile.native_rules(), {'a.erb': units}, 0, symbols).draft('a.erb')
        self.assertIn('创建图像 GID:0, 1, 8192\n绘制精灵 GID:0, "sprite"\n回收图像 GID:0', draft)

    def test_gdraw_sprite_two_args_and_item_removal(self):
        unit = compile_unit('@Work\n#DIM GID\n#DIMS GIFT\n'
                            'GDRAWSPRITE GID, "sprite"\nITEM:GIFT --\nRETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        self.assertEqual([op.kind for op in unit.ops], ['gdraw-sprite', 'store', 'return'])
        self.assertEqual(len(unit.ops[0].value), 2)
        dest = unit.ops[1].value.dest
        self.assertEqual(dest.bank, 'ITEM')
        self.assertIsInstance(dest.indices[0], KeywordIndex)
        self.assertIsInstance(dest.indices[0].value, Slot)

        named = compile_unit('@Work\nITEM:試作品 --\nRETURN\n',
                             names={('ITEM', '試作品'): Definition('item.csv', 1, 4)})
        self.assertFalse(named.issues, named.issues)
        self.assertEqual(named.ops[0].value.dest, Slot('ITEM', (4,)))

    def test_times_integer_local_and_messkip(self):
        unit = compile_unit('@Work\nTIMES LOCAL, 2\nMESSKIP\nRETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        times = unit.ops[0]
        self.assertEqual((times.kind, times.value[0], times.value[1]), ('times', Slot('LOCAL', (0,)), '2'))
        messkip = unit.ops[1]
        self.assertEqual(messkip.kind, 'store')
        self.assertEqual(messkip.value.dest, Slot('RESULT', (0,)))
        self.assertEqual(messkip.value.value, Builtin('MESSKIP', ()))

    def test_cvarset_two_args_and_character_updates(self):
        scope = Symbols(native=True, macro_names=set(), builtins=BUILTINS,
                        compati_rand=False, system_no_target=False)
        unit, = lower('@Work\nCVARSET CFLAG, GETNUM(CFLAG, "拠点来訪")\n'
                      'MAXBASE:TARGET:0 += RAND:10\nCFLAG:TARGET:0 ^= 1\nRETURN\n'.encode(),
                      author=False, aliases={}, symbols=scope)
        self.assertFalse(unit.issues, unit.issues)
        kinds = [op.kind for op in unit.ops]
        self.assertEqual(kinds[:3], ['character-column', 'character-update', 'character-update'])
        self.assertEqual(unit.ops[0].value[2], 0)
        self.assertEqual(unit.ops[1].value.dest.bank, 'MAXBASE')
        self.assertEqual(unit.ops[1].value.value, Draw(10))
        self.assertEqual(unit.ops[2].value.dest.bank, 'CFLAG')
        self.assertEqual(unit.ops[2].value.operator, '^=')

    def test_varset_range_fill_row(self):
        unit = compile_unit('@Work\nVARSET TFLAG, 0, 900, 936\nRETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        fill = unit.ops[0]
        self.assertEqual(fill.kind, 'fill-row')
        self.assertEqual(fill.value.dest, Slot('TFLAG', (0,)))
        self.assertEqual((fill.value.start, fill.value.end), (900, 936))

        scope = Symbols(native=True, macro_names=set(), builtins=BUILTINS, compati_rand=False,
                        shared={'KOMAFUDA': Shared('KOMAFUDA', 'int', 250, True, 0, 6)})
        custom, = lower('@Work\nVARSET KOMAFUDA, 0, 1, 7\nRETURN\n'.encode(),
                        author=False, aliases={}, symbols=scope)
        self.assertFalse(custom.issues, custom.issues)
        self.assertEqual(custom.ops[0].kind, 'fill-row')
        self.assertEqual((custom.ops[0].value.start, custom.ops[0].value.end), (1, 7))

    def test_case_native_forms(self):
        unit = compile_unit(
            '@Work\n'
            'SELECTCASE ARGS\nCASE "a\\\"b", "c,d"\nRETURN 1\nENDSELECT\n'
            'SELECTCASE ARG\n'
            'CASE GETNUM(ITEM, "key") * 10 + 1\nRETURN 1\n'
            'CASE RAND:4 == 0\nRETURN 2\n'
            'CASE 3 && ESTRUS_CYCLE(TARGET) == 150\nRETURN 3\n'
            'CASE IS >= ( TALENT:ARG:0 == -2 ? 3 # 2 )\nRETURN 4\n'
            'CASE TALENT:ARG:0 == -2 ? 2 # 1\nRETURN 5\n'
            'CASE Is >= 4\nRETURN 6\nENDSELECT\nRETURN 0\n',
            methods=('estrus_cycle',))
        self.assertFalse(unit.issues, unit.issues)

    def test_author_roundtrip_new_shapes(self):
        from tools.n01.batch import Build, Profile
        symbols = Symbols(native=True, macro_names=set(), builtins=BUILTINS, compati_rand=False)
        raw = (b'@Work\n#DIMS GIFT\nITEM:GIFT --\nVARSET TFLAG, 0, 900, 936\n'
               b'SELECTCASE ARG\nCASE TALENT:ARG:0 == -2 ? 2 # 1\nRETURN 1\nENDSELECT\nRETURN\n')
        units = lower(raw, author=False, aliases={}, symbols=symbols)
        self.assertFalse(units[0].issues)
        draft = Build((), Profile.native_rules(), {'a.erb': units}, 0, symbols).draft('a.erb')
        self.assertIn('TFLAG:0, 0, 900, 936', draft)
        self.assertIn('ITEM:(GIFT:0)', draft)

    def test_native_rejections_stay_closed(self):
        cases = (
            '@Work\nSELECTCASE ARG\nCASE ARG + 1\nRETURN 1\nENDSELECT\nRETURN 0\n',
            '@Work\nSELECTCASE ARG\nCASE RAND:2 || 0\nRETURN 1\nENDSELECT\nRETURN 0\n',
            '@Work\nSELECTCASE ARG\nCASE IS > FLAG:(RAND:2)\nRETURN 1\nENDSELECT\nRETURN 0\n',
            '@Work\nSELECTCASE ARGS\nCASE "a" TO "z"\nRETURN 1\nENDSELECT\nRETURN 0\n',
        )
        for text in cases:
            with self.subTest(text=text):
                unit = compile_unit(text)
                self.assertTrue(unit.issues, text)
        self.assertTrue(compile_unit('@Work\nTIMES SOURCE:0, 1\nRETURN\n').issues)
        self.assertTrue(compile_unit('@Work\nVARSET FLAG, 1, 17, 0\nRETURN\n').issues)


if __name__ == '__main__':
    unittest.main()
