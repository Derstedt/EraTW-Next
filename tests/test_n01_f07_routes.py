import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.n01.batch import Profile, Session
from tools.n01.pack import _pack


class OrderedRoutes(unittest.TestCase):
    def build(self, body):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'test.erb').write_text('@SYSTEM_TITLE\n' + body, encoding='utf8')
            profile = replace(Profile.native_rules(), load_order='emuera-enumerated-v1')
            return Session().build(root, profile, native=True)

    def packet(self, body):
        build = self.build(body)
        self.assertFalse([(u.name, i.at.line, i.code) for u in build.files['test.erb'] for i in u.issues])
        units = json.loads(_pack(build))['units']
        build.draft('test.erb')
        return units

    def test_event_rows(self):
        root, *targets = self.packet('''TRYCALLFORM Ev%RESULTS%_K{NO:TARGET}_%ARGS:1%(ARGS:2, BeatTick(3), BeatTick(4))
TRYCALLFORM NoHit{LOCAL}(BeatTick(5))
RETURN
@EV_A_K3_Empty
RETURN
@Ev_A_K3_Part(ARGS,ARGS:1)
RETURN
@Ev_A_K3_Full(ARGS,ARG,ARG:1,ARG:2=7)
RETURN
@Ev_A_K3_Wrong(ARG)
RETURN
@BeatTick(ARG)
#FUNCTION
FLAG:3 += 1
RETURNF ARG
''')
        event, absent = [op['value'] for op in root['ops'][:2]]
        self.assertEqual([(a['target'], a['args']) for a in event['args'][1:]], [(5, [3]), (5, [4])])
        self.assertEqual({r['target']: r['steps'] for r in event['routes']}, {
            1: ['drop'] * 3, 2: ['pass', 'text', 'drop'],
            3: ['pass', 'pass', 'pass', 'default'], 4: None})
        self.assertEqual(targets[2]['params'][3]['default'], 7)
        self.assertEqual((absent['routes'], absent['args'][0]['target']), ([], 5))

    def test_default_rows(self):
        for name, first, second, arity in [
            ('Msg{SELECTCOM}', 'Msg0', 'Msg1(ARG)', 1),
            ('Info%RESULTS%_K{LOCAL}', 'Info_A_K1', 'Info_B_K2(ARG,ARG:1)', 2),
        ]:
            with self.subTest(name=name):
                root, *_ = self.packet(f'TRYCCALLFORM {name}\nCATCH\nWAIT\nENDCATCH\nRETURN\n'
                                       f'@{first}\nRETURN\n@{second}\nRETURN\n')
                self.assertEqual([o['kind'] for o in root['ops']],
                                 ['try-catch-form', 'catch', 'wait', 'end-catch', 'return'])
                self.assertEqual(root['ops'][0]['value']['routes'],
                                 [{'target': 1, 'steps': []}, {'target': 2, 'steps': ['default'] * arity}])

    def test_mixed_domain(self):
        root, writer, *_ = self.packet('''#DIMS Rows, 5
TRYCALLFORM Draw_%RESULTS%_{TFLAG:1}(rOWs)
RETURN
@Draw_A_1(Lines)
#DIMS REF Lines, 0
Lines:1 = marker
RETURN
@Draw_B_2(ARG)
RETURN
@Draw_C_3
RETURN
@Draw_D_4(ARGS)
RETURN
@Draw_E_5()
#FUNCTION
RETURNF 1
''')
        call = root['ops'][0]['value']
        self.assertEqual(call['args'], [{'type': 'BorrowedTextVector', 'bank': 'Rows'}])
        self.assertEqual({r['target']: r['steps'] for r in call['routes']},
                         {1: ['borrow'], 2: None, 3: ['drop'], 4: ['pass']})
        self.assertEqual(writer['ops'][0]['value']['dest']['bank'], 'Lines')

    def test_system_arrays(self):
        for bank, directive, kind in [('LOCAL', 'DIM', 'Int'), ('LOCALS', 'DIMS', 'Text'),
                                      ('TARGET', 'DIM', 'Int')]:
            with self.subTest(bank=bank):
                root, dest = self.packet(f'CALL Paint({bank.lower()}, 3)\nRETURN\n'
                                         f'@Paint(Rows, ARG, ARG:1=1000)\n#{directive} REF Rows\n'
                                         f'Rows:0 = {"done" if kind == "Text" else "ARG"}\nRETURN\n')
                self.assertEqual(root['ops'][0]['value']['args'],
                                 [{'type': f'Borrowed{kind}Vector', 'bank': bank}, 3])
                self.assertEqual(dest['params'][2]['default'], 1000)
                self.assertEqual(dest['ops'][0]['value']['dest']['bank'], 'Rows')

    def test_static_try_array_identity(self):
        for actual in ['buf', 'bUF:1']:
            with self.subTest(actual=actual):
                root, writer = self.packet(f'#DIM DYNAMIC Buf,2=0,0\nTRYCALL apply(2,{actual})\nRETURN\n'
                                           '@Apply(ARG, Vec, ARG:2=7)\n#DIM REF Vec\nVec = ARG\nRETURN\n')
                op = root['ops'][0]
                self.assertEqual((op['kind'], op['exact_target'], op['value']['target']), ('trycall', 'Apply', 1))
                self.assertEqual(op['value']['args'], [2, {'type': 'BorrowedIntVector', 'bank': 'BUF'}])
                self.assertEqual(writer['ops'][0]['value']['dest']['bank'], 'Vec')

    def test_reject_unproven(self):
        for call, error in [
            ('TRYCALLFORM Scan{LOCAL}\nRETURN\n@Scan1\nRETURN\n@Scan2(ARG)', 'arity'),
            ('TRYCJUMPFORM Skip%ARGS%{ARG}(1)\nCATCH\nENDCATCH\nRETURN\n@SkipX1(ARG,ARG:1)', 'arity'),
            ('CALL Apply(LOCALS)\nRETURN\n@Apply(Vec)\n#DIM REF Vec', 'argument-type'),
            ('CALL Apply(LOCAL:0)\nRETURN\n@Apply(Vec)\n#DIM REF Vec', 'ref-argument'),
            ('#DIM Buf,2\nTRYCALL Apply(Buf:LOCAL)\nRETURN\n@Apply(Vec)\n#DIM REF Vec', 'ref-argument'),
            ('#DIMS Rows,2\nTRYCALLFORM Pic{LOCAL}(Rows:0)\nRETURN\n@Pic1(Vec)\n#DIMS REF Vec', 'ref-argument'),
        ]:
            with self.subTest(call=call):
                build = self.build(call + '\nRETURN\n')
                self.assertIn(error, [i.code for i in build.files['test.erb'][0].issues])
