"""Wave-12 ordered numeric _Rename preprocessing contract tests."""
import unittest

from tools.n01.symbols import Symbols, ordered_renames
from tools.n01.terms import has_unresolved_rename, resolve_conditional_renames


def symbols(*, ordered=True, renames=None):
    return Symbols(native=True, headers_known=True, engine_ordered=ordered,
                   numeric_renames=dict(renames or {
                       '霊夢': '1', '莉格露': '27', '克勞恩皮絲': '111',
                       '咲夜': '15', '莉莉Ｗ': '18', '桑尼': '5',
                       '諏訪子': '33', '阿求': '80', '小鈴': '70',
                       '琪斯美': '83',
                   }))


class Wave12BindingTests(unittest.TestCase):
    def test_ordered_known_numeric_roots(self):
        sym = symbols()
        cases = {
            'NAME:[[霊夢]] = 博麗 霊夢': 'NAME:1 = 博麗 霊夢',
            'PRINTFORMDW %CALLNAME:[[莉格露]]%嘟起嘴巴': 'PRINTFORMDW %CALLNAME:27%嘟起嘴巴',
            'TRYCALL M_KOJO_COLOR_K[[莉莉Ｗ]]': 'TRYCALL M_KOJO_COLOR_K18',
            'TRYCALL M_KOJO_COLOR_K[[桑尼]]': 'TRYCALL M_KOJO_COLOR_K5',
            'CSTR:[[咲夜]]:処女喪失履歴 =': 'CSTR:15:処女喪失履歴 =',
            'SELECTCASE ABL:[[諏訪子]]:料理技能': 'SELECTCASE ABL:33:料理技能',
            'FOR LOCAL, 1, [[阿求]] + 1': 'FOR LOCAL, 1, 80 + 1',
            'WHILE !CFLAG:[[小鈴]]:1080': 'WHILE !CFLAG:70:1080',
            'SETBIT TCVAR:[[小鈴]]:359, 35': 'SETBIT TCVAR:70:359, 35',
            ';[[莉格露]]': ';27',
            'PRINTDL "[[莉格露]]画"': 'PRINTDL "27画"',
        }
        for source, expected in cases.items():
            self.assertEqual(resolve_conditional_renames(source, sym), expected)

    def test_ordered_unknown_and_legacy_stay_unchanged(self):
        sym = symbols()
        unknown = 'SIF CFLAG:[[さとり]]:現在位置 == 0'
        self.assertEqual(resolve_conditional_renames(unknown, sym), unknown)
        self.assertTrue(has_unresolved_rename(unknown))
        art = 'PRINTDL "O[[[..    .]]O"'
        self.assertEqual(resolve_conditional_renames(art, sym), art)
        self.assertFalse(has_unresolved_rename(art))
        legacy = symbols(ordered=False)
        for line in ('TRYCALL M_KOJO_COLOR_K[[莉莉Ｗ]]',
                     'PRINTDL "[[莉格露]]画"',
                     'SELECTCASE ABL:[[諏訪子]]:料理技能'):
            self.assertEqual(resolve_conditional_renames(line, legacy), line)

    def test_ordered_replaces_inside_conditional_and_comment_markers(self):
        sym = symbols()
        line = ';!; IF TALENT:[[莉格露]]:恋人 ;[[咲夜]]'
        self.assertEqual(resolve_conditional_renames(line, sym),
                         ';!; IF TALENT:27:恋人 ;15')

    def test_physical_rows_survive_binding_and_draft(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from dataclasses import replace
        from tools.n01.batch import Profile, Session
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'CSV').mkdir()
            (root / 'CSV/_Rename.csv').write_bytes(b'3,Blue\n')
            raw = (b'@SYSTEM_TITLE\n{\nLOCAL = [[Blue]] +\n 1\n}\nALIGNMENT CENTER\nDUMPRAND\n'
                   b'IF LOCAL\n[IF_DEBUG]\nPRINTL [[Blue]]\n[ENDIF]\nENDIF\nWAITANYKEY\n')
            (root / 'main.erb').write_bytes(raw)
            build = Session().build(root, replace(Profile.native_rules(), load_order='emuera-enumerated-v1'), native=True)
            unit, = build.files['main.erb']
            self.assertFalse(unit.issues)
            self.assertEqual(unit.ops[0].at.stop, raw.index(b'}') + 1)
            self.assertEqual(unit.ops[0].value.value.args, (3, 1))
            draft = build.draft('main.erb')
            self.assertIn('对齐 CENTER\n转储随机', draft)
            self.assertIn('等候任意键', draft)
            self.assertNotIn('[[Blue]]', draft)

    def test_multiple_and_partial_keys(self):
        values = {'甲': '5', '乙': '27'}
        line = 'A [[甲]] B [[甲]] C [[乙]] D [[甲子]]'
        self.assertEqual(ordered_renames(line, values),
                         'A 5 B 5 C 27 D [[甲子]]')

    def test_rename_table_keeps_only_ordered_numeric_rows(self):
        sym = Symbols(native=True)
        sym._rename_table(['3,Blue', '5,Wave', '1,Sky-2', '; note', '105,零宽'])
        self.assertEqual(list(sym.numeric_renames.items()),
                         [('Blue', '3'), ('Wave', '5'), ('Sky-2', '1'), ('零宽', '105')])
        bad = Symbols(native=True)
        bad._rename_table(['3,Blue', '3,Blue'])
        self.assertEqual(bad.numeric_renames, {})


if __name__ == '__main__':
    unittest.main()
