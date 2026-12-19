"""Ordered output: bind once, preserve the native instruction and its arguments."""
import json
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.pack import _pack
from tools.n01.terms import ConditionalText, DataGroups, Draw, Format, Slot


class OrderedOutput(unittest.TestCase):
    def compile(self, body, more=''):
        result = build({'a.erb': '@SYSTEM_TITLE\n' + body + '\nRETURN\n' + more})
        self.assertFalse([(u.name, e.at.line, e.code) for u in result.files['a.erb'] for e in u.issues])
        result.draft('a.erb')
        return unit(result), json.loads(_pack(result))['units']

    def test_static_second_stage(self):
        for mask in ['150', 'MAX((LOCAL - STRLENS(ARGS)),0)']:
            with self.subTest(mask=mask):
                root, wire = self.compile('#DIMS Marker\nMarker = =\n'
                                          f'printsingleforms "== %args% " + "%(maRKer * {mask})%"')
                self.assertEqual(root.ops[1].kind, 'single-format')
                parts = wire[0]['ops'][1]['value']['fragments']
                self.assertEqual([parts[0], parts[1]['bank'], parts[2], parts[3]['op']], ['== ', 'ARGS', ' ', '*'])
                self.assertEqual(parts[3]['args'][0]['bank'], 'Marker')
                count = parts[3]['args'][1]
                self.assertEqual(count if mask.isdecimal() else count['name'], 150 if mask.isdecimal() else 'MAX')
        _, wire = self.compile('PRINTFORMS "%whereNow()% ({TFLAG:1})"',
                               '@WhereNow()\n#FUNCTIONS\nRETURNF "here"\n')
        head = wire[0]['ops'][0]
        self.assertEqual(head['kind'], 'format')
        self.assertEqual(head['value']['fragments'][0]['target'], 1)

    def test_color_and_style(self):
        for args in ['ARG:4, ARG:5, ARG:6', 'rEd,green,BLUE', 'RAND:255,RAND:255,RAND:255']:
            with self.subTest(args=args):
                root, wire = self.compile('#DIM Red,3\n#DIM Green,3\n#DIM Blue,3\nSETCOLOR ' + args)
                self.assertEqual(root.ops[0].kind, 'foreground-rgb')
                rgb = wire[0]['ops'][0]['value']
                if args.startswith('RAND'):
                    self.assertEqual(root.ops[0].value, (Draw(255),) * 3)
                elif args.startswith('ARG'):
                    self.assertEqual([v['indices'][0] for v in rgb], [4, 5, 6])
                else:
                    self.assertEqual([v['bank'] for v in rgb], ['RED', 'GREEN', 'BLUE'])
        root, _ = self.compile('SETCOLOR ARG:1 + (ARG:2*LOCAL*ARG:3)\nFONTSTYLE TOINT(ARGS)')
        self.assertEqual((root.ops[0].value.op, root.ops[1].value.name), ('+', 'TOINT'))

    def test_measurement_and_status(self):
        root, wire = self.compile('#DIM CONST SpanSize = 40\n#DIM NumLong\n'
                                  'SIF LOCAL\nPRINT_RECT LIMIT(numlong, 0, spansize * 100)\nPRINT_SPACE 100\n'
                                  'TOOLTIP_SETDELAY 0\nDEBUGCLEAR\ncurrentredraw\nLOCAL = RESULT')
        self.assertEqual([o.kind for o in root.ops[:8]], ['if', 'print-rect', 'end', 'print-space',
                                                          'tooltip-delay', 'debug-clear', 'current-redraw', 'store'])
        self.assertEqual(wire[0]['ops'][1]['value']['name'], 'LIMIT')
        self.assertIsNone(root.ops[6].value)
        for axis, width in [('(ARG:1)', 'ARG:2'), ('10', '10')]:
            with self.subTest(axis=axis):
                _, wire = self.compile(f'BAR BASE:ARG:{axis}, MAXBASE:ARG:{axis}, {width}')
                bar = wire[0]['ops'][0]
                self.assertEqual(bar['kind'], 'print-bar')
                a, b, length = bar['value']
                self.assertEqual((a['bank'], b['bank'], a['indices']), ('BASE', 'MAXBASE', b['indices']))
                self.assertEqual(length if width.isdecimal() else length['indices'], 10 if width.isdecimal() else [2])

    def test_data_and_method_write(self):
        root, wire = self.compile('PRINTDATAL\nDATALIST\nDATAFORM 　A　B\nDATAFORM {RAND:7}\nENDLIST\n'
                                  'DATAFORM 　next\nENDDATA\nSTRDATA\nDATAFORM pick\nENDDATA')
        self.assertIsInstance(root.ops[0].value, DataGroups)
        groups = root.ops[0].value.groups
        self.assertEqual([len(g) for g in groups], [2, 1])
        self.assertEqual(groups[0], ('A　B', Format((Draw(7),))))
        self.assertEqual(root.ops[1].value.dest, Slot('RESULTS', (0,)))
        self.assertEqual(wire[0]['ops'][1]['kind'], 'string-data-groups')
        _, wire = self.compile('PRINTFORM %rollText()%','@RollText()\n#FUNCTIONS\n#DIMS Picked\n#DIMS Names,7\n'
                               'STRDATA picked\nDATAFORM %Names:5%\\@ LOCAL == DAY ? yes # no \\@\n'
                               'DATAFORM next\nENDDATA\nRETURNF Picked\n')
        data = wire[1]['ops'][0]['value']
        self.assertEqual(data['dest']['bank'], 'Picked')
        self.assertEqual(data['groups'][0][0]['fragments'][1]['type'], ConditionalText.__name__)

    def test_columns_and_modes(self):
        for line, kind in [('PRINTC', 'format-c'), ('PRINTC [0] %LOCAL%', 'format-c'),
                           ('PRINTSINGLEFORM %SUBSTRING(LOCALS:6, LOCAL)%', 'single-format'),
                           ('PRINTSD LOCALS:idx', 'default-string'), ('PRINTFORMDL %CALLNAME: MASTER%', 'default-line'),
                           ('PRINTFORMDW %CALLNAME:MASTER%', 'default-pause-line'),
                           ('CUSTOMDRAWLINE ･', 'literal-bar'), ('DRAWLINEFORM － ', 'custom-bar'),
                           ('DRAWLINEFORM %CALLNAME:MASTER%', 'custom-bar')]:
            with self.subTest(line=line):
                root, _ = self.compile('#DIM Idx\n' + line)
                self.assertEqual([o.kind for o in root.ops], [kind, 'return'])
                if kind == 'format-c' or line.endswith(' '):
                    self.assertEqual(root.ops[0].value, line.partition(' ')[2])

    def test_plain_fields(self):
        for field in ['% CHARA ? CALLNAME:CHARA # "" , 30, LEFT%', '%"[" + RESULTS + "]",30,left%',
                      '[{CHARA, 3}] - %site(CHARA), 18, LEFT%', '[%ListText:(Choices:(LOCAL:1))%]']:
            with self.subTest(field=field):
                root, _ = self.compile('#DIM CHARA\n#DIM DYNAMIC Choices,3\n#DIMS CONST ListText = "a","b"\n'
                                       'PRINTPLAINFORM ' + field, '@Site(ARG)\n#FUNCTIONS\nRETURNF "here"\n')
                self.assertEqual(root.ops[0].kind, 'plain-format')
                self.assertIsInstance(root.ops[0].value, Format)

    def test_refused(self):
        for bad in ['PRINTFORMS LOCALS', 'PRINTFORMS "X" + ARGS', 'PRINTSINGLEFORMS "uncertain %ARGS%"',
                    'PRINTSINGLEFORMS "x" + "%MISSING%"', 'DATAFORM orphan', 'PRINTSD 42', 'BAR 1,2',
                    'BAR 1,ARGS,3', 'SETCOLOR ARG,ARG', 'SETCOLOR ARG,ARGS,ARG', 'PRINT_RECT ARGS',
                    'CURRENTREDRAW 1', 'DEBUGCLEAR 0', 'STRDATA ARG\nDATAFORM A\nENDDATA',
                    'STRDATA\nDATALIST\nDATAFORM x\nENDDATA']:
            with self.subTest(bad=bad):
                self.assertTrue(unit(build({'a.erb': '@SYSTEM_TITLE\n' + bad + '\nRETURN\n'})).issues)
