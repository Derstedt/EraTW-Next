import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.n01.batch import Profile, Session
from tools.n01.pack import _pack


class OrderedTransferTests(unittest.TestCase):
    def build(self, source, ordered=True):
        profile = Profile.native_rules()
        if ordered:
            profile = replace(profile, load_order='emuera-enumerated-v1')
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'main.erb').write_text('@SYSTEM_TITLE\nRETURN\n' + source, encoding='utf8')
            return Session().build(root, profile, native=True)

    def packet(self, build):
        self.assertFalse([(u.name, i.code, i.at.line) for u in build.files['main.erb'] for i in u.issues])
        return json.loads(_pack(build))['units']

    def test_select_wait_and_loop_exit(self):
        build = self.build('''@Play(ARG)
#DIM Delay, 3 = 8, 12, 16
SELECTCASE ARG
CASE 0
GOTO sKip2
CASE 1
FOR COUNT, 0, 3
TWAIT (Delay:COUNT), 0
FLAG:2 += 1
SIF RESULT
GOTO SKIP2
NEXT
$Skip2
PRINTL sKip2
CASE 2
GOTO skip2
ENDSELECT
RETURN
''')
        ops = self.packet(build)[1]['ops']
        self.assertEqual([(o['value'], o['at'][0]) for o in ops if o['kind'] == 'local-edge'],
                         [('Skip2', 7), ('Skip2', 13), ('Skip2', 18)])
        self.assertEqual([o['value'] for o in ops if o['kind'] == 'local-point'], ['Skip2'])
        self.assertEqual([o['kind'] for o in ops if o['kind'] in ('select', 'for', 'timed-wait', 'store', 'next')],
                         ['select', 'for', 'timed-wait', 'store', 'next'])
        wait, = [o['value'] for o in ops if o['kind'] == 'timed-wait']
        self.assertEqual(wait[0]['indices'][0]['value'], {'type': 'Slot', 'bank': 'COUNT', 'indices': [0]})
        self.assertIn('sKip2', build.draft('main.erb'))

    def test_parent_identity(self):
        for label in ['Again', '「12_A」段', '入力＿再開']:
            with self.subTest(label=label):
                units = self.packet(self.build(''.join(
                    f'@{name}(ARG)\n#FUNCTION\nSELECTCASE ARG\nCASE 1\nGOTO {label.lower()}\n'
                    f'CASEELSE\n${label}\nRETURNF 1\nENDSELECT\nRETURNF 0\n' for name in ('Alpha', 'Beta'))))
                for unit in units[1:]:
                    self.assertEqual([(o['kind'], o['value']) for o in unit['ops'] if o['kind'].startswith('local-')],
                                     [('local-edge', label), ('local-point', label)])

    def test_restart_state(self):
        for header, start, end in [('COM400', 'DO', 'LOOP 0'), ('Work', 'FOR COUNT, 0, 2', 'NEXT'),
                                   ('Work', 'REPEAT 2', 'REND')]:
            with self.subTest(header=header, start=start):
                build = self.build(f'@{header}\n$Read\n{start}\nINPUT\nTRYCALL Missing\nSELECTCASE RESULT\n'
                                   'CASE 1\nFLAG:0 += 1\nRESTART\nCASE 2\nGOTO read\nENDSELECT\n' + end + '\nRETURN\n')
                ops = self.packet(build)[1]['ops']
                self.assertEqual([o['kind'] for o in ops][2:-2],
                                 ['input-int', 'trycall', 'select', 'case', 'store', 'restart-procedure',
                                  'case', 'local-edge', 'end-select'])
                self.assertEqual(ops[-4]['value'], 'Read')
                self.assertIsNone(ops[7]['value'])

    def test_reference_frame(self):
        build = self.build('''@Caller
#DIM Buffer, 3
CALL Menu(Buffer)
RETURN
@Menu(Cells)
#DIM REF Cells
DO
INPUT
SIF RESULT
GOTO retry
Cells:0 += 1
$Retry
BREAK
LOOP 1
RESTART
''')
        _, caller, menu = self.packet(build)
        self.assertEqual(caller['ops'][0]['value']['args'][0]['type'], 'BorrowedIntVector')
        self.assertEqual([o['kind'] for o in menu['ops']].count('store'), 1)
        self.assertEqual(menu['ops'][-1]['kind'], 'restart-procedure')
        self.assertIn('原生转往 Retry', build.draft('main.erb'))

    def test_nested_catch_and_borrows(self):
        build = self.build('''@MapScreen
#DIMS Rows, 4
#DIMS Colors, 4
TRYCCALLFORM fIxEdMap(Rows, Colors)
TRYCCALLFORM Layer_{LOCAL}(Rows)
CATCH
FLAG:0 += 1
ENDCATCH
CATCH
RETURN 1
ENDCATCH
SIF RESULT
GOTO done
WAIT
$Done
RETURN
@FixedMap(FirstRow, SecondRow)
#DIMS REF FirstRow, 0
#DIMS REF SecondRow, 0
RETURN
@Layer_1(FirstRow)
#DIMS REF FirstRow, 0
RETURN
''')
        ops = self.packet(build)[1]['ops']
        self.assertEqual([o['kind'] for o in ops[:7]], ['try-catch-form-args'] * 2 +
                         ['catch', 'store', 'end-catch', 'catch', 'return'])
        self.assertEqual(ops[0]['value']['form']['fragments'], ['FixedMap'])
        for op, target, banks in [(ops[0], 2, ['Rows', 'Colors']), (ops[1], 3, ['Rows'])]:
            with self.subTest(target=target):
                self.assertEqual(op['value']['targets'], [target])
                self.assertEqual(op['value']['args'], [{'type': 'BorrowedTextVector', 'bank': b} for b in banks])
        self.assertIn('FixedMap(Rows, Colors)', build.draft('main.erb'))

    def test_missing_catch_preserves_unevaluated_argument(self):
        build = self.build('@MapScreen\nTRYCCALLFORM Missing(Tick())\nCATCH\nRETURN 1\nENDCATCH\nRETURN\n'
                           '@Tick()\n#FUNCTION\nFLAG:1 += 1\nRETURNF FLAG:1\n')
        ops = self.packet(build)[1]['ops']
        self.assertEqual(ops[0]['value']['routes'], [])
        self.assertEqual(ops[0]['value']['args'][0]['target'], 2)
        self.assertEqual([o['kind'] for o in ops[1:]], ['catch', 'return', 'end-catch', 'return'])

    def test_rejected_boundaries(self):
        for body, issue in [
            ('GOTO Gone\n@Other\n$Gone\nWAIT', 'unsupported-transfer'),
            ('$Mark\nWAIT\n$mARK', 'unsupported-transfer'),
            ('GOTO Here\nREPEAT 2\n$Here\nWAIT\nREND', 'unsupported-transfer'),
            ('DO\nGOTO Here\nLOOP 0\nDO\n$Here\nWAIT\nLOOP 0', 'unsupported-transfer'),
            ('GOTO Here\nTRYCCALLFORM Missing\nCATCH\n$Here\nWAIT\nENDCATCH', 'unsupported-transfer'),
            ('TRYCCALLFORM Missing\nGOTO Here\nCATCH\n$Here\nWAIT\nENDCATCH', 'unsupported-transfer'),
            ('CATCH\nRETURN', 'catch-boundary'),
            ('TRYCCALLFORM Missing\nCATCH\nRESTART\nENDCATCH', 'restart-context'),
            ('DO\nRESTART\nLOOP 1', 'restart-context'),
            ('$Same\nGOTO SAME', 'unsupported-transfer'),
            ('RESTART', 'restart-context'),
            ('#DIM Delay, 3\nTWAIT Delay:RESULT, 0', 'timed-wait'),
            ('#DIMS Rows, 4\nTRYCCALLFORM Layer_{LOCAL}(Rows:0)\nCATCH\nENDCATCH\nRETURN\n'
             '@Layer_1(FirstRow)\n#DIMS REF FirstRow, 0\nRETURN', 'ref-argument'),
        ]:
            with self.subTest(body=body):
                unit = self.build('@Work\n' + body + '\n').files['main.erb'][1]
                self.assertIn(issue, {i.code for i in unit.issues})
        legacy = self.build('@Work\nDO\nINPUT\nRESTART\nLOOP 0\n', ordered=False)
        self.assertIn('restart-context', {i.code for i in legacy.files['main.erb'][1].issues})
