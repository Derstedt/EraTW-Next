"""F06: ordered method, native lookup and live array contracts."""
import json
import unittest

from tests.n01_proof import registration_proof
from tests.test_n01_f09_arrays import build, unit
from tools.n01.batch import Profile
from tools.n01.pack import _pack
from tools.n01.terms import Builtin, Literal, Slot, stable_index


class OrderedQueries(unittest.TestCase):
    def compile(self, body, declarations='', header=''):
        files = {'a.erb': '@SYSTEM_TITLE\n' + body + '\nRETURN\n' + declarations}
        if header:
            files['a.erh'] = header
        result = build(files)
        self.assertFalse([(u.name, e.code, e.at.line) for u in result.files['a.erb'] for e in u.issues])
        result.draft('a.erb')
        return result, json.loads(_pack(result))['units']

    def test_live_scalar_queries(self):
        for query, name, stable in [
                ('getchara(LOCAL)', 'GETCHARA', False), ('clientWidth()', 'CLIENTWIDTH', False),
                ('FIND_CHARADATA(TOSTR(LOCAL))', 'FIND_CHARADATA', False), ('CHKDATA(LOCAL)', 'CHKDATA', False),
                ('LOG10(LOCAL)', 'LOG10', True), ('ENCODETOUNI(CALLNAME:ARG,1)', 'ENCODETOUNI', True),
                ('CSVTALENT(ARG,LOCAL)', 'CSVTALENT', True), ('csvTalent(LOCAL,local:1)', 'CSVTALENT', True)]:
            with self.subTest(query=query):
                result, wire = self.compile('RESULT = ' + query)
                value = unit(result).ops[0].value.value
                self.assertEqual(value.name, name)
                self.assertEqual(stable_index(value), stable)
                self.assertEqual(json.dumps(wire).count('"name": "' + name + '"'), 1)
                if name == 'CSVTALENT':
                    self.assertEqual(value.args[1].bank, 'LOCAL')
        _, wire = self.compile('SELECTCASE CHKDATA(LOCAL)\nCASE 0\nRESULT = 2\nENDSELECT')
        self.assertEqual(wire[0]['ops'][0]['value']['name'], 'CHKDATA')

    def test_array_queries(self):
        header = '#DIM CHARADATA SAVEDATA RowsA,35\n#DIM SAVEDATA ScoreList,53\n#DIMS TagBlocks,20\n'
        for query, bank in [('SUMARRAY(rowsa:COUNT:0,0,27)', 'RowsA'), ('MATCH(TCVAR:30:0,390,394)', 'TCVAR'),
                            ('MINARRAY(scorelist,21,52)', 'ScoreList'), ('FINDLASTELEMENT(RankList,1)', 'RANKLIST'),
                            ('INRANGEARRAY(NOWEX,1,50,0,4)', 'NOWEX'),
                            ('INRANGECARRAY(TALENT:1,1,CHARANUM,1,CHARANUM)', 'TALENT'),
                            ('FINDELEMENT(tagblocks,ARGS,LOCAL,(LOCAL == 0 ? 1 # 2))', 'TagBlocks')]:
            with self.subTest(query=query):
                _, wire = self.compile('#DIM RankList,14\nRESULT = ' + query, header=header)
                head = wire[0]['ops'][0]['value']['value']['args'][0]
                self.assertEqual((head['type'], head['bank']), ('Slot', bank))

    def test_borrowed_search(self):
        for decl, params, needle in [('#DIM REF ListCell', 'ListCell', '0'),
                                      ('#DIMS REF ListCell\n#DIM LimitCell', 'ListCell,LimitCell', 'ARGS,0,LimitCell,1')]:
            with self.subTest(decl=decl):
                result, wire = self.compile('RETURN', '@ScanItems(' + params + ')\n' + decl +
                                            '\nLOCAL = FINDELEMENT(ListCell,' + needle + ')\nRETURN\n')
                self.assertEqual(unit(result, 'ScanItems').ops[0].value.value.args[0].indices, (0,))
                self.assertEqual(wire[1]['private'][0]['type'], 'PrivateRef')

    def test_sizes(self):
        result, _ = self.compile('{\n#DIMS CONST 分支文字 =\n"甲", "乙",\n"丙"\n}\n'
                                 'RESULT = VARSIZE("分支文字")\nREPEAT VARSIZE("MAXBASE")\nREND')
        ops = unit(result).ops
        self.assertEqual(ops[0].value.value, 3)
        self.assertEqual(ops[1].value.limit, Builtin('VARSIZE', (Literal('MAXBASE'),)))

    def test_ordered_methods(self):
        for name in ('Mbp', '睡眠時間'):
            with self.subTest(name=name):
                _, wire = self.compile(f'#DIM {name.upper()}\n{name} = {name.lower()}(LOCAL)',
                                       f'@{name}(ARG)\n#FUNCTION\nRETURNF ARG\n')
                store = wire[0]['ops'][0]['value']
                self.assertEqual((store['dest']['bank'], store['value']['target']), (name.upper(), 1))
        result, wire = self.compile("LOCALS '= labelof(2)",
            '@LabelOf(ARG, ModeId=7)\n#FUNCTIONS\n#DIM ModeId\nRETURNF "First"\n'
            '@LabelOf(ARG, ModeId=9)\n#FUNCTIONS\n#DIM ModeId\nRETURNF "Last"\n')
        self.assertEqual(len(wire), 3)
        self.assertEqual(unit(result).ops[0].value.value.args, (2, 7))
        self.assertEqual(wire[0]['ops'][0]['value']['value']['target'], 1)

    def test_padded_graph(self):
        graph = ('@DisplayName(ARG, OwnerId)\n#FUNCTIONS\n#DIM OwnerId\nCALLF MarkSeen(OwnerId)\n'
                 'RETURNF GetLabel(ARG,"Item")\n@MarkSeen(OwnerId)\n#FUNCTION\n#DIM OwnerId\n'
                 'CFLAG:OwnerId:1 = 1\n@GetLabel(ARG, ARGS)\n#FUNCTIONS\n#DIM TmpList,8\n'
                 'FOR LOCAL,0,2\nARRAYREMOVE TmpList,0,1\nNEXT\nVARSET TmpList\n'
                 'CALLFORMF %ARGS%{ARG}(ARG)\nRETURNF ARGS\n@Item1(ARG)\n#FUNCTION\nRETURNF ARG\n')
        for statement in ('PRINTFORM %displayname(LOCAL,ARG),22,LEFT%',
                          '#DIMS CaptionText\nCaptionText \'= @"%DisplayName(LOCAL,ARG),22,LEFT%{LIMIT(LOCAL,0,999),3}枚" + "　"'):
            with self.subTest(statement=statement):
                _, wire = self.compile(statement, graph)
                self.assertEqual(json.dumps(wire[0]).count('"target": 1'), 1)
                self.assertEqual(wire[1]['ops'][0]['value']['target'], 2)
                self.assertEqual(wire[3]['ops'][-2]['kind'], 'call-form-method')

    def test_rejections(self):
        for query in ['CHKDATA("save")', 'FIND_CHARADATA(1)', 'GETCHARA()', 'ENCODETOUNI(ARGS,ARGS)',
                      'MINARRAY(LOCAL+1)', 'INRANGECARRAY(LOCAL,1,2)', 'CSVTALENT(ARG,ARGS)',
                      'FINDLASTELEMENT(ARGS,0)', 'LOG10(ARGS)', 'CLIENTWIDTH(1)']:
            with self.subTest(query=query):
                self.assertTrue(unit(build({'a.erb': '@SYSTEM_TITLE\nRESULT = ' + query + '\nRETURN\n'})).issues)
        for tail in ['@Caption(ARG,ARG:1)\n#FUNCTIONS\nRETURNF Caption(ARG,ARG:1)',
                     '@Caption(ARG,ARG:1)\n#FUNCTIONS\nFLAG:0 = 1\nRETURNF ARGS',
                     '@Caption(ARG,ARG:1)\n#FUNCTIONS\nRETURNF ARGS\n@Caption\nRETURN']:
            with self.subTest(tail=tail):
                result = build({'a.erb': '@SYSTEM_TITLE\nPRINTFORM %Caption(1,2),22,LEFT%\nRETURN\n' + tail + '\n'})
                self.assertTrue(unit(result).issues)
        self.assertTrue(unit(build({'a.erb': '@SYSTEM_TITLE\nLOCAL = GETCHARA(0)\nRETURN\n'}, Profile.native_rules())).issues)


class RegistrationProof(unittest.TestCase):
    def test_ordered_text(self):
        from dataclasses import replace
        from tests.test_n01_wave7_order import NativeOrderTests

        declaration = b'@Caption(ARG)\n#FUNCTIONS\nRETURNF "caption"\n'
        root, result = NativeOrderTests.build(self, b'@SYSTEM_TITLE\nRETURN\n' + declaration, declaration)
        names = [s.path for s in result.manifest]
        self.assertEqual(registration_proof(result, names, root)['groups'], [[[1, 0, 1], [0, 1, 3]]])
        first = result.files['z/b.erb'][0]
        for bad in (replace(first, method=None, returns=None), replace(first, returns='int'),
                    replace(first, source_name='CAPTION')):
            with self.subTest(unit=bad), self.assertRaises(ValueError):
                result.files['z/b.erb'] = (bad,)
                registration_proof(result, names, root)
