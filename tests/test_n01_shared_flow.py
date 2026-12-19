"""Ordered live CASE and the SHOP/TRAIN system dispatch boundary."""
import json
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.pack import _pack
from tools.n01.terms import Draw, Expr, Slot


class SharedFlow(unittest.TestCase):
    def test_live_case(self):
        source = ('@SYSTEM_TITLE\nSELECTCASE RAND:9\nCASE 0\n$Retry\nINPUT\nSIF RESULT\nGOTO retry\nWAIT\n'
                  'CASE 1 && !(EQUIP:TARGET:緊身内衣 ||  EQUIP:TARGET:連体内衣)\nWAIT\n'
                  'CASE 5 && !TALENT:42:2\nWAIT\nENDSELECT\nRETURN\n')
        result = build({'a.erb': source, 'CSV/Equip.csv': '3,緊身内衣,\n4,連体内衣,\n'})
        owner = unit(result)
        self.assertFalse(owner.issues)
        self.assertEqual(owner.ops[0].value, Draw(9))
        arms = [op.value for op in owner.ops if op.kind == 'case']
        pair = Expr('||', (Slot('EQUIP', ('TARGET', 3)), Slot('EQUIP', ('TARGET', 4))))
        for n, left, right in [(1, 1, pair), (2, 5, Slot('TALENT', (42, 2)))]:
            with self.subTest(arm=n):
                self.assertEqual(arms[n], (Expr('&&', (left, Expr('!', (right,)))),))
        result.draft('a.erb')
        wire = json.loads(_pack(result))['units'][0]['ops']
        self.assertEqual(json.dumps(wire).count('Draw'), 1)
        self.assertEqual([(o['kind'], o['value']) for o in wire if o['kind'] in ('local-point', 'local-edge')],
                         [('local-point', 'Retry'), ('local-edge', 'Retry')])
        self.assertEqual([o['kind'] for o in wire if o['kind'] in ('case', 'wait')], ['case', 'wait'] * 3)

    def test_scene_owners(self):
        source = '''@SYSTEM_TITLE
RETURN
@EVENTTURNEND
IF FLAG:1
IF FLAG:2
GOTO SkipSave
ENDIF
IF RESULT
SIF RESULT == -1
GOTO Forget
ELSE
$Forget
WAIT
ENDIF
ENDIF
$SkipSave
SAVECHARA TOSTR(CFLAG:MASTER:2), CSTR:MASTER:3, MASTER
[IF DEBUG]
PRINTFORMW %CALLNAME:MASTER%
[ENDIF]
BEGIN SHOP
@EVENTFIRST
BEGIN SHOP
@USERSHOP
IF RESULT == 100
BEGIN TRAIN
RETURN 1
ENDIF
RETURN 0
@EVENTLOAD
IF FLAG:2
TWAIT 1, 0
BEGIN TRAIN
ENDIF
RETURN
@SHOW_SHOP
WAIT
@SHOW_STATUS
RETURN
@SHOW_USERCOM
RETURN
@USERCOM
RETURN
@SOURCE_CHECK
RETURN
@EVENTTRAIN
#PRI
RETURN
@EVENTTRAIN
WAIT
@COM_ABLE4
RETURN 1
@COM4
RETURN 1
'''
        result = build({'a.erb': source})
        self.assertFalse([(u.name, i.code, i.at.line) for u in result.files['a.erb'] for i in u.issues])
        draft = result.draft('a.erb')
        wire = json.loads(_pack(result))['units']
        for owner, scene in [('EVENTTURNEND', 'SHOP'), ('EVENTFIRST', 'SHOP'),
                             ('USERSHOP', 'TRAIN'), ('EVENTLOAD', 'TRAIN')]:
            with self.subTest(owner=owner, scene=scene):
                ops = next(u['ops'] for u in wire if u['name'] == owner)
                self.assertEqual([o['value'] for o in ops if o['kind'] == 'begin'], [scene])
                self.assertEqual(draft.count('切换场景 ' + scene), 2)
        keep = ('local-edge', 'local-point', 'wait', 'save-character', 'debug-if', 'debug-end', 'begin')
        self.assertEqual([o.kind for o in unit(result, 'EVENTTURNEND').ops if o.kind in keep],
                         ['local-edge', 'local-edge', 'local-point', 'wait', 'local-point',
                          'save-character', 'begin'])
        self.assertEqual([o.kind for o in unit(result, 'EVENTLOAD').ops if o.kind in ('timed-wait', 'begin')],
                         ['timed-wait', 'begin'])

    def test_scene_contract(self):
        shop = '@SHOW_SHOP\nRETURN\n@USERSHOP\nRETURN\n'
        train = '@SHOW_STATUS\nRETURN\n@SHOW_USERCOM\nRETURN\n@USERCOM\nRETURN\n@SOURCE_CHECK\nRETURN\n'
        for scene, entries in [('SHOP', '@SHOW_SHOP\nRETURN\n'), ('SHOP', shop + '@SAVEINFO(ARG)\nRETURN\n'),
                               ('TRAIN', train.partition('@SOURCE_CHECK')[0]),
                               ('TRAIN', train + '@COM_ABLE4(ARG)\nRETURN\n')]:
            with self.subTest(scene=scene, entries=entries):
                result = build({'a.erb': '@SYSTEM_TITLE\nBEGIN ' + scene + '\n' + entries})
                self.assertIn('begin-entry', [i.code for i in unit(result).issues])

    def test_invalid_operands(self):
        for body in ('BEGIN SHOP ; suffix', 'BEGIN TRAINING',
                     'SELECTCASE ARG\nCASE 1 && !(RAND:2 || EQUIP:1)\nWAIT\nENDSELECT'):
            with self.subTest(body=body):
                result = build({'a.erb': '@SYSTEM_TITLE\n' + body + '\nRETURN\n'})
                self.assertTrue(unit(result).issues)
