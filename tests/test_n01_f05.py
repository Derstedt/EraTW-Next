"""Ordered required procedure binding and strict author re-read."""
import json
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.pack import _pack


class RequiredDispatch(unittest.TestCase):
    def packet(self, source, **files):
        result = build({'a.erb': '@SYSTEM_TITLE\n' + source, **files})
        self.assertFalse([(u.name, i.at.line, i.code) for group in result.files.values()
                          for u in group for i in u.issues])
        result.draft('a.erb')
        return json.loads(_pack(result))['units']

    def test_ordered_numeric(self):
        for axis, bank in [('paGeNo', 'PageNo'), ('500 + TFLAG:50', 'TFLAG')]:
            with self.subTest(axis=axis):
                units = self.packet(f'RETURN\n@Show(PageNo)\n#DIM PageNo\nCALLFORM Stem_{{{axis}}}\nRETURN\n'
                                    '@sTEM_501\nRETURN 1\n@Stem_501\nRETURN 2\n')
                op = units[1]['ops'][0]
                self.assertEqual(op['kind'], 'call-form')
                prefix, value = op['value']['fragments']
                self.assertEqual(prefix, 'Stem_')
                if bank == 'TFLAG':
                    self.assertEqual((value['op'], value['args'][0]), ('+', 500))
                    value = value['args'][1]
                self.assertEqual(value['bank'], bank)
                self.assertEqual([u['name'] for u in units[2:]], ['sTEM_501', 'Stem_501'])

    def test_text_infix(self):
        units = self.packet('RETURN\n@Chooser(ARGS,ARG)\nCALLFORM Ui_%args%_Menu(Tick(ARG))\nRETURN\n'
                            '@UI_A_MENU(ARG)\nRETURN\n@ui_b_menu(ARG)\nWAIT\nRETURN\n'
                            '@Tick(ARG)\n#FUNCTION\nFLAG:1 += 1\nRETURNF ARG\n')
        op = units[1]['ops'][0]
        self.assertEqual(op['kind'], 'call-form-args')
        self.assertEqual(op['value']['form']['fragments'],
                         ['Ui_', {'type': 'Slot', 'bank': 'ARGS', 'indices': [0]}, '_Menu'])
        self.assertEqual([a['target'] for a in op['value']['args']], [4])

    def test_constant_target(self):
        root, *_ = self.packet('CALLFORM Pick{codekey}(LOCAL)\nRETURN\n@Pick2(ARG)\nRETURN\n'
                               '@pICK42(Vec)\n#DIM REF Vec\nVec:1 = 2\nRETURN\n',
                               **{'defs.erh': '#DIM CONST CodeKey = 42\n'})
        op = root['ops'][0]
        self.assertEqual((op['kind'], op['value']['target']), ('call', 2))
        self.assertEqual(op['value']['args'], [{'type': 'BorrowedIntVector', 'bank': 'LOCAL'}])

    def test_callback(self):
        for args, signature in [('Cells:LOCAL', 'ARGS'),
                                ('SUBSTRINGU(Cells:LOCAL,0,1), SUBSTRINGU(Cells:LOCAL,1)', 'ARGS,ARGS:1')]:
            with self.subTest(args=args):
                units = self.packet('CALL Visit("x", "sInk")\nRETURN\n@Visit(DataIn, CallbackName)\n'
                                    '#DIMS DataIn\n#DIMS CallbackName\n#DIMS Cells,4\n'
                                    f'CALLFORM %callbackname%, {args}\nRETURN\n@Sink({signature})\nRETURN\n'
                                    f'@Other({signature})\nRETURN\n')
                row = units[1]['ops'][0]['value']
                self.assertEqual((row['targets'], len(row['args'])), ([2], signature.count(',') + 1))
                self.assertEqual(row['form']['fragments'][0]['bank'], 'CallbackName')

    def test_rejections(self):
        for stmt, target in [('CALLFORM Ui_%ARGS%_Menu(ARG)', '@Ui_A_Menu(RefCell)\n#DIM REF RefCell\nRETURN'),
                             ('CALLFORM Ui_%ARGS%_Menu(ARG)', '@Ui_A_Menu(ARG)\n#FUNCTION\nRETURNF 1'),
                             ('CALLFORM Ui_%ARGS%_Menu(ARG)', '@Ui_A_Menu(ARGS)\nRETURN'),
                             ('CALLFORM Stem_{500 + RAND:5}', '@Stem_502\nRETURN'),
                             ('CALLFORM Stem_{PosN}', '@Other_1\nRETURN')]:
            with self.subTest(stmt=stmt, target=target):
                result = build({'a.erb': f'@SYSTEM_TITLE\n#DIM PosN\n{stmt}\nRETURN\n{target}\n'})
                self.assertTrue(unit(result).issues)
        for caller, change in [('', ''), ('CALL Visit(ARGS)\n', ''),
                               ('CALL Visit("Sink")\n', 'CbName = Other\n'),
                               ('CALL Visit("Missing")\n', '')]:
            with self.subTest(caller=caller, change=change):
                result = build({'a.erb': f'@SYSTEM_TITLE\n{caller}RETURN\n@Visit(CbName)\n#DIMS CbName\n'
                                f'{change}CALLFORM %CbName%, ARGS\nRETURN\n@Sink(ARGS)\nRETURN\n'})
                self.assertTrue(unit(result, 'Visit').issues)

    def test_procedure_readback(self):
        root, *_ = self.packet('''#DIM IdCell
#DIM CountCell
#DIM RowCells, 4
CALL Collect("list", IdCell, TARGET, CountCell)
CALL Collect("other", IdCell, RowCells, CountCell)
CALL Arrange("sort", TARGET, CountCell)
ARRAYSHIFT TARGET, 1, LOCAL:1
RETURN
@Collect(ModeName, IdCell, RowCells, CountCell)
#DIMS ModeName
#DIM REF IdCell
#DIM REF RowCells
#DIM REF CountCell
IdCell = 1
RowCells:0 = 2
CountCell = 3
RETURN
@Arrange(ModeName, RowCells, CountCell)
#DIMS ModeName
#DIM REF RowCells
#DIM CountCell
RowCells:0 = CountCell
RETURN
''')
        first, second, third = [op['value']['args'] for op in root['ops'][:3]]
        self.assertEqual([a['bank'] for a in first[1:]], ['IDCELL', 'TARGET', 'COUNTCELL'])
        self.assertEqual(second[2]['bank'], 'ROWCELLS')
        self.assertEqual([a['type'] for a in third], ['Literal', 'BorrowedIntVector', 'Slot'])

    def test_method_readback(self):
        root, *_ = self.packet('''#DIMS InputText
#DIMS DYNAMIC Pieces, 10
#DIM DYNAMIC Counts, 10
#DIM DYNAMIC UsedN
CALLF CountParts(InputText, Pieces, Counts, UsedN)
RETURN
@CountParts(Original, Pieces, Counts, UsedN)
#FUNCTION
#DIMS Original
#DIMS REF Pieces
#DIM REF Counts
#DIM REF UsedN
VARSET Pieces
VARSET Counts
SIF FINDELEMENT(Pieces, Original, 0, UsedN, 1) != -1
RETURNF 0
Pieces:UsedN '= Original
Counts:UsedN = 1
RETURNF UsedN
''')
        self.assertEqual([v['type'] for v in root['ops'][0]['value']['args']],
                         ['Slot', 'BorrowedTextVector', 'BorrowedIntVector', 'BorrowedIntVector'])

    def test_form_readback(self):
        units = self.packet('''RETURN
@Move(ActorNo)
#DIM ActorNo
#DIMS BufferName
TRYCALLFORM Move_{ActorNo}(3)
TRYCALLFORM Read_{ActorNo}(BufferName)
TRYCALLFORM Fill_{ActorNo}(BufferName)
RETURN
@Move_1(ARG, ARG:2)
RETURN
@Read_1(ARGS)
RETURN
@Fill_1(Rows)
#DIMS REF Rows
Rows:0 = x
RETURN
''')
        move, read, write = [op['value'] for op in units[1]['ops'][:3]]
        self.assertEqual(move['routes'], [{'target': 2, 'steps': ['pass', 'default']}])
        self.assertEqual([r['args'][0]['type'] for r in (read, write)], ['Slot', 'BorrowedTextVector'])

    def test_formatted_argument_readback(self):
        root, *_ = self.packet(r"""#DIM DeltaN
LOCALS = \@ ARGS:1 != "" ? (%ARGS:1%) # \@
CALL Mark(@"%ARGS%\@ DeltaN > 0 ? up # down \@{ABS(DeltaN)}",2,1)
CALL Mark(@"        \\{DeltaN}",2,1)
RETURN
@Mark(ARGS,ARG,ARG:1)
RETURN
""")
        self.assertEqual([o['value']['target'] for o in root['ops'] if o['kind'] == 'call'], [1, 1])

    def test_indexed_parameter_readback(self):
        _, labels, amount = self.packet("""RETURN
@Labels(LabelText:1,EnabledN:1,LabelText:2,EnabledN:2)
#DIMS LabelText,3
#DIM EnabledN,3
SIF EnabledN:1
PRINTFORM %LabelText:1%
RETURN
@Amount(num, Th:0, Th:1, Th:2)
#FUNCTION
#DIM Th,3
#DIM num
FOR LOCAL,0,3
SIF num <= Th:LOCAL || !Th:LOCAL
RETURNF num
NEXT
RETURNF num
""")
        for u, indices in [(labels, [1, 1, 2, 2]), (amount, [0, 0, 1, 2])]:
            with self.subTest(name=u['name']):
                self.assertEqual([p['dest']['indices'][0] for p in u['params']], indices)
