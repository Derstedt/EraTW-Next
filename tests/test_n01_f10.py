"""Ordered SET: keep the bound variable and let the host perform each read."""
import json
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.pack import _pack
from tools.n01.terms import Builtin, Expr, Index, Method, Slot


class OrderedStores(unittest.TestCase):
    def packet(self, body, suffix='', **files):
        result = build({'a.erb': '@SYSTEM_TITLE\n' + body + '\nRETURN\n' + suffix, **files})
        self.assertFalse([(u.name, i.code, i.at.line) for u in result.files['a.erb'] for i in u.issues])
        wire = json.loads(_pack(result))['units']
        result.draft('a.erb')
        return unit(result).ops, wire

    def test_method_axis(self):
        for statement, bank, table, operator in [
            ('ITEM:(LookupKey(PlantType:ARG)) += LOCAL', 'ITEM', 'PlantType', '+='),
            ('sales:lookupkey(FLAG:2) += LOCAL', 'Sales', 'FLAG', '+='),
            ('Sales:LookupKey(FLAG:2) = MAX(0, Sales:LookupKey(FLAG:2) - LOCAL)', 'Sales', 'FLAG', '=')]:
            with self.subTest(statement=statement):
                ops, wire = self.packet(statement, '@LookupKey(ARG)\n#FUNCTION\nRETURNF ARG % 10\n',
                                        **{'a.erh': '#DIM SAVEDATA PlantType, 5\n#DIM SAVEDATA Sales, 50\n'})
                store = ops[0].value
                self.assertEqual((ops[0].kind, store.dest.bank, store.operator), ('store', bank, operator))
                axis = store.dest.indices[0].value
                self.assertIs(type(axis), Method)
                self.assertEqual(axis.args[0].bank, table)
                target = wire[0]['ops'][0]['value']['dest']['indices'][0]['value']['target']
                self.assertEqual(wire[target]['name'], 'LookupKey')

    def test_plain_axes(self):
        for statement, expected in [('ITEM:ReadKey() = 99', Method),
                                    ('SeenCell:FINDELEMENT(TARGET, TFLAG:1, 1) = 1', Builtin)]:
            with self.subTest(statement=statement):
                ops, _ = self.packet('#DIM SeenCell, 200\n' + statement,
                                     '@ReadKey()\n#FUNCTION\nRETURNF 1\n')
                self.assertIs(type(ops[0].value.dest.indices[0].value), expected)

    def test_native_update(self):
        for statement, bank, operator in [
            ('TCVAR:ARG:354 += (TIME:0 - TCVAR:ARG:357) * (RAND:20 + 1)', 'TCVAR', '+='),
            ('Dirt:(LOCAL:1) += RAND:500 + Dirt:(LOCAL:1)/10', 'Dirt', '+='),
            ('ABL:ARG:2 += RAND:3 + LevelCell * 4', 'ABL', '+='),
            ('DOWNBASE:MASTER:1 += (3+RAND:5)*50', 'DOWNBASE', '+='),
            ('Bonus:ARG:LevelCell -= ReadCost(Bonus:ARG:LevelCell) * 10000000000000', 'Bonus', '-='),
            ('ITEM:(LevelCell:0) -= ARG:1 * ReadCost(ARG)', 'ITEM', '-='),
            ('ITEM:LevelCell --', 'ITEM', '-='),
            ('TCVAR:MASTER:4 += ReadCost(LOCAL)', 'TCVAR', '+=')]:
            with self.subTest(statement=statement):
                ops, _ = self.packet('#DIM LevelCell\n' + statement, '@ReadCost(ARG)\n#FUNCTION\nRETURNF ARG\n',
                                     **{'a.erh': '#DIM SAVEDATA Dirt, 20\n#DIM CHARADATA SAVEDATA Bonus, 101\n'})
                self.assertEqual((ops[0].kind, ops[0].value.dest.bank, ops[0].value.operator),
                                 ('store', bank, operator))
                self.assertTrue(any(type(i) is not int for i in ops[0].value.dest.indices))

    def test_spelling(self):
        for statement, bank, operator in [
            ('FLAG:￥人気 = RAND(1, 10)', 'FLAG', '='), ('TALENT:MASTER:開朗／阴郁 = -1', 'TALENT', '='),
            ('CFLAG:項目・回数 += LOCAL', 'CFLAG', '+='), ('増加_１％ = 4700', '増加_１％', '='),
            ('『位置』 = 増加_１％ + LOCAL', '『位置』', '='), ('TCVAR:97:142 == 0', 'TCVAR', '='),
            ('TFLAG:951 == 1', 'TFLAG', '='), ('GridMask:LOCAL &= ~MaskBits', 'GridMask', '&='),
            ('FLAG:999 &= ~(15 << 5)', 'FLAG', '&='), ('TCVAR:352 &= 1p0', 'TCVAR', '&=')]:
            with self.subTest(statement=statement):
                ops, _ = self.packet('#DIM 増加_１％\n#DIM 『位置』\n' + statement,
                                     **{'CSV/Flag.csv': '837,￥人気\n', 'CSV/Talent.csv': '24,開朗／阴郁,\n',
                                        'a.erh': '#DIM CONST 項目・回数 = 1002\n#DIM CONST MaskBits = 4\n#DIM GridMask, 20\n'})
                self.assertEqual((ops[0].value.dest.bank, ops[0].value.operator), (bank, operator))

    def test_text_frame(self):
        ops, wire = self.packet('#DIMS DYNAMIC CaptionCell = ""\ncaptioncell \'= CaptionCell + "_2"')
        self.assertEqual(wire[0]['private'][0]['initial'], [''])
        self.assertTrue(wire[0]['private'][0]['dynamic'])
        self.assertEqual((ops[0].kind, ops[0].value.dest.bank), ('string-store', 'CaptionCell'))

    def test_aliased_list(self):
        # All source cells must still be live when the single native list SET starts.
        ops, wire = self.packet('RESULT = TOINT(LOCALS:1), RESULT:0 - 6, EXPLV:(LOCAL)')
        self.assertEqual(ops[0].kind, 'integer-list-store')
        self.assertEqual(ops[0].value[1][1], Expr('-', (Slot('RESULT', (0,)), 6)))
        self.assertEqual([x['type'] for x in wire[0]['ops'][0]['value'][1]], ['Builtin', 'Expr', 'Slot'])
        for line in ['RowBank:1:0 = 1, 2, 3', 'RowBank:2:0 = 1, 2', 'RowBank:1:0 = 1, RAND:3']:
            with self.subTest(line=line):
                result = build({'a.erb': '@SYSTEM_TITLE\n' + line + '\nRETURN\n', 'a.erh': '#DIM RowBank, 2, 2\n'})
                self.assertTrue(unit(result).issues)

    def test_lifecycle(self):
        ops, _ = self.packet('ADDCHARA 0\nDELCHARA CHARANUM - 1')
        self.assertEqual([(o.kind, o.value) for o in ops[:2]], [
            ('add-character', 0), ('delete-character', Expr('-', (Slot('CHARANUM', ()), 1)))])

    def test_columns(self):
        for source, bank, pair in [('CVARSET CFLAG, 403', 'CFLAG', (403, 0)),
                                   ('CVARSET SavedRow', 'SavedRow', (0, 0)),
                                   ('CVARSET CFLAG, ColumnCell, ValueCell', 'CFLAG',
                                    (Slot('COLUMNCELL', (0,)), Slot('VALUECELL', (0,))))]:
            with self.subTest(source=source):
                ops, _ = self.packet('#DIM ColumnCell\n#DIM ValueCell\n' + source,
                                     **{'a.erh': '#DIM CHARADATA SavedRow, 1\n'})
                self.assertEqual(ops[0].value, (Slot(bank, ('TARGET', 0)), *pair))

    def test_current_row(self):
        ops, _ = self.packet('VARSET SavedRow\nLOCAL = SUMCARRAY(SavedRow)',
                             **{'a.erh': '#DIM CHARADATA SAVEDATA SavedRow, 35\n'})
        self.assertEqual((ops[0].kind, ops[0].value.dest.indices), ('fill-row', (Index(Slot('TARGET', (0,))), 0)))
        self.assertEqual(ops[1].value.value, Builtin('SUMCARRAY', (Slot('SavedRow', ('TARGET', 0)),)))

    def test_refuse(self):
        for bad in ['ITEM:(RAND:4) += LOCAL', 'CVARSET FLAG, 1', 'CVARSET CFLAG, "bad"',
                    'CHARANUM += LOCAL', 'DELCHARA CHARANUM + 1', 'ADDCHARA -1',
                    'TFLAG:951 === 1', 'FLAG:￥不存在 = 0', 'ITEM:(KeyCell(ARG)) += LOCAL']:
            with self.subTest(bad=bad):
                result = build({'a.erb': '@SYSTEM_TITLE\n' + bad + '\nRETURN\n@KeyCell(ARG)\n#FUNCTION\nRETURNF ARG\n'})
                self.assertTrue(unit(result).issues)
        for line in ['PRINTSINGLEFORMS "== %ARGS% "', 'DATAFORM a == b']:
            with self.subTest(line=line):
                result = build({'a.erb': '@SYSTEM_TITLE\n' + line + '\nRETURN\n'})
                self.assertEqual(unit(result).issues[0].code, 'unsupported-output')
