"""Required form tails: keep actual evaluation and the proven name domain separate."""
import json
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.pack import _pack


class RequiredTail(unittest.TestCase):
    def packet(self, source):
        result = build({'a.erb': '@SYSTEM_TITLE\n' + source})
        self.assertFalse([(u.name, i.at.line, i.code) for u in result.files['a.erb'] for i in u.issues])
        result.draft('a.erb')
        return json.loads(_pack(result))['units']

    def test_suffix(self):
        wire = self.packet('CALL Menu("Aa",1)\nCALL Menu("B",2)\nRETURN\n'
                           '@Menu(ARGS, ARG)\nCALLFORM Ui_%ARGS%_Menu(ARG)\nINPUT\n'
                           'SIF RESULT == 9999\nRETURN\nCALLFORM Ui_%args%(RESULT, ARG)\nRESTART\n'
                           '@UI_AA_MENU(ARG)\nRETURN\n@Ui_B_Menu(ARG)\nRETURN\n'
                           '@Ui_AA(ARG, ARG:1)\nRETURN\n@UI_B(Xval, Yval)\n#DIM Xval\n#DIM Yval\nRETURN\n'
                           '@Ui_Unrelated(ARGS)\nRETURN\n')
        sites = [o['value'] for o in wire[1]['ops'] if o['kind'] == 'call-form-args']
        self.assertEqual(len(sites), 2)
        self.assertEqual(sites[1]['targets'], [4, 5])
        self.assertEqual([a['bank'] for a in sites[1]['args']], ['RESULT', 'ARG'])
        self.assertEqual(sites[1]['form']['fragments'][0], 'Ui_')

    def test_closed_suffix(self):
        for source, change in [('', ''), ('CALL Menu("Missing")', ''), ('CALL Menu(ARGS)', ''),
                               ('CALL Menu("A")', 'ARGS = B\n')]:
            with self.subTest(source=source, change=change):
                built = build({'a.erb': f'@SYSTEM_TITLE\n{source}\nRETURN\n@Menu(ARGS)\n{change}'
                               'CALLFORM Ui_%ARGS%(RESULT,ARG)\nRETURN\n@Ui_A(ARG, ARG:1)\nRETURN\n'})
                self.assertTrue(unit(built, 'Menu').issues)

    def test_callback_prefix(self):
        for source, accepted in [('CALL Visit(DataIn, "Sink")', True), (';CALL Visit(DataIn, "Sink")', False),
                                 ('CALL Visit(DataIn, DataIn)', False)]:
            with self.subTest(source=source):
                result = build({'main.erb': f'@SYSTEM_TITLE\n#DIMS DataIn\n{source}\nUNSUPPORTED_TAIL\n',
                                'dict.erb': '@Visit(DataIn, FuncName)\n#DIMS DataIn\n#DIMS FuncName\n'
                                '#DIMS Pairs,3\nFOR LOCAL,0,3\nCALLFORM %FuncName%, SUBSTRINGU(Pairs:LOCAL,0,1), '
                                'SUBSTRINGU(Pairs:LOCAL,1)\nNEXT\nRETURN\n@Sink(KeyX, ValueX)\n#DIMS KeyX\n#DIMS ValueX\nRETURN\n'})
                self.assertTrue(unit(result).issues)
                self.assertFalse(unit(result).ops)
                visit = unit(result, 'Visit')
                self.assertEqual(not visit.issues, accepted, visit.issues)
                if accepted:
                    self.assertEqual(visit.ops[1].routes, (('sink', ()),))
                    result.draft('dict.erb')

    def test_selector_roles(self):
        wire = self.packet('IF INRANGE(SELECTCOM,270,299)\nCALL Change\nLOCALS \'= RESULTS\n'
                           'CALLFORM Check{SELECTCOM}\nELSE\nTRYCCALLFORM Check{SELECTCOM}\nCATCH\nWAIT\nENDCATCH\nENDIF\nRETURN\n'
                           '@Change\nSELECTCOM = 702\nRETURN\n@Check270(Shown)\n#DIM Shown\nRETURN\n'
                           '@Check701(ARG)\nRETURN\n@Check702(PLAYER)\nRETURN PLAYER\n')
        ops = wire[0]['ops']
        self.assertEqual([op['kind'] for op in ops[:4]], ['if', 'call', 'string-store', 'call-form'])
        self.assertEqual(ops[3]['value']['fragments'][1]['bank'], 'SELECTCOM')
        self.assertIsNone(wire[4]['params'][0]['default'])
        routes = next(o for o in ops if o['kind'] == 'try-catch-form')['value']['routes']
        self.assertEqual({r['target']: r['steps'] for r in routes}, {2: ['default'], 3: ['default'], 4: ['omitted']})
