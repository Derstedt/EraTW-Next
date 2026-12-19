"""F11: ordered expression import, native packet and author round trip."""
import json
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.compiler import PostGuard
from tools.n01.pack import _pack
from tools.n01.terms import Builtin, Draw, Expr, Index, RandomRange, Slot


class OrderedExpressions(unittest.TestCase):
    def packet(self, source, **files):
        result = build({'a.erb': '@SYSTEM_TITLE\n' + source + '\nRETURN\n', **files})
        self.assertFalse([(u.name, i.code, i.at.line) for u in result.files['a.erb'] for i in u.issues])
        ops = unit(result).ops
        packet = json.loads(_pack(result))['units'][0]
        # Ordinary #DIM cells use canonical owner keys; ERH names keep declaration case.
        self.assertEqual([d['name'] for d in packet['private']], [d.name for d in unit(result).private])
        wire = packet['ops']
        result.draft('a.erb')
        return ops, wire

    def test_ranges(self):
        lo, hi = Slot('LOWCELL', (0,)), Slot('HIGHCELL', (0,))
        for source, low, high in [
            ('rand(lowcell, HIGHCELL + 101)', lo, Expr('+', (hi, 101))),
            ('RAND(LowCell, LIMIT(LOCAL, LowCell, HighCell + (HighCell - LowCell)) + 1)', lo,
             Expr('+', (Builtin('LIMIT', (Slot('LOCAL', (0,)), lo, Expr('+', (hi, Expr('-', (hi, lo)))))), 1))),
            ('RAND(lowcell, 3)', lo, 3), ('RAND(17, 27 + 1)', 17, Expr('+', (27, 1)))]:
            with self.subTest(source=source):
                ops, wire = self.packet('#DIM LowCell\n#DIM HighCell\nRESULT = ' + source)
                self.assertEqual(ops[0].value.value, RandomRange(low, high))
                self.assertEqual(json.dumps(wire).count('RandomRange'), 1)
        ops, wire = self.packet('#DIM DelayCell\nTWAIT 30 + RAND(25, 50 + delaycell * 20), 0')
        self.assertEqual(json.dumps(wire).count('RandomRange'), 1)
        self.assertEqual(wire[0]['value'][0]['args'][1]['high']['args'][1]['args'][0]['bank'], 'DELAYCELL')

    def test_bit_order_and_times(self):
        for command in ('SETBIT', 'CLEARBIT', 'INVERTBIT'):
            with self.subTest(command=command):
                ops, wire = self.packet(command + ' TCVAR:350, (TIME:2 - 1), RAND:8, TCVAR:351-1')
                self.assertEqual(ops[0].value.bits, (Expr('-', (Slot('TIME', (2,)), 1)), Draw(8),
                                                     Expr('-', (Slot('TCVAR', ('TARGET', 351)), 1))))
                self.assertEqual([b['type'] for b in wire[0]['value']['bits']], ['Expr', 'Draw', 'Expr'])
        ops, _ = self.packet('#DIM ScoreCell\nTIMES scorecell, 0\nTIMES SOURCE:3, 2')
        self.assertEqual([o.value[1] for o in ops[:2]], ['0', '2'])
        self.assertEqual(ops[0].value[0], Slot('SCORECELL', (0,)))

    def test_postfix_and_separator(self):
        for guard, expected in [('local:3++ == 0', PostGuard(Slot('LOCAL', (3,)), 0)),
                                ('TCVAR:62:356 ++', PostGuard(Slot('TCVAR', (62, 356)), None))]:
            with self.subTest(guard=guard):
                ops, wire = self.packet('IF ' + guard + '\nWAIT\nENDIF')
                self.assertEqual(ops[0].value, expected)
                self.assertEqual([o['kind'] for o in wire[:3]], ['if', 'wait', 'end'])
        ops, _ = self.packet('SIF ARG >= 3 && !FLAG:4,\nWAIT')
        self.assertEqual(ops[0].value.op, '&&')

    def test_nested_radix(self):
        for text, expected in [('(CFLAG:12 & 1p7) && RAND:3 != 0', 128),
                               ('INRANGE(LOCAL, 0, 0xFFFFFF)', 16777215)]:
            with self.subTest(text=text):
                _, wire = self.packet('IF ' + text + '\nWAIT\nENDIF')
                self.assertIn(str(expected), json.dumps(wire[0]['value']))
        ops, wire = self.packet('CALL Sink(((LOCAL & 0x00ff00) >> 8), @"55_%UNICODE(0X0042 + LOCAL)%3")\n'
                                'RETURN\n@Sink(ARG, ARGS)')
        self.assertEqual(ops[0].value.args[0].args[0].args[1], 65280)
        self.assertIn('55_', json.dumps(wire[0]))
        self.assertIn('UNICODE', json.dumps(wire[0]))

    def test_division_step(self):
        ops, wire = self.packet('FOR LOCAL:1, 0, ARG:2/(LOCAL+4), ARG:1/(LOCAL+1)\nNEXT')
        self.assertEqual(ops[0].value.step, Expr('/', (Slot('ARG', (1,)), Expr('+', (Slot('LOCAL', (0,)), 1)))))
        self.assertEqual(wire[0]['value']['limit']['op'], '/')

    def test_long_guard(self):
        chain = ' || '.join(f'CFLAG:36:Place == {n}' for n in range(901, 949))
        _, ops = self.packet('IF ' + chain + '\nWAIT\nENDIF', **{'CSV/CFLAG.csv': '11,Place\n'})
        fold = ops[0]['value']
        self.assertEqual((fold['type'], fold['op']), ('LeftFold', '||'))
        self.assertEqual([(part['args'][0]['indices'], part['args'][1]) for part in fold['args']],
                         [([36, 11], n) for n in range(901, 949)])

    def test_left_spine(self):
        for op, n, template in [('+', 30, 'Trophy:{}'), ('&&', 30, 'RESULTS:{} != "a"'),
                                ('||', 17, 'EX:37:{} > 0')]:
            with self.subTest(op=op):
                chain = (' ' + op + ' ').join(template.format(i) for i in range(1, n + 1))
                if op == '+':
                    _, wire = self.packet('RESULT:3 = ' + chain, **{'a.erh': '#DIM SAVEDATA Trophy, 32\n'})
                    fold = wire[0]['value']['value']
                else:
                    _, wire = self.packet('IF ' + chain + '\nWAIT\nENDIF')
                    fold = wire[0]['value']
                self.assertEqual((fold['type'], fold['op']), ('LeftFold', op))
                cells = [a if op == '+' else a['args'][0] for a in fold['args']]
                self.assertEqual([cell['indices'][-1] for cell in cells], list(range(1, n + 1)))

    def test_lists(self):
        for source, target, count in [
            ('LOCAL = 0xff130b, 0xDB7093, GETDEFCOLOR()', 'LOCAL', 3),
            ('LOCAL = RESULT, RESULT:1, RESULT:2', 'LOCAL', 3),
            ('LOCAL:0 = ' + ', '.join(map(str, range(20))), 'LOCAL', 20),
            ('#DIM ValueCell\nRESULT = valuecell, 6, 6', 'RESULT', 3),
            ('#DIM Reel, 3\nSIF ARG\nReel = LOCAL, LOCAL:1, LOCAL:2', 'REEL', 3),
            ('#DIM CntCell\nCube:CntCell:0:0 = 256,0,0,0,0;R', 'Cube', 5),
            ('#DIM LetterList, 22\nLetterList = [[Blue]], [[Red]]', 'LETTERLIST', 2)]:
            with self.subTest(source=source):
                ops, wire = self.packet(source, **{'a.erh': '#DIM Cube, 3, 5, 5\n', 'CSV/_Rename.csv': '5,Blue\n8,Red\n'})
                row, = [o['value'] for o in wire if o['kind'] == 'integer-list-store']
                self.assertEqual((row[0]['bank'], len(row[1])), (target, count))
                if target == 'LETTERLIST':
                    self.assertEqual(row[1], [5, 8])
                if target == 'Cube':
                    self.assertEqual(ops[0].value[0].indices, (Index(Slot('CNTCELL', (0,))), 0, 0))

    def test_text_lists(self):
        for source, target in [("LOCALS:1 '= TOSTR(LOCAL * 50), TOSTR((LOCAL:1 - LOCAL) * 50)", 'LOCALS'),
                               ("prizes:1:0 '= \"\", \"KeEp\"", 'Prizes')]:
            with self.subTest(target=target):
                ops, wire = self.packet(source, **{'a.erh': '#DIMS Prizes, 7, 7\n'})
                self.assertEqual((ops[0].kind, ops[0].value[0].bank), ('text-list-store', target))
                items = wire[0]['value'][1]
                self.assertEqual(items if target == 'Prizes' else [v['name'] for v in items],
                                 ['', 'KeEp'] if target == 'Prizes' else ['TOSTR', 'TOSTR'])

    def test_refusals(self):
        ops, wire = self.packet('LOCAL =', **{'a.erh': '#DIMS Prizes, 7, 7\n'})
        self.assertEqual((ops[0].kind, ops[0].at.line), ('throw', 2))
        self.assertEqual((wire[0]['kind'], wire[0]['value']), ('throw', '代入文の右辺の読み取りに失敗しました'))
        for src in ['LOCAL:1 =', 'LOCAL = RAND(4, 4)', 'SETBIT FLAG, 64', 'SETBIT FLAG, RAND:65',
                    'SIF ARG,,\nWAIT', 'IF LOCAL:3++ == 0 extra\nWAIT\nENDIF', 'IF LOCAL & 1p70\nWAIT\nENDIF',
                    'LOCAL = 0xFF extra', '#DIM SmallVec, 2\nSmallVec = 1,2,3', 'RESULT = 1,,2',
                    "Prizes:1:6 '= \"a\", \"b\"", 'TIMES LOCAL, 2 extra']:
            with self.subTest(source=src):
                result = build({'a.erb': '@SYSTEM_TITLE\n' + src + '\nRETURN\n', 'a.erh': '#DIMS Prizes, 7, 7\n'})
                self.assertTrue(unit(result).issues)
                with self.assertRaises(ValueError):
                    result.draft('a.erb')
