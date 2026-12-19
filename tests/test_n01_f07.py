import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.n01.batch import Profile, Session
from tools.n01.pack import _pack
from tools.n01.terms import BorrowedIntVector, BorrowedTextVector, calls


class OrderedParameterTests(unittest.TestCase):
    def build(self, body, header=''):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'test.erb').write_text('@SYSTEM_TITLE\n' + body, encoding='utf8')
            if header:
                (root / 'vars.erh').write_text(header, encoding='utf8')
            profile = replace(Profile.native_rules(), load_order='emuera-enumerated-v1')
            return Session().build(root, profile, native=True)

    def packet(self, build):
        self.assertFalse([(unit.name, i.code, i.at.line) for unit in build.files['test.erb'] for i in unit.issues])
        return json.loads(_pack(build))['units']

    def test_ordered_matrix_and_forwarding(self):
        build = self.build('''#DIM gid
CALL Paint(Gid, "Layer")
RETURN
@Paint(Handle, Caption, PosX=0, PosY=0, SizeX=0, SizeY=0, Tone="")
#DIM REF handle
#DIMS Caption
#DIM PosX
#DIM PosY
#DIM SizeX
#DIM SizeY
#DIMS Tone
#DIM Grid, 5, 5
VARSET Grid
Handle = 1
Handle ++
CALL Blend(Grid, Tone)
GDRAWSPRITE Handle, Caption, PosX, PosY, SizeX, SizeY, Grid:0:0
GDRAWSPRITE Handle, Caption, PosX, PosY, SizeX, SizeY, Cube:PosX:0:0
RETURN
@Blend(Cells, Tint)
#DIM REF Cells,,
#DIMS Tint
Cells:0:0 = 1
RETURN
''', '#DIM Cube, 3, 5, 5\n')
        root, paint, blend = self.packet(build)
        self.assertEqual(root['ops'][0]['value']['target'], 1)
        self.assertEqual(paint['params'][0]['dest']['bank'], paint['private'][0]['name'])
        self.assertEqual(blend['private'][0]['rank'], 2)
        self.assertEqual(paint['ops'][3]['value']['args'][0], {'type': 'BorrowedIntVector', 'bank': 'GRID'})
        for op, rank in zip(paint['ops'][4:6], [2, 3]):
            with self.subTest(rank=rank):
                self.assertEqual(len(op['value'][6]['indices']), rank)
        self.assertIn('REF Cells, 0, 0', build.draft('test.erb'))

    def test_method_and_local_borrow(self):
        build = self.build('''#DIM Seed
#DIM LimitN
IF RAND(100) < Pick(seed)
CALLF Shuffle(LOCAL, LimitN)
ENDIF
RETURN
@Pick(ValueIn)
#FUNCTION
#DIM REF ValueIn
RETURNF ValueIn
@Shuffle(Vec, Amount)
#FUNCTION
#DIM REF Vec
#DIM Amount
VARSET Vec, -1
Vec:0 = Amount
RETURNF 0
''')
        root, pick, shuffle = self.packet(build)
        methods = list(calls(build.files['test.erb'][0].ops))
        self.assertEqual([m.args[0] for m in methods], [BorrowedIntVector('SEED'), BorrowedIntVector('LOCAL')])
        self.assertEqual(root['ops'][1]['value']['target'], 2)
        self.assertIsNone(pick['params'][0]['default'])
        self.assertEqual(shuffle['ops'][1]['value']['dest']['bank'], 'Vec')
        self.assertIn('shuffle(LOCAL,', build.draft('test.erb'))

    def test_single_ordered_text_set(self):
        build = self.build('''#DIMS Lines, 50
#DIM Cursor
CALL PushLine(Lines, Cursor, "MixedCase")
RETURN
@PushLine(OutText, Used, LabelText)
#DIMS REF outtext, 0
#DIM REF USED
#DIMS LabelText
outTEXT:(used++) = %LabelText%_{USED}
RETURN
''')
        root, push = self.packet(build)
        self.assertEqual([v['type'] for v in root['ops'][0]['value']['args'][:2]],
                         ['BorrowedTextVector', 'BorrowedIntVector'])
        self.assertEqual([op['kind'] for op in push['ops']], ['text-store', 'return'])
        store = push['ops'][0]['value']
        self.assertEqual(store['dest']['indices'], [{'type': 'PostIncrementIndex', 'counter':
                         {'type': 'Slot', 'bank': 'Used', 'indices': [0]}}])
        self.assertEqual(store['value']['fragments'][-1]['bank'], 'Used')
        self.assertIn('OutText:(Used++)', build.draft('test.erb'))

    def test_ordered_form_ref_candidates(self):
        build = self.build('''#DIMS Rows, 42
#DIMS Shades, 42
CALLFORM Draw_%RESULTS%_{TFLAG:1}(Rows, Shades)
RETURN
@Draw_A_1(First, Second)
#DIMS REF First
#DIMS REF Second
First:0 = Value
RETURN
@Draw_B_2(First, Second)
#DIMS REF First
#DIMS REF Second
Second:0 = Value
RETURN
''')
        root = self.packet(build)[0]
        self.assertEqual(set(root['ops'][0]['value']['targets']), {1, 2})
        self.assertEqual(build.files['test.erb'][0].ops[0].value.args,
                         (BorrowedTextVector('Rows'), BorrowedTextVector('Shades')))
        self.assertIn('(Rows, Shades)', build.draft('test.erb'))

    def test_header_defaults_and_fixed_cells(self):
        build = self.build('''RETURN
@Labels(ARGS=marker, ARGS:1=EmptyTag, ARGS:2=UNICODE(0x2582), Digit=1, Cells:1="", Cells:2="Ok")
#FUNCTIONS
#DIM DYNAMIC digit
#DIMS Cells, 3
RETURNF Cells:2
@SlotPair(COLOR, color:1, FlagBit, Ｖ／Ａ)
#DIM Color, 2
#DIM FlagBit = 1
#DIM Ｖ／Ａ
IF !Ｖ／Ａ
PRINTFORM %ARGS,%
ENDIF
RETURN
@RoleCell(target)
RETURN
@SavedCell(SavedWidth)
RETURN
''', '#DIMS CONST Marker = "MixedCase"\n#DIMS CONST EmptyTag = ""\n#DIM SAVEDATA SavedWidth = 180\n')
        _, labels, pair, role, saved = self.packet(build)
        self.assertEqual([p['default']['text'] for p in labels['params'][:3]], ['MixedCase', '', '▂'])
        self.assertEqual([p['dest']['indices'] for p in pair['params'][:2]], [[0], [1]])
        self.assertEqual(role['params'][0]['dest']['bank'], 'TARGET')
        self.assertIsNone(role['params'][0]['default'])
        self.assertEqual(saved['params'][0]['dest']['bank'], 'SavedWidth')
        self.assertIn('MixedCase', build.draft('test.erb'))

    def test_many_refs(self):
        names = ['Param' + str(i) for i in range(19)]
        source = ('RETURN\n@Many(' + ', '.join(names) + ')\n'
                  + ''.join('#DIM REF ' + n + '\n' for n in names) + 'Param18 = Param0\nRETURN\n')
        unit = self.packet(self.build(source))[1]
        self.assertEqual([p['dest']['bank'] for p in unit['params']], names)

    def test_reject_invalid_actuals_and_destinations(self):
        for case, source in [
            ('explicit zero', '#DIM Buf\nCALLF Pick(Buf:0)\nRETURN\n@Pick(Vec)\n#FUNCTION\n#DIM REF Vec\nRETURNF Vec\n'),
            ('wrong rank', '#DIM Buf\nCALL Apply(Buf)\nRETURN\n@Apply(Grid)\n#DIM REF Grid,,\nRETURN\n'),
            ('missing ref', 'CALL Apply(3)\nRETURN\n@Apply(ARG, Grid)\n#DIM REF Grid\nRETURN\n'),
            ('wrong kind', '#DIMS Buf\nCALL Apply(Buf)\nRETURN\n@Apply(Vec)\n#DIM REF Vec\nRETURN\n'),
            ('post local', 'RETURN\n@Apply(Rows)\n#DIMS REF Rows\n#DIM Cursor\nRows:(Cursor++) = Value\nRETURN\n'),
            ('post append', 'RETURN\n@Apply(Rows, Cursor)\n#DIMS REF Rows\n#DIM REF Cursor\nRows:(Cursor++) += "x"\nRETURN\n'),
            ('ref default', 'RETURN\n@Apply(Rows=0)\n#DIM REF Rows\nRETURN\n'),
            ('wrong default', 'RETURN\n@Apply(ARG=UNICODE(0x2581))\nRETURN\n'),
            ('duplicate cell', 'RETURN\n@Apply(Col, COL:0)\n#DIM Col\nRETURN\n'),
            ('unproven pair', '#DIMS Rows\nCALLFORM Draw_%RESULTS%_{TFLAG:1}(Rows, Rows)\nRETURN\n@Draw_X_1(ARGS,ARGS:1)\nRETURN\n'),
        ]:
            with self.subTest(case=case):
                self.assertTrue(any(u.issues for u in self.build(source).files['test.erb']))
