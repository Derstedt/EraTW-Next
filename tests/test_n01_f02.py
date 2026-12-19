"""Ordered CASE arms, loop entries and original byte positions."""
import json
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.compiler import DebugCase, Inclusive
from tools.n01.pack import _pack
from tools.n01.terms import Builtin, Choice, Draw, Expr, Literal, Method, Slot, calls


class OrderedControl(unittest.TestCase):
    def packet(self, body, methods=''):
        source = '@SYSTEM_TITLE\n' + body + '\nRETURN\n' + methods
        result = build({'a.erb': source})
        self.assertFalse([(u.name, i.code, i.at.line) for u in result.files['a.erb'] for i in u.issues])
        wire = json.loads(_pack(result))['units'][0]['ops']
        result.draft('a.erb')
        return unit(result).ops, wire

    def test_method_order(self):
        for selector, arms, target, kind, first in [
            ('RESULT', 'routeKey(1), ROUTEKEY(CFLAG:MASTER:3)',
             '@RouteKey(ARG)\n#FUNCTION\nRETURNF ARG', 'Method', 1),
            ('TALENTNAME:LOCAL', 'captionKey(LOCAL,1), CAPTIONKEY(LOCAL,2)',
             '@CaptionKey(ARG,ARG:1)\n#FUNCTIONS\nRETURNF "MiXeD"', 'TextMethod', Slot('LOCAL', (0,))),
            ('LOCAL', 'statusKey("MiXeD"), STATUSKEY("other")',
             '@StatusKey(ARGS)\n#FUNCTION\nRETURNF 2', 'Method', Literal('MiXeD'))]:
            with self.subTest(arms=arms):
                ops, wire = self.packet(f'SELECTCASE {selector}\nCASE {arms}\nWAIT\nCASEELSE\nWAIT\nENDSELECT', target)
                self.assertEqual(ops[1].value[0].args[0], first)
                self.assertEqual([(a['type'], a['target']) for a in wire[1]['value']], [(kind, 1)] * 2)
                self.assertNotEqual(*[a['args'] for a in wire[1]['value']])

    def test_logic_and_range(self):
        for expression, expected in [
            ('7 && EQUIP:3', Expr('&&', (7, Slot('EQUIP', ('TARGET', 3))))),
            ('1 && !TALENT:42:2', Expr('&&', (1, Expr('!', (Slot('TALENT', (42, 2)),))))),
            ('343||347 TO 348', Inclusive(1, 348)),
            ('TALENT:ARG:1 == -2 ? 0 # -1', Choice(Expr('==', (Slot('TALENT', ('ARG', 1)), Expr('-', (2,)))), 0, Expr('-', (1,))))]:
            with self.subTest(expression=expression):
                ops, wire = self.packet(f'SELECTCASE RAND:9\nCASE {expression}\nWAIT\nENDSELECT')
                self.assertEqual(ops[0].value, Draw(9))
                self.assertEqual(ops[1].value, (expected,))
                self.assertEqual(json.dumps(wire).count('Draw'), 1)

    def test_debug_sibling(self):
        for body in ('TRYCALL MissingDebug', 'LOCAL = 1\n; skipped\nLOCAL = 2'):
            with self.subTest(body=body):
                ops, wire = self.packet('SELECTCASE ARG\nCASE 1\nWAIT\n[IF_DEBUG]\nCASE 7\n' + body
                                        + '\n[ENDIF]\nCASE 8\nWAIT\nENDSELECT')
                self.assertEqual([o.value for o in ops if o.kind == 'case'], [(1,), (DebugCase(7),), (8,)])
                self.assertEqual(wire[3]['value'], [{'type': 'DebugCase', 'value': 7}])

    def test_repeat_entry(self):
        for expression, expected in [
            ('(ARG - RESULT:0)', Expr('-', (Slot('ARG', (0,)), Slot('RESULT', (0,))))),
            ('CFLAG:38:1515', Slot('CFLAG', (38, 1515))), ('6 + RAND:4', Expr('+', (6, Draw(4)))),
            ('VARSIZE("FLAG")', Builtin('VARSIZE', (Literal('FLAG'),))),
            ('VARSIZE("JUEL")', Builtin('VARSIZE', (Literal('JUEL'),)))]:
            with self.subTest(expression=expression):
                ops, wire = self.packet(f'REPEAT {expression}\nWAIT\nREND')
                self.assertEqual(tuple(ops[0].value), (Slot('COUNT', (0,)), 0, expected, 1))
                self.assertEqual([o['kind'] for o in wire[:3]], ['repeat', 'wait', 'rend'])
        ops, wire = self.packet('REPEAT MAX(6 - TotalNow() * 2 - TotalNow() == 1, 1)\nREND',
                                '@TotalNow()\n#FUNCTION\nRETURNF RESULT')
        self.assertEqual(list(calls(ops[0].value)), [Method('totalnow', ())] * 2)
        self.assertEqual(json.dumps(wire).count('"target": 1'), 2)

    def test_stride(self):
        for start, end, axis in [('0', 'STRLENS(LOCALS)+4', 1), ('ARG:3', 'ARG:3*5', 3)]:
            with self.subTest(end=end):
                ops, wire = self.packet(f'FOR LOCAL, {start}, {end}, arg:{axis} * 2\nCONTINUE\nNEXT')
                self.assertEqual(ops[0].value.step, Expr('*', (Slot('ARG', (axis,)), 2)))
                self.assertEqual(wire[0]['value']['step']['op'], '*')
                self.assertEqual(ops[1].value, 'for')

    def test_split_spans(self):
        source = ('#DIM DYNAMIC 軸,3\n#DIM SeenCell\nFOR 軸:0,0,2\nFOR 軸:2,0,22\r\tIF !FLAG:1\n'
                  'ENDIF\rSeenCell = 1\nSeenCell = 0\rSIF ARG == 3\nSeenCell = 1\rSeenCell += 2\nNEXT\nNEXT')
        ops, wire = self.packet(source)
        # Match build()'s Path.write_text newline translation, leaving lone CR intact.
        from os import linesep
        raw = ('@SYSTEM_TITLE\n' + source).replace('\n', linesep).encode()
        for index, text in [(1, 'FOR 軸:2,0,22'), (2, '\tIF !FLAG:1'), (3, 'ENDIF'), (4, 'SeenCell = 1')]:
            with self.subTest(index=index):
                at = ops[index].at
                self.assertEqual(raw[at.start:at.stop], text.encode())
                self.assertEqual(wire[index]['at'][0], 5 if index < 3 else 6)
        self.assertEqual([o.kind for o in ops[6:12]], ['if', 'store', 'end', 'store', 'next', 'next'])

    def test_rejections(self):
        for body in ['FOR LOCAL,0,4,0\nNEXT', 'FOR ARG,0,3,ARGS * 2\nNEXT',
                     'FOR LOCAL,0,3\nFOR local:0,0,1\nNEXT\nNEXT', 'REPEAT 2\nNEXT',
                     'SELECTCASE ARG\nCASE 1\n[IF_DEBUG]\nCASE 2\nWAIT\nENDSELECT',
                     'SELECTCASE ARG\nCASE UnknownKey(1)\nENDSELECT',
                     'SELECTCASE ARGS\nCASE 1\nENDSELECT', 'LOCAL = 1\r@Hidden\nRETURN']:
            with self.subTest(body=body):
                target = unit(build({'a.erb': '@SYSTEM_TITLE\n' + body + '\nRETURN\n'}))
                self.assertTrue(target.issues)
