"""Original N01 front-end fixtures; not VM or compatibility tests."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.n01.batch import Profile, Session
from tools.n01.compiler import State


class NarrativeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.session = Session()

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(text.encode() if isinstance(text, str) else text)
        return path

    def test_editable_copy_and_byte_map(self):
        raw = ('\ufeff; 不改注释\r\n@雨后\r\nIF FLAG:7\r\nPRINTW 伞还在这里。\r\n'
               'ELSE\r\nPRINTL 早安。\r\nENDIF\r\nRETURN 1').encode()
        src = self.write('a.erb', raw)
        profile = Profile(aliases=(('借用中', 7),))
        first = self.session.build(self.root, profile)
        unit, = first.files['a.erb']
        self.assertEqual([(op.kind, op.value) for op in unit.ops], [
            ('if-flag', 7), ('text', '伞还在这里。'), ('newline', None), ('wait', None),
            ('else', None), ('text', '早安。'), ('newline', None), ('end', None), ('return', 1)])
        line, start, end = unit.ops[3].at
        self.assertEqual((line, raw[start:end]), (4, 'PRINTW 伞还在这里。'.encode()))
        self.assertEqual(first.provenance()['sources'][0]['encoding'], 'utf-8-sig')
        draft = first.draft('a.erb')
        self.assertIn('若 借用中\n说 伞还在这里。\n等候', draft)
        path = self.write('copy/a.story', draft.replace('早安。', '你好。'))
        second = self.session.build(path.parent, profile, drafts=True)
        revised, = second.files['a.story']
        self.assertEqual(revised.ops[5].value, '你好。')
        self.assertEqual(second.summary()['inventory']['erb'], 0)
        self.assertEqual(src.read_bytes(), raw)
        missing = self.session.build(path.parent, drafts=True)
        self.assertEqual(missing.files['a.story'][0].issues[0].code, 'condition')

    def test_one_vote_per_source_and_no_partial_unit(self):
        self.write('ERB/whole.ERB', '@A\nPRINTL private\n@B\nWAIT')
        self.write('ERB/mix.erb', '@C\nWAIT\n@D\nCALLFORM %target%')
        self.write('ERB/failed.erb', '@E\nPRINTL hello\nUNKNOWN\n@F\nPRINTFORML {RAND:2}')
        self.write('ERB/bad.erb', b'\xef\xbb\xbf@G\n\xff')
        self.write('orphan.erb', 'WAIT\n@H\nRETURN 0')
        self.write('ERB/setup.erh', '; header')
        self.write('data.CSV', '1,example')
        result = self.session.build(self.root)
        report = result.summary()
        self.assertNotIn('private', json.dumps(report))
        self.assertNotIn('mix.erb', json.dumps(report))
        self.assertEqual(report['erb_subtree']['erb'], 4)
        self.assertEqual(report['inventory']['files'], {'GENERATED': 1, 'LEGACY': 1, 'BLOCKED': 3})
        self.assertEqual(report['inventory']['units'], {'GENERATED': 4, 'LEGACY': 2, 'BLOCKED': 3})
        self.assertEqual(result.files['ERB/bad.erb'][0].issues[0].at, (2, 6, 7))
        self.assertFalse(result.files['ERB/failed.erb'][0].ops)
        with self.assertRaises(ValueError):
            result.draft('ERB/mix.erb')

    def test_relink_and_invalidation(self):
        self.write('entry.erb', '@Entry\nCALL NEXT')
        self.write('next.erb', '@next\nRETURN 0')
        self.write('shared.erh', '; v1')
        cold = self.session.build(self.root)
        self.assertEqual(cold.summary()['inventory']['files']['GENERATED'], 2)
        self.assertEqual(self.session.build(self.root).reused, 2)
        self.write('next.erb', '@next\nCALL Entry\nCALL Absent')
        changed = self.session.build(self.root)
        self.assertEqual(changed.reused, 1)
        self.assertEqual(changed.files, Session().build(self.root).files)
        self.assertEqual(changed.files['entry.erb'][0].state, State.BLOCKED)
        self.write('shared.erh', '; v2')
        self.assertEqual(self.session.build(self.root).reused, 0)
        self.assertEqual(self.session.build(self.root, Profile(config='new')).reused, 0)
        self.write('duplicate.erb', '@NEXT\nWAIT')
        self.assertEqual(self.session.build(self.root).summary()['inventory']['files']['BLOCKED'], 3)

    def test_structured_round_trip(self):
        raw = ('@entry\nLOCAL = 1 + 2 * 3 ; note\nSIF LOCAL\nPRINTFORMW  %CALLNAME:TARGET%;{LOCAL}\n'
               'IF LOCAL || RESULT && ARG\nCALL echo, LOCAL\nELSEIF LOCAL == 2\nRETURN\nENDIF\n'
               '@echo(ARG)\nSELECTCASE ARG\nCASE 1, 2\nRETURN ARG\nCASEELSE\nRETURN 0\nENDSELECT').encode()
        self.write('flow.erb', raw)
        build = self.session.build(self.root)
        entry, echo = build.files['flow.erb']
        self.assertEqual(entry.state, State.GENERATED)
        self.assertEqual([op.kind for op in entry.ops], [
            'store', 'if', 'format', 'newline', 'wait', 'end', 'if', 'call', 'elseif', 'return', 'end'])
        self.assertEqual(entry.ops[0].value.value.args[1].op, '*')
        # Emuera logical operators have equal priority, unlike Python or C.
        guard = entry.ops[6].value
        self.assertEqual((guard.op, guard.args[0].op), ('&&', '||'))
        self.assertEqual(entry.ops[5].at.line, 3)
        self.assertEqual(entry.ops[4].at.line, 4)
        self.assertEqual(echo.ops[1].value, (1, 2))
        draft = build.draft('flow.erb')
        self.assertIn('插值说  %CALLNAME:TARGET%;{LOCAL:0}', draft)
        self.assertIn('调用 echo(LOCAL:0)', draft)
        self.write('copy/flow.story', draft)
        rebound = self.session.build(self.root / 'copy', drafts=True)
        self.assertEqual(rebound.draft('flow.story'), draft)

    def test_refuse_incomplete_semantics(self):
        self.write('callee.erb', '@echo, ARG\nRETURN ARG')
        for n, body in enumerate(('CALL echo()', 'SIF LOCAL\nIF 1\nENDIF', 'SIF 1',
                                  'LOCAL = 2 +', 'PRINTFORML %NAME:TARGET', 'IF 1\nELSE\nELSEIF 1\nENDIF',
                                  'SELECTCASE 1\nCASE 2\nENDIF', '[SKIPSTART]\nWAIT',
                                  'IF 1\nLOCAL = MISSING\nENDIF', 'WAIT\n;!; UNKNOWN')):
            self.write(f'{n}.erb', f'@probe{n}\n{body}')
        self.write('skip.erb', '@skip\n[SKIPSTART]\nUNKNOWN\n[SKIPEND]\nRETURN 1')
        self.write('legacy.erb', '@dynamic\nCALLFORM %name%')
        build = self.session.build(self.root)
        inventory = build.summary()['inventory']
        self.assertEqual(inventory['files'], {'GENERATED': 2, 'LEGACY': 1, 'BLOCKED': 10})
        self.assertEqual(inventory['sole_blocker']['arity'], 1)
        self.assertEqual(build.files['skip.erb'][0].ops[0].at.line, 5)
        self.assertFalse(build.files['8.erb'][0].ops)

    def test_only_unique_static_bindings(self):
        self.write('shared.erh', '#DEFINE LIMIT_VALUE 4')
        self.write('CSV/Talent.csv', '; example\n7,细心')
        self.write('main.erb', '@entry\nLOCAL = TALENT:TARGET:细心 + LIMIT_VALUE\n'
                   'SELECTCASE LOCAL\nCASE 1 TO 4\nRETURN LOCAL\nENDSELECT')
        result = self.session.build(self.root)
        self.assertEqual(result.symbols.names['TALENT', '细心'].line, 2)
        self.assertIn('赋值 LOCAL:0 = (TALENT:TARGET:7 + 4)', result.draft('main.erb'))
        self.assertIn('取值 1 TO 4', result.draft('main.erb'))
        self.write('CSV/Talent.csv', '7,细心\n8,细心')
        ambiguous = self.session.build(self.root)
        self.assertEqual(ambiguous.reused, 0)
        self.assertEqual(ambiguous.files['main.erb'][0].state, State.BLOCKED)
        self.write('CSV/Talent.csv', '7,细心')
        self.write('shared.erh', '#DEFINE LIMIT_VALUE 4\n#DEFINE LIMIT_VALUE 5')
        self.assertEqual(self.session.build(self.root).files['main.erb'][0].state, State.BLOCKED)

    def test_dialect_unknown_forbidden_and_explicit(self):
        from tools.n01.terms import Draw, Slot

        self.write('entry.erb', '@entry\nCALL helper()')
        self.write('helper.erb', '@helper\nSIF TALENT:2\nRETURN RAND:7\nRETURN RAND:0')
        missing = self.session.build(self.root)
        self.assertEqual(missing.files['entry.erb'][0].issues[0].code, 'callee')
        self.assertEqual(missing.files['entry.erb'][0].issues[0].via, ('helper.erb', 0))
        self.assertNotIn('helper.erb', json.dumps(missing.summary()))
        self.assertEqual(missing.files['helper.erb'][0].issues[0].code, 'expression-implicit-target')
        with self.assertRaises(ValueError):
            Profile(system_no_target=False)
        with self.assertRaises(ValueError):
            Profile(config='synthetic', compati_rand=1)
        for no_target, compat, code in ((True, True, 'target-forbidden'), (False, False, 'random-bound')):
            profile = Profile(config='synthetic', system_no_target=no_target, compati_rand=compat)
            rejected = self.session.build(self.root, profile)
            self.assertEqual(rejected.reused, 0)
            self.assertEqual(rejected.files['helper.erb'][0].issues[0].code, code)
            self.assertFalse(rejected.files['entry.erb'][0].ops)
        selected = Profile(config='synthetic', system_no_target=False, compati_rand=True)
        result = self.session.build(self.root, selected)
        self.assertEqual(result.reused, 0)
        self.assertEqual(result.summary()['inventory']['files']['GENERATED'], 2)
        ops = result.files['helper.erb'][0].ops
        self.assertEqual([o.value for o in ops], [Slot('TALENT', ('TARGET', 2)), Draw(32768, 7), None, 0])
        self.assertIn('TALENT:TARGET:2', result.draft('helper.erb'))
        self.write('helper.erb', '@helper\nRETURN RAND:7')
        direct = self.session.build(self.root, Profile(config='synthetic', compati_rand=False))
        self.assertEqual(direct.files['helper.erb'][0].ops[0].value, Draw(7))

    def test_method_and_private_scope(self):
        profile = Profile(config='synthetic', verified_methods=('score',))
        self.write('units.erb', '@entry\n#DIM scratch, 3\nVARSET scratch\nscratch:1++\n'
                   'LOCAL += score(scratch:1)\nRETURN LOCAL\n@score(ARG)\n#FUNCTION\n'
                   '#DIM DYNAMIC scratch\nscratch = ARG\nRETURNF scratch + 1')
        self.assertFalse(self.session.build(self.root).files['units.erb'][0].ops)
        build = self.session.build(self.root, profile)
        first, second = build.files['units.erb']
        self.assertEqual(build.reused, 0)
        self.assertEqual(first.private[0][:3], ('SCRATCH', 3, False))
        self.assertEqual(second.private[0][:3], ('SCRATCH', 1, True))
        self.assertEqual([op.kind for op in first.ops], ['fill', 'store', 'store', 'return'])
        self.assertEqual(second.ops[-1].kind, 'return-method')
        self.assertIn('整列 SCRATCH, 0', build.draft('units.erb'))
        self.write('bad.erb', '@leak\nRETURN scratch\n@wrong\nCALL score, 1\n@badarity\nRETURN score()')
        failures = self.session.build(self.root, profile).files['bad.erb']
        self.assertEqual([u.issues[0].code for u in failures], ['operands-symbol', 'dispatch', 'arity'])
        self.write('units.erb', '@score(ARG)\n#FUNCTION\nWAIT\nRETURNF ARG')
        self.assertEqual(self.session.build(self.root, profile).files['units.erb'][0].state, State.BLOCKED)

    def test_event_dispatch_requires_exact_identity(self):
        self.write('events.erb', '@eventNotes\nRETURN 1\n@EVENTCOM\nWAIT\n@BEFORE_ERROR\nWAIT')
        self.write('calls.erb', '@one\nCALL eventNotes\n@two\nCALL EVENTCOM\n@three\nCALL BEFORE_ERROR')
        one, two, three = self.session.build(self.root).files['calls.erb']
        self.assertEqual(one.state, State.GENERATED)
        self.assertEqual([two.issues[0].code, three.issues[0].code], ['dispatch', 'dispatch'])

    def test_fail_closed(self):
        self.write('bad.erb', '@test\nIF FLAG:1\nWAIT')
        self.write('empty.erb', '; comment')
        self.write('other.erb', '@other\nWAIT')
        result = self.session.build(self.root)
        self.assertEqual(result.files['bad.erb'][0].issues[0].code, 'unclosed-if')
        self.assertEqual(result.files['empty.erb'][0].state, State.BLOCKED)
        with patch.object(Path, 'read_bytes', side_effect=OSError):
            failed = self.session.build(self.root)
        self.assertEqual(failed.summary()['inventory']['files']['BLOCKED'], 3)
        with patch.object(Path, 'iterdir', side_effect=OSError), self.assertRaises(OSError):
            self.session.build(self.root)
