"""Ordered physical lines, guard scope and draft re-import."""
import json
import os
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.pack import _pack
from tools.n01.terms import Expr, Index, Literal, Slot


class PhysicalLines(unittest.TestCase):
    def packet(self, body, rest='', **files):
        source = '@SYSTEM_TITLE\n' + body + '\nRETURN\n' + rest
        result = build({'a.erb': source, **files})
        self.assertFalse([(u.name, i.at.line, i.code) for u in result.files['a.erb'] for i in u.issues])
        result.draft('a.erb')
        return unit(result), json.loads(_pack(result))['units']

    def test_debug(self):
        for command, expected in [('PRINTFORMW 消息  ', ['text', 'newline', 'wait']),
                                  ('DEBUGCLEAR', ['debug-clear']), ('FORCEWAIT', ['force-wait']),
                                  (' CALL Tell(1)', ['call'])]:
            with self.subTest(command=command):
                body = '; ignore ;#;CALL Unknown\n;x;;;!;!\nIF LOCAL\n[IF_DEBUG]\n;#;' + command + '\n[ENDIF]\nENDIF'
                root, wire = self.packet(body, '@Tell(ARG)\nRETURN\n')
                self.assertEqual([op['kind'] for op in wire[0]['ops']],
                                 ['if', 'debug-if', 'debug-if', *expected, 'debug-end', 'debug-end', 'end', 'return'])
                self.assertEqual({op.at.line for op in root.ops[2:-3]}, {6})
                if command.startswith('PRINT'):
                    self.assertEqual(root.ops[3].value, '消息  ')

    def test_local_debug(self):
        root, _ = self.packet('$Again\n;#;PRINTFORML ok\nSIF LOCAL\nGOTO Again')
        self.assertEqual([op.kind for op in root.ops[1:5]], ['debug-if', 'text', 'newline', 'debug-end'])

    def test_header(self):
        _, wire = self.packet('WAIT', '@『現在、どこ？』(ARG)\n#DIM 『位置』\n'
                                     '『位置』 = 6000 + (CFLAG:ARG:1 / 10)\nPRINTFORMS STR:『位置』\n')
        self.assertEqual(wire[1]['name'], '『現在、どこ？』')
        display = wire[1]['ops'][1]
        self.assertEqual(display['kind'], 'indexed-display')
        self.assertEqual(display['value']['indices'][0]['value']['bank'], '『位置』')

    def test_vectors(self):
        for row, expected in [('#DIM TableX = PlaceA,\n 0', (21, 0)),
                              ('#DIM CONST TableX,2 =\n 0, 9,', (0, 9)),
                              ('#DIMS TableX = "一,二",\n "三",\n', ('一,二', '三')),
                              ('#DIMS CONST TableX,2 = "",\n "三"', ('', '三'))]:
            with self.subTest(row=row):
                block = '{\n' + row + '\n}'
                root, _ = self.packet(block + '\nWAIT', **{'base.erh': '#DIM CONST PlaceA = 21\n'})
                decl, = root.private
                self.assertEqual(decl.initial, expected)
                self.assertEqual(decl.at.stop - decl.at.start, len(block.replace('\n', os.linesep).encode()))

    def test_joined_forms(self):
        for call in ['Tell,@"左%Caption("x")%\n 右", "W"',
                     'Tell(@"左\\n\n %Caption(@"一/\n %ARGS%")%右", "W")']:
            with self.subTest(call=call):
                _, wire = self.packet('{\nCALL ' + call + '\n}', '@Tell(ARGS, ARGS:1)\nRETURN\n'
                                      '@Caption(ARGS)\n#FUNCTIONS\nRETURNF ARGS\n')
                op = wire[0]['ops'][0]
                self.assertEqual((op['kind'], op['at'][0], op['value']['target']), ('call', 2, 1))
                self.assertIn('  右' if call.startswith('Tell,') else '  ', str(op['value']['args'][0]))

    def test_text_joins(self):
        root, _ = self.packet('#DIMS Phrase\n{\nPhrase = /%\\@ LOCAL ? A/B\n #C/D \\@%\n}\n'
                              '{\nHTML_PRINT @"左\n\t右"\n}\n{\nCSTR:ARG:15 \'= Caption("x/\ny") + "!"\n}',
                              '@Caption(ARGS)\n#FUNCTIONS\nRETURNF ARGS\n')
        self.assertEqual([o.kind for o in root.ops], ['text-store', 'html-print', 'string-store', 'return'])
        self.assertEqual(root.ops[1].value, Literal('左 \t右'))
        self.assertEqual(root.ops[2].value.value.args[0].args, (Literal('x/ y'),))

    def test_return(self):
        _, wire = self.packet('WAIT', '@HtmlColorBar(ARG, ARGS)\n#FUNCTIONS\n{\nRETURNF "<b>" + TOSTR(ARG < 0 ? GETCOLOR() # (ARG & 0xFFFFFF), "x6")\n+ ARGS * LIMIT(ARG, 0, 9) + "</b>"\n}\n')
        self.assertEqual(wire[1]['ops'][0]['kind'], 'return-text-method')

    def test_live_axis(self):
        cell = 'CFLAG:ActorA:(OffsetA + CFLAG:ActorA:3)'
        root, _ = self.packet('{\n' + cell + ' =\n MIN(' + cell + '+1,10000)\n}',
                              **{'base.erh': '#DIM CONST ActorA = 17\n#DIM CONST OffsetA = 40\n',
                                 'CSV/VariableSize.CSV': 'CFLAG,120\n'})
        self.assertEqual(root.ops[0].value.dest.indices, (17, Index(Expr('+', (40, Slot('CFLAG', (17, 3)))))))

    def test_closed_boundaries(self):
        _, wire = self.packet(';#; CALL Missing')
        ops = wire[0]['ops']
        self.assertEqual([op['kind'] for op in ops], ['debug-if', 'call', 'debug-end', 'return'])
        self.assertIsNone(ops[1]['value']['target'])
        self.assertEqual(ops[1]['value']['name'], 'missing')
        for body in ['SIF LOCAL\n;#;FORCEWAIT', ';#;DEBUGCLEAR 1',
                     '{\n#DIM Values = 1,,\n2\n}', '{\n#DIMS Values = "a,\nb"\n}',
                     '{\nHTML_PRINT @"a"\n{\n}', '#DIM 『列』,2\nPRINTFORMS STR:『列』']:
            with self.subTest(body=body):
                self.assertTrue(unit(build({'a.erb': '@SYSTEM_TITLE\n' + body + '\nRETURN\n'})).issues)
