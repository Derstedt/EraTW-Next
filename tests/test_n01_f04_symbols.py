"""F04: declaration evidence, scoped lookups and import-only normalization."""
import unittest

from tools.n01.symbols import BUILTINS, PackageNames, Symbols, builtin_conflicts, canonical_key
from tools.n01.terms import (Index, Method, SharedTextSlot, Slot, TextMethod, expression,
                             formatted, resolve_conditional_renames)


class F04SymbolTests(unittest.TestCase):
    def headers(self, *sources):
        sym = Symbols(native=True, engine_ordered=True, macro_names=set(), builtins=BUILTINS)
        names = PackageNames()
        for source, text in enumerate(sources):
            raw = text.encode()
            builtin_conflicts(raw, names)
            sym.header(f'{source}.erh', raw, source=source, strict=True)
        sym.resolve_time_macros(names, set(), strict=True)
        return sym

    def test_keys_and_scopes(self):
        for word, expected in [('sIf', 'SIF'), ('strFind', 'STRFIND'), ('霧a', '霧A'),
                               ('ßx', 'ßX'), ('ﬀi', 'ﬀI'), ('海\u200b岸', '海\u200b岸')]:
            with self.subTest(word=word):
                self.assertEqual(canonical_key(word), expected)
        names = PackageNames()
        builtin_conflicts(b'@RaIn\n#FUNCTION\n@rain\n#FUNCTION', names, erb=True)
        self.assertEqual(names.labels['rain'], 2)
        self.assertNotIn('rain', names.methods(set()))
        sym = self.headers('#dIm\u3000coNst _Limit = 013\n#DEFINE Slot_N 4\n#dim Savedata Ledger, 2')
        for token, value in [('_limit', 13), ('_LIMIT', 13), ('sLoT_n', 4)]:
            with self.subTest(token=token):
                self.assertEqual(expression(token, sym), value)
        self.assertEqual(expression('ledger:1', sym), Slot('Ledger', (1,)))
        sym.private.update(_LIMIT=1, LEDGER=1)
        self.assertIsNone(sym.constant('_Limit'))
        self.assertIsNone(sym.shared_decl('LEDGER'))
        sym.private.clear()
        self.assertEqual(sym.shared_decl('ledger').wire()['name'], 'Ledger')
        self.assertTrue(sym.shared_decl('LEDGER').save)
        sym = self.headers('#define Dawn time:5\n#DEFINE Height 12')
        self.assertEqual(sym.macro('daWN', clock=True).number, 5)
        self.assertEqual(expression('DAWN', sym), Slot('TIME', (5,)))
        self.assertIsNone(sym.constant('Dawn'))
        sym.private.update(DAWN=1, HEIGHT=1)
        self.assertIsNone(sym.macro('Dawn', clock=True))
        self.assertIsNone(sym.macro('height'))

    def test_header_families(self):
        for header, query, expected in [
                ('#DIM CONST MaxSelect = 3, ; comment', 'maxselect', 3),
                ('#DIM CONST _Dic_Max = 200', '_DIC_MAX', 200),
                ('#DIM CONST Color = 0xFF00', 'color', 65280)]:
            with self.subTest(header=header):
                self.assertEqual(self.headers(header).constant(query), expected)
        for header, token, shape in [
                ('#dims _List_Element, _List_Max', '_LIST_ELEMENT', ('str', 100, None, False, False)),
                ('#DIM SAVEDATA Store, MaxId, 32', 'store', ('int', 200, 32, True, False)),
                ('#Dim savedata GLOBAL Bonus, 10', 'bonus', ('int', 10, None, True, True)),
                ('#DIM GLOBAL SAVEDATA Bonus, 10', 'bonus', ('int', 10, None, True, True)),
                ('#DIMS Pictures, 40, 6', 'pictures', ('str', 40, 6, False, False))]:
            with self.subTest(header=header):
                sym = self.headers(header, '#DIM CONST _LIST_MAX = 100\n#DIM CONST MAXID = 200')
                decl = sym.shared_decl(token)
                self.assertEqual((decl.kind, decl.size, decl.second, decl.save, decl.global_save), shape)
                self.assertEqual((decl.source, decl.line), (0, 1))
                self.assertNotIn('#DIM', str(decl.wire()))
        for header, expected in [
                ('{\n#DIMS CONST Labels = "MiXeD",\n";a+b,c"\n}', ('MiXeD', ';a+b,c')),
                ('{\n#DIMS CONST Labels = "Blue"\n + "Sky"\n}', ('BlueSky',)),
                ('#DIMS CONST Labels = "A;B" ; tail', ('A;B',))]:
            with self.subTest(header=header):
                decl = self.headers(header).shared_decl('labels')
                self.assertEqual((decl.const_strings, decl.line), (expected, 1))

    def test_dic_arguments_from_declarations_not_preseeded_slots(self):
        sym = self.headers('#DIMS Colors,7 = "瞳","服","肌","髪","耳","尾","乗"\n#DIMS Pictures,40,6')
        sym.private = {'ROW': 1, 'COL': 1}
        sym.methods = {'dic_containskey', 'dic_get', 'dic_remove'}
        sym.text_methods = {'dic_get', 'dic_remove'}
        self.assertEqual(sym.shared_decl('colors').initial_strings[3], '髪')
        for method, kind in [('Dic_ContainsKey', Method), ('DIC_GET', TextMethod), ('Dic_Remove', TextMethod)]:
            with self.subTest(method=method):
                source = method + '(pICTURES:ROW:COL, @"%cOLORS:(LOCAL:1)%色")'
                call = (formatted('%' + source + '%', sym).fragments[0] if kind is TextMethod else
                        expression(source, sym, actual=True, percent_field=True))
                self.assertIs(type(call), kind)
                self.assertEqual(call.name, method.casefold())
                self.assertEqual(call.args[0], SharedTextSlot('Pictures', (Index(Slot('ROW', (0,))),
                                                                          Index(Slot('COL', (0,))))))
                self.assertEqual(call.args[1].args[0], SharedTextSlot('Colors', (Index(Slot('LOCAL', (1,))),)))
                self.assertNotIn('@"', repr(call))

    def test_invalid_boundaries_are_not_defaulted(self):
        for header in ['#DIM Savedata Bank, Unknown, 32', '#DEFINE NRows 4\n#DIM Grid, NRows',
                       '#DIM CONST Rows = 0\n#DIM Grid, Rows', '#DIM CONST Rows = 3\n#DIM Grid, Rows, 99999',
                       '#DIMS CONST Names = "a" + Change()', '#DIMS Names = @"%ARGS%"',
                       '#DIM CONST NRows = 3,,', '#DIM Savedata Data\n#DIM DATA',
                       '#DIM CONST Rows = 7\n#DIM CONST rows = 8']:
            with self.subTest(header=header), self.assertRaises(ValueError):
                self.headers(header)
        volatile = self.headers('#DIM GLOBAL Volatile').shared['Volatile']
        self.assertEqual((volatile.global_save, volatile.save, volatile.size), (True, False, 1))

    def test_role_requires_csv_identity_and_explicit_rename(self):
        character = '番号,49,\n名前,古明地 覚,\n呼び名,覚,\n'
        condition = 'SIF !CFLAG:[[さとり]]:3 && Check([[さとり]])'
        for table, row, duplicate, expected in [
                ('49 , 覚', character, False, '49'), ('49,覚\n17,さとり', character, False, '17'),
                ('49,覚', '', False, None), ('48,覚', character, False, None),
                ('49,覚', character.replace('古明地 覚', '別人'), False, None),
                ('49,覚', character, True, None), ('49,覚\n49,覚', character, False, None)]:
            with self.subTest(table=table, row=row, duplicate=duplicate):
                sym = Symbols(native=True, engine_ordered=True)
                sym.table('CSV/_Rename.csv', table.encode())
                sym.table('CSV/Chara/Chara49 さとり.csv', row.encode())
                if duplicate:
                    sym.table('CSV/Chara/Chara49 Other.csv', b'\xe7\x95\xaa\xe5\x8f\xb7,49,')
                sym.resolve_time_macros(PackageNames(), set(), strict=True)
                self.assertEqual(resolve_conditional_renames(condition, sym),
                                 condition.replace('[[さとり]]', expected) if expected else condition)
                if expected == '49':
                    for line in ('PRINTDL "[[o]]"', 'SIF ARGS == "[[さとり]]"', 'SIF 0 ; [[さとり]]',
                                 'SIF name[[さとり]] == 1', '@Entry[[さとり]]'):
                        self.assertEqual(resolve_conditional_renames(line, sym), line)
