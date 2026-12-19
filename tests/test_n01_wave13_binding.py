"""Wave-13 symbol, shared string vector and DIC binding checks."""
from collections import Counter
import unittest

from tools.n01.symbols import BUILTINS, PackageNames, Shared, Symbols, builtin_conflicts
from tools.n01.terms import (Builtin, Format, Method, SharedTextSlot, Slot, TextMethod,
                             expression, formatted, render)


SPAN = None


def tree_symbols(**overrides):
    values = dict(
        native=True, headers_known=True, engine_ordered=True, macro_names=set(),
        builtins=BUILTINS, methods={'dic_get', 'dic_remove', 'dic_containskey'},
        text_methods={'dic_get', 'dic_remove'},
        private={'店員番号': 1, 'リソースカウント': 1, '色合成': None},
        private_text={'色合成': '色合成'},
        shared={
            '路人子店員画像文字列': Shared('路人子店員画像文字列', 'str', 40, True, 'a', 1, second=6),
            '路人子素材色種別': Shared('路人子素材色種別', 'str', 7, True, 'a', 2),
        },
    )
    values.update(overrides)
    return Symbols(**values)


class Wave13BindingTests(unittest.TestCase):
    def test_shared_text_vectors_and_wire_compatibility(self):
        sym = Symbols(native=True, headers_known=True, macro_names=set())
        text = (
            '#DIMS 路人子素材色種別,7 = "瞳","服","肌","髪","耳","尾","乗"\n'
            '#DIMS CONST K17C_人形名 = "人形","上海","蓬莱"\n'
            '#DIM Disease_History = 0\n'
        ).encode('utf-8')
        sym.header('ERB/check.erh', text)
        self.assertEqual(sym.shared_decl('路人子素材色種別').kind, 'str')
        self.assertEqual(sym.shared_decl('路人子素材色種別').size, 7)
        self.assertTrue(sym.has_shared('k17c_人形名'))
        self.assertTrue(sym.readonly_integer('K17C_人形名'))
        self.assertEqual(sym.shared_decl('disease_history').name, 'Disease_History')
        self.assertFalse(sym.readonly_integer('Disease_History'))
        wire = sym.shared_decl('K17C_人形名').wire()
        self.assertNotIn('const_text', wire)
        self.assertNotIn('shared_const_text', wire)

    def test_case_insensitive_shared_slot_keeps_canonical_name(self):
        sym = tree_symbols()
        sym.header('ERB/check.erh', b'#DIM Disease_History = 0\n')
        value = expression('disease_history', sym, actual=True)
        self.assertEqual(value, Slot('Disease_History', (0,)))

    def test_dic_functions_are_user_methods_with_live_arguments(self):
        sym = tree_symbols()
        for name in ('DIC_GET', 'DIC_REMOVE', 'DIC_CONTAINSKEY'):
            self.assertNotIn(name, BUILTINS)
        cond = expression(
            'DIC_CONTAINSKEY(路人子店員画像文字列:店員番号:リソースカウント, '
            '@"%路人子素材色種別:(LOCAL:1)%色")', sym, actual=True, percent_field=True)
        self.assertIsInstance(cond, Method)
        self.assertEqual(cond.name, 'dic_containskey')
        call = formatted(
            '%DIC_GET(路人子店員画像文字列:店員番号:リソースカウント, '
            '@"%路人子素材色種別:(LOCAL:1)%色")%', sym)
        self.assertEqual(call.fragments[0].name, 'dic_get')
        self.assertIsInstance(call.fragments[0], TextMethod)
        remove = formatted('%DIC_REMOVE(路人子店員画像文字列:店員番号:3, "目瞳")%', sym)
        self.assertEqual(remove.fragments[0].name, 'dic_remove')
        self.assertIsInstance(remove.fragments[0], TextMethod)

    def test_fullwidth_question_method_identifier(self):
        sym = Symbols(native=True, headers_known=True, macro_names=set(),
                      builtins=BUILTINS, methods={'chapter_今何章？_k31'},
                      text_methods=frozenset())
        value = expression('CHAPTER_今何章？_K31()', sym, actual=True)
        self.assertEqual(value, Method('chapter_今何章？_k31', ()))
        pkg = PackageNames()
        raw = ('@CHAPTER_今何章？_K31()\n#FUNCTION\nRETURN 1\n').encode('utf-8')
        builtin_conflicts(raw, pkg, erb=True)
        self.assertEqual(pkg.labels['chapter_今何章？_k31'], 1)
        self.assertIn('chapter_今何章？_k31', pkg.integer)

    def test_findelement_equipname_and_const_text_vector(self):
        sym = tree_symbols(private={'表示部位': 23}, private_text={'表示部位': '表示部位'},
                           const_text={'表示部位'}, methods=frozenset(), text_methods=frozenset())
        value = expression('FINDELEMENT(EQUIPNAME, 表示部位:LOCAL)', sym, actual=True)
        self.assertIsInstance(value, Builtin)
        self.assertEqual(value.name, 'FINDELEMENT')
        self.assertIsInstance(value.args[0], SharedTextSlot)
        self.assertEqual(value.args[0].bank, 'EQUIPNAME')
        self.assertEqual(render(value), 'FINDELEMENT(EQUIPNAME:0, 表示部位:(LOCAL:0))')

    def test_private_matrix_cell_shape_remains_typed(self):
        sym = tree_symbols(private={'カラーマトリクス': (5, 5)},
                           methods=frozenset(), text_methods=frozenset())
        value = expression('カラーマトリクス:0:0', sym, actual=True)
        self.assertEqual(value, Slot('カラーマトリクス', (0, 0)))


if __name__ == '__main__':
    unittest.main()
