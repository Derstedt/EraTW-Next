"""Ordered native text fields, string operands and their public wire contract."""
import json
import unittest

from tests.n01_proof import declared_line
from tests.test_n01_f09_arrays import build, unit
from tools.n01.batch import Profile
from tools.n01.pack import _pack
from tools.n01.terms import ConditionalText, CsvText, Format, Index, Literal, Slot


class OrderedForms(unittest.TestCase):
    def compile(self, body, more='', header=''):
        files = {'a.erb': '@SYSTEM_TITLE\n' + body + '\nRETURN\n' + more}
        if header:
            files['a.erh'] = header
        result = build(files)
        self.assertFalse([(u.name, e.code, e.at.line) for u in result.files['a.erb'] for e in u.issues])
        result.draft('a.erb')
        return unit(result), json.loads(_pack(result))['units']

    def test_native_parts(self):
        root, wire = self.compile('PRINTFORMW %gamebase_year% {COUNT%10,1}\\%\n'
                                  'PRINTFORMLC %callname:LOCAL + LOCALS,15,lEfT%{ABS(LOCAL),2,RIGHT}\n'
                                  'PRINTFORML %"." * (LOCAL / 10 % 3 + 1), 5, LEFT% {1,LOG10(LOCAL)+1}')
        self.assertEqual([o.kind for o in root.ops[:4]], ['format', 'newline', 'wait', 'format-lc'])
        first, _, _, columns, row = [o['value'] for o in wire[0]['ops'][:5]]
        self.assertEqual(first['fragments'][0]['bank'], 'GAMEBASE_YEAR')
        self.assertEqual(first['fragments'][2]['value']['op'], '%')
        self.assertEqual(first['fragments'][-1], '%')
        for part, kind, align in zip(columns['fragments'], ['PaddedText', 'PaddedInteger'], ['LEFT', 'RIGHT'], strict=True):
            with self.subTest(kind=kind):
                self.assertEqual((part['type'], part['align']), (kind, align))
        self.assertEqual(row['fragments'][0]['value']['op'], '*')
        self.assertEqual(row['fragments'][-1]['width']['args'][0]['name'], 'LOG10')

    def test_arrays_and_conditional(self):
        root, _ = self.compile('#DIMS DYNAMIC ChildText, 10 * Capacity + 1\n'
                               'PRINTFORML %childtext:LOCAL% %EXNAME:(LOCAL:2)%{EX:ARG:(LOCAL:2)}\n'
                               'PRINTFORM %ChildNames:44:LOCAL,15,LEFT% \\@ LOCAL ? 女 # 男 \\@\n'
                               'PRINTFORM %\\@ ARG ? # %UNICODE(0x3000)% \\@%',
                               header='#DIM CONST Capacity = 2\n#DIMS CHARADATA SAVEDATA ChildNames,11\n')
        self.assertEqual(root.private[0].size, 21)
        self.assertEqual(root.ops[0].value.fragments[0].bank, 'ChildText')
        self.assertEqual(root.ops[0].value.fragments[2].indices, (Index(Slot('LOCAL', (2,))),))
        name, sep, guard = root.ops[2].value.fragments
        self.assertEqual((name.value.bank, name.value.indices[0], sep), ('ChildNames', 44, ' '))
        self.assertIsInstance(guard, ConditionalText)
        self.assertEqual((guard.yes, guard.no), ('女', '男'))
        self.assertEqual(root.ops[3].value.fragments[0].no, Format((Literal('　'),)))

    def test_method_values(self):
        _, wire = self.compile('PRINTFORM %TOSTR(Score("Key",LOCAL)),2% %Caption(LOCAL),16,LEFT%\n'
                               'PRINTFORM %Icons:Score("More",ARG)%',
                               '@Score(ARGS,ARG)\n#FUNCTION\nRETURNF ARG\n'
                               '@Caption(ARG:0,ARG:1=0)\n#FUNCTIONS\nRETURNF TOSTR(ARG)\n',
                               '{\n#DIMS CONST Icons,2 = "?",\n@"%UNICODE(0x2660)%"\n}\n')
        row = wire[0]['ops'][0]['value']['fragments']
        self.assertEqual(row[0]['value']['args'][0]['target'], 1)
        self.assertEqual((row[2]['value']['target'], row[2]['value']['args'][1]), (2, 0))
        self.assertEqual(json.dumps(wire[0]).count('"target": 1'), 2)

    def test_buttons(self):
        for raw, expected in [('4', 4), ('"444"', Literal('444'))]:
            with self.subTest(raw=raw):
                root, _ = self.compile('#DIMS CONST MenuText,2 = "甲","乙"\n'
                                       'PRINTBUTTON @"[4] %menutext:((LOCAL-1+2)%2),10%　", ' + raw)
                button = root.ops[0].value
                self.assertEqual(button.value, expected)
                prefix, field, suffix = button.text.fragments
                self.assertEqual((prefix, suffix, field.value.bank), ('[4] ', '　', 'MenuText'))
                self.assertEqual(field.value.indices[0].value.op, '%')

    def test_calls(self):
        _, wire = self.compile('CALL TakeText(@"%LabelFor(LOCAL)%[{LOCAL,3}]", LOCAL)\n'
                               'CALL TakeText(@"┃%@"{Z:1}",7%/ms┃", Y:3+4)\n'
                               'TRYCALL OptionalText(@"%CALLNAME:ARG%{CFLAG:ARG:1,3,RIGHT}",20)',
                               '@TakeText(ARGS,ARG)\nRETURN\n@LabelFor(ARG)\n#FUNCTIONS\nRETURNF TOSTR(ARG)\n')
        one, two, missing = [o['value'] for o in wire[0]['ops'][:3]]
        self.assertEqual(one['args'][0]['fragments'][0]['target'], 2)
        self.assertEqual(two['args'][0]['fragments'][1]['width'], 7)
        self.assertIsNone(missing['target'])
        self.assertEqual(missing['args'][0]['fragments'][1]['value']['bank'], 'CFLAG')
        self.assertEqual(missing['args'][1], 20)

    def test_text_consumers(self):
        root, wire = self.compile('LOCALS = [%LOCALS,3,RIGHT%] - %CALLNAME:ARG,15,LEFT%\n'
                                  'LOCALS \'= @"[{LOCAL,3}] %ITEMNAME:(LOCAL),16,LEFT%"\n'
                                  'LOCALS += @"{DAY,3,RIGHT}日"\n'
                                  'HTML_PRINT @"<b>[%RESULTS:0,30,RIGHT%]</b>"\n'
                                  'PRINTFORM %"%CALLNAME:MASTER% 不作插值",72,LEFT%\n'
                                  'PRINTFORM %Heading(LOCAL)%',
                                  '@Heading(ARG)\n#FUNCTIONS\nRETURNF @"<b>" + @"[{ARG,ARG:1}]" + "</b>"\n')
        self.assertEqual([o.kind for o in root.ops[:4]], ['text-store', 'string-store', 'append-text', 'html-print'])
        self.assertEqual(root.ops[4].value.fragments[0].value, Literal('%CALLNAME:MASTER% 不作插值'))
        self.assertIn('PaddedInteger', json.dumps(wire[1]))

    def test_csv(self):
        for column, expected in [('LOCAL', Slot('LOCAL', (0,))), ('3', 3)]:
            with self.subTest(column=column):
                root, _ = self.compile(f'SIF CSVCSTR(59,{column}) != ""\nPRINTFORML %csvcstr(59,{column},)%')
                self.assertEqual(root.ops[1].value.fragments[0], CsvText(59, expected))

    def test_refuse(self):
        root, _ = self.compile('PRINTFORM %{CFLAG:99:1001}%')
        self.assertEqual(root.ops[0].kind, 'format')
        self.assertEqual(root.ops[0].value, Format((Slot('CFLAG', (99, 1001)),)))
        for text in ['%ARGS', '%{CFLAG:ARG:1001}%', '%LOCAL,2%', '{ARGS,5}', '{LOCAL,4097}',
                     '%ARGS,4,center%', '%CSVCSTR(1,LOCAL,1)%', '%UnknownCaption(LOCAL),4%']:
            with self.subTest(text=text):
                self.assertTrue(unit(build({'a.erb': '@SYSTEM_TITLE\nPRINTFORM ' + text + '\nRETURN\n'})).issues)
        self.assertTrue(unit(build({'a.erb': '@SYSTEM_TITLE\nPRINTFORM {COUNT%10,1}\nRETURN\n'},
                                   Profile.native_rules())).issues)


class UnicodeHeaderProof(unittest.TestCase):
    def test_constant_values(self):
        row = dict(name='Icons', kind='str', size=2, second=None, chara=False, save=False,
                   source=0, line=1, const_strings=('?,', '♠'))
        source = '#DIMS CONST Icons,2 = "?,", @"%UNICODE(0x2660)%"'
        declared_line(source, row, {})
        for replacement in ('0x2661', '0x2660+0'):
            with self.subTest(replacement=replacement), self.assertRaises(ValueError):
                declared_line(source.replace('0x2660', replacement), row, {})
