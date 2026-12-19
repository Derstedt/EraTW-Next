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

    def test_debug_call_preserves_guard_and_location(self):
        profile = Profile.native_rules()
        self.write('capacity.erh', '#DIM CONST Petals = 4')
        self.write('trace.erb', '@Garden\n#DIMS Notes, (Petals + 1)\n\t;#; CALLF CountPetals(Notes:4)\n'
                   'VARSET RESULTS\n@CountPetals(ARGS)\n#FUNCTION\nRETURNF 1')
        build = self.session.build(self.root, profile)
        ops = build.files['trace.erb'][0].ops
        self.assertEqual([(x.kind, x.at.line) for x in ops],
                         [('debug-if', 3), ('call-method', 3), ('debug-end', 3), ('fill', 4)])
        path = self.write('copy/trace.story', build.draft('trace.erb'))
        rebound = self.session.build(path.parent, profile, drafts=True).files[path.name][0].ops
        self.assertEqual([(o.kind, o.value) for o in ops], [(o.kind, o.value) for o in rebound])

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

    def test_ir14_conflicts_and_closed_calls(self):
        profile = Profile.native_rules()
        self.write('vars.erh', '#DIM CurrentScore')
        self.write('a.erb', '@Root\nCurrentScore = 4\nTRYCCALLFORM Leaf{ARG}\nCATCH\nWAIT\nENDCATCH')
        self.assertTrue(self.session.build(self.root, profile).files['a.erb'][0].ops)
        self.write('b.erb', '@Leaf2\nUNKNOWN')
        self.assertEqual(self.session.build(self.root, profile).files['a.erb'][0].issues[0].code, 'callee')
        self.write('b.erb', '@Leaf2\n#DIM currentscore\nWAIT')
        self.assertFalse(self.session.build(self.root, profile).files['a.erb'][0].ops)
        self.write('b.erb', '@Leaf2\nWAIT')
        for bad in ('CATCH', 'TRYCCALLFORM Leaf{ARG}\nENDCATCH', 'TRYCCALLFORM Leaf{ARG},2\nCATCH\nENDCATCH',
                    'TRYCCALLFORM Leaf{ARG}\nCATCH\nCATCH\nENDCATCH', 'RETURN GROUPMATCH(1,"x")',
                    'RETURN STRCOUNT(1,2)', 'CurrentScore:1 = 3', 'RETURN 1 ? "x" # 2'):
            self.write('a.erb', '@Root\n' + bad)
            self.assertTrue(self.session.build(self.root, profile).files['a.erb'][0].issues, bad)

    def test_text_store_limits_and_nested_dependencies(self):
        profile = Profile.native_rules()
        for n, statement in enumerate(("RESULTS '= 1", "ARGS '= 1,2", 'CALLNAME:TARGET = x',
                                       'CSTR:(RAND:3):0 = x', 'STR:2147483648 = x', 'LOCALS += ARG',
                                       'RETURN STRLEN(ARGS)', 'RETURN STRLENS(2)', 'RETURN GETBIT(1,64)',
                                       'RETURN FINDELEMENT(FLAG,"x")', 'RETURN FINDELEMENT(CHARANUM,1)',
                                       'RETURN FINDELEMENT(FLAG:1,2)', 'RETURN FINDCHAR(FLAG,2)')):
            self.write(f'bad/{n}.erb', f'@Bad{n}\n{statement}')
        for group in self.session.build(self.root / 'bad', profile).files.values():
            self.assertFalse(group[0].ops)
        self.write('a.erb', "@Root\nLOCALS '= TOSTR(ABS(Probe()))")
        self.write('b.erb', '@Probe\n#FUNCTION\nRETURNF 1')
        self.assertTrue(self.session.build(self.root, profile).files['a.erb'][0].ops)
        self.write('b.erb', '@Probe\n#FUNCTION\nRETURNF MISSING')
        self.assertEqual(self.session.build(self.root, profile).files['a.erb'][0].issues[0].code, 'callee')
        self.write('b.erb', '@Probe\n#FUNCTION\nRETURNF 1\n@Abs\nWAIT')
        self.assertFalse(self.session.build(self.root, profile).files['a.erb'][0].ops)

    def test_native_rules_relink_and_refusals(self):
        native = Profile.native_rules()
        self.write('a.erb', '@Parent\nTRYCALLFORM Child{ARG}')
        self.assertTrue(self.session.build(self.root, native).files['a.erb'][0].ops)
        for target in ('@Child1\nUNKNOWN', '@Child1\n#FUNCTION\nRETURNF 1', '@Child1(bad)\nWAIT',
                       '@Child1\nWAIT\n@child1\nWAIT', '@[[unresolved]]\nWAIT',
                       '@Child1\nCALL Parent\nCALL Missing'):
            self.write('b.erb', target)
            self.assertFalse(self.session.build(self.root, native).files['a.erb'][0].ops, target)
        self.write('b.erb', '@Child1(ARG)\nWAIT')
        self.assertTrue(self.session.build(self.root, native).files['a.erb'][0].ops)
        self.write('a.erb', '@Parent\nRETURN Score(1)')
        self.write('b.erb', '@Score(ARG)\n#FUNCTION\nRETURNF ARG')
        self.assertTrue(self.session.build(self.root, native).files['a.erb'][0].ops)
        for target in ('@Score(ARG)\n#FUNCTION\nIF ARG\nRETURNF 1',
                       '@Score(ARGS)\n#FUNCTION\nRETURNF 0\n@ToStr\nWAIT', '@Score(ARG)\nRETURN 0',
                       '@Score(ARG)\n#FUNCTION\nRETURNF ARG\n@score\nWAIT'):
            self.write('b.erb', target)
            self.assertFalse(self.session.build(self.root, native).files['a.erb'][0].ops, target)
        for i, statement in enumerate(('TRYCALLFORM Child{ARG},,1', 'TRYCALLFORM Child{ARG}()',
                                       'TRYCALLFORM Child{1+1}', 'RETURN RAND:0',
                                       'PRINTFORM %CSVCSTR(1,2147483648)%', 'PRINTFORM %CSVCSTR(1,ARG)%')):
            self.write(f'bad/{i}.erb', f'@Bad{i}\n{statement}')
        self.write('bad/host.erb', '@MAX(ARG)\n#FUNCTION\nRETURNF ARG')
        self.write('bad/csv.erb', '@Read\nPRINTFORM %CSVCSTR(0,1)%\n@CsvCstr\nUNKNOWN')
        for units in self.session.build(self.root / 'bad', native).files.values():
            self.assertFalse(units[0].ops)

    def test_verified_numeric_head_and_skip_inventory(self):
        from collections import Counter
        from tools.n01 import batch
        from tools.n01.symbols import PackageNames, builtin_conflicts

        profile = Profile.native_rules()
        raw = ('@Before\n{\nSIF ARG ==\n[[Dawn]]\n}\nWAIT\n[SKIPSTART]\n@Ghost1\n@Ghost2\n'
               '@ExistCsv\n[SKIPEND]\n@After\n[[Dawn]] + 1\n').encode()
        self.write('A.erb', raw)  # sorted before CSV
        table = self.write('CSV/_Rename.csv', '0,Dawn\n')
        self.write('Retry.erb', '@RetryNote(ARG)\n#FUNCTION\nIF !EXISTCSV(ARG)\nARG += 1\nRESTART\nENDIF\nRETURNF ARG')
        with patch.object(batch, 'bind', wraps=batch.bind) as link:
            build = self.session.build(self.root, profile)
        package = link.call_args.kwargs['package']
        self.assertFalse(package.opaque)
        self.assertEqual(package.labels, Counter({'before': 1, 'after': 1, 'retrynote': 1}))
        self.assertEqual(package.labels, Counter(u.name for group in build.files.values() for u in group if u.name))
        self.assertIn('重启方法\n', build.draft('Retry.erb'))
        self.assertEqual(build.files['A.erb'][1].header.line, 12)
        for changed in (raw.replace(b'Dawn', b'dawn'), raw.replace(b'[SKIPEND]', b'[IF_DEBUG]\n[SKIPEND]'),
                        raw.replace(b'[SKIPEND]', b''), raw.replace(b'[[Dawn]] + 1', b'[[Dawn]] + [[Missing]]')):
            scan = PackageNames()
            builtin_conflicts(changed, scan, erb=True, numeric_renames=build.symbols.numeric_renames)
            self.assertTrue(scan.opaque or scan.labels['ghost1'])
        table.write_bytes(b'0,Dawn\n1,Dawn')
        self.assertFalse(self.session.build(self.root, profile).files['Retry.erb'][0].ops)

    def test_revoked_method_grants_do_not_leak_into_callers(self):
        from tools.n01 import batch

        profile = Profile.native_rules()
        self.write('entry.erb', '@Watch\nIF TwinNote() == 1\nWAIT\nENDIF')
        good = '@TwinNote\n#FUNCTION\nRETURNF 1\n'
        for body in (good, good.replace('RETURNF 1', '#LOCALSIZE 200\n#DIM SavedCount\nRETURNF 1'),
                     good.replace('RETURNF 1', 'RETURNF LOCAL'), good):
            self.write('left.erb', body)
            self.write('right.erb', body)
            with patch.object(batch, 'bind', wraps=batch.bind) as link, \
                    patch.object(Path, 'read_bytes', autospec=True, side_effect=Path.read_bytes) as reads:
                build = self.session.build(self.root, profile)
            self.assertEqual((link.call_count, reads.call_count), (1, 3))
            watch, = build.files['entry.erb']
            if body == good:
                self.assertTrue(watch.ops and build.method_groups)
            else:
                self.assertNotIn('twinnote', build.symbols.methods)
                self.assertEqual((watch.state, watch.issues[0].code), (State.LEGACY, 'expression-function'))
                self.assertFalse(build.method_groups)

    def test_manifest_builtins_and_cached_shadows(self):
        from tools.n01.symbols import BUILTINS, builtin_conflicts

        uses = (b'@Entry(ARG=GETSTYLE())\r{\r\nIF GETCOLOR() ==\n[[tone]] + 1\n}\r'
                b'{\n#DIMS labels =\n@"%UNICODE(0x41)%"\n}')
        self.assertFalse(builtin_conflicts(uses))
        self.assertEqual(builtin_conflicts(uses + b'\r@[[maybe]]'), BUILTINS)
        self.assertEqual(builtin_conflicts(uses + b'\r@Unicode(ARG)\r{\n#DIM\nGetStyle\n}'), {'UNICODE', 'GETSTYLE'})
        self.write('a.erb', '@Entry\nPRINTFORM %UNICODE(0x41)%\nRETURN GETSTYLE() + GETCOLOR()')
        known = self.session.build(self.root)
        self.assertEqual(known.files['a.erb'][0].state, State.GENERATED)
        self.assertEqual(self.session.build(self.root).reused, 1)
        for name, text in (('z.erb', '@Unicode\nRETURN 0'), ('z.erb', '@GETSTYLE\n#FUNCTION\nRETURNF 0'),
                           ('z.erb', '@Elsewhere\n#DIM STATIC getcolor'), ('z.erh', '#DEFINE UNICODE 3'),
                           ('z.erh', '{\n#DIM\nGETSTYLE\n}'), ('z.erb', b'\xff'),
                           ('z.story', '场景 Other\n私有 STATIC getcolor, 1\n返回 1')):
            with self.subTest(shadow=text):
                shadow = self.write(name, text)
                changed = self.session.build(self.root, drafts=True)
                self.assertFalse(changed.files['a.erb'][0].ops)
                self.assertEqual(changed.files, Session().build(self.root, drafts=True).files)
                shadow.unlink()
                self.assertEqual(self.session.build(self.root).files, known.files)

    def test_getmillisecond_host_function_exact(self):
        from tools.n01.terms import Builtin

        profile = Profile.native_rules()
        self.write('a.erb', '@Entry\nRETURN GETMILLISECOND()')
        known = self.session.build(self.root, profile)
        unit, = known.files['a.erb']
        self.assertEqual((unit.state, unit.ops[0].value), (State.GENERATED, Builtin('GETMILLISECOND', ())))
        for bad in ('RETURN GETMILLISECOND(1)', 'RETURN GETMILLISECOND(ARG)', 'RETURN GETSECOND()'):
            with self.subTest(bad=bad):
                self.write('a.erb', '@Entry\n' + bad)
                self.assertFalse(self.session.build(self.root, profile).files['a.erb'][0].ops)
        self.write('a.erb', '@Entry\nRETURN GETMILLISECOND()')
        for name, shadow in (('b.erb', '@GETMILLISECOND\n#FUNCTION\nRETURNF 0'),
                             ('b.erb', '@Other\n#DIM GETMILLISECOND'),
                             ('b.erb', '@Other\n#DIM STATIC getmillisecond'),
                             ('b.erh', '#DEFINE GETMILLISECOND 3')):
            with self.subTest(shadow=shadow):
                path = self.write(name, shadow)
                self.assertFalse(self.session.build(self.root, profile).files['a.erb'][0].ops)
                path.unlink()
        self.assertEqual(self.session.build(self.root, profile).files['a.erb'][0].state, State.GENERATED)

    def test_times_decimal_factor_with_source_whitespace(self):
        profile = Profile.native_rules()
        self.write('a.erb', '@SYSTEM_TITLE\nTIMES SOURCE:0 ,\u30000.5\nTIMES SOURCE:0, 0.5\u3000')
        unit, = self.session.build(self.root, profile).files['a.erb']
        self.assertEqual(unit.state, State.GENERATED)
        self.assertEqual([op.kind for op in unit.ops], ['times', 'times'])
        self.assertEqual([op.value[1] for op in unit.ops], ['0.5', '0.5'])
        for line in ('TIMES SOURCE:0, 1', 'TIMES SOURCE:0, 1e2', 'TIMES SOURCE:0,',
                     'TIMES SOURCE:0, 1.0000000000000000', 'TIMES SOURCE:0, .5'):
            self.write('a.erb', '@SYSTEM_TITLE\n' + line)
            self.assertFalse(self.session.build(self.root, profile).files['a.erb'][0].ops, line)

    def test_unicode_padding_and_plain_draft(self):
        from tools.n01.terms import PaddedLiteral
        self.write('a.erb', '@Entry\nPRINTFORMW x%UNICODE(0x41)*256%%UNICODE(0x4E2D)%y\n'
                   r'PRINTPLAINFORM [4]\%ARGS\%\{a\}\\' '\n'
                   'PRINTFORML %"Q,R",0%|%"中",3,LEFT%|%"",4096,RIGHT%')
        build = self.session.build(self.root)
        ops = build.files['a.erb'][0].ops
        self.assertEqual([op.kind for op in ops], ['text', 'newline', 'wait', 'plain-format', 'format', 'newline'])
        self.assertEqual(ops[0].value, 'x' + 'A' * 256 + '中y')
        self.assertEqual(ops[3].value, '[4]%ARGS%{a}\\')
        self.assertEqual(ops[4].value.fragments[::2], (PaddedLiteral('Q,R', 0, None),
                         PaddedLiteral('中', 3, 'LEFT'), PaddedLiteral('', 4096, 'RIGHT')))
        draft = build.draft('a.erb')
        self.write('copy/a.story', draft)
        self.assertEqual(Session().build(self.root / 'copy', drafts=True).draft('a.story'), draft)
        for part in ('UNICODE(0x41)*257', 'UNICODE(0x41)*0', 'UNICODE(0x41)*ARG', 'UNICODE(0xD800)',
                     'UNICODE(0x10000)', 'UNICODE(0x0A)', 'UNICODE(0x25)', 'UNICODE(0x5B)', 'UNICODE(0x5C)',
                     'UNICODE(0x7B)', 'UNICODE(0x31)', '"x",-1', '"x",4097', '"x",3,left', '"x",ARG',
                     '"x",3,LEFT,RIGHT', '"🙂",3', r'"\s",2', '"[1]",3', '"{ARG}",3'):
            with self.subTest(part=part):
                self.write('a.erb', f'@Entry\nPRINTFORM %{part}%')
                self.assertFalse(self.session.build(self.root).files['a.erb'][0].ops)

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
        # ARG has an implicit zero default. Excess arguments, not omission,
        # require an unverified compatibility option.
        for n, body in enumerate(('CALL echo(1, 2)', 'SIF LOCAL\nIF 1\nENDIF', 'SIF 1',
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

    def test_scalar_header_constants(self):
        self.write('relay.erb', '@relay(ARG)\nSELECTCASE ARG\nCASE 起点 TO Peak_Level, IS > Peak_Level\n'
                   'CALL echo(Peak_Level)\nENDSELECT\n@echo(ARG)\nRETURN ARG')
        self.write('limits.erh', '#DIM CONST 起点 = 0\n#DIM CONST Peak_Level = 0x24')
        result = self.session.build(self.root)
        self.assertIn('取值 0 TO 36, IS > 36\n调用 echo(36)', result.draft('relay.erb'))
        self.assertEqual(result.symbols.constants['Peak_Level'].line, 2)
        for bad in ('#DIM CONST PEAK_LEVEL = 36', '#DIMS CONST Peak_Level = "36"',
                    '#DIM CONST Peak_Level = 1, 2', '#DIM CONST Peak_Level = 0x8000000000000000',
                    '#DIM CONST Peak_Level = 9223372036854775808', '#DIM Peak_Level = 36',
                    '[SKIPSTART]\n#DIM CONST Peak_Level = 36\n[SKIPEND]', '{\n#DIM CONST Peak_Level = 36\n}'):
            self.write('limits.erh', '#DIM CONST 起点 = 0\n' + bad)
            self.assertFalse(self.session.build(self.root).files['relay.erb'][0].ops)
        self.write('limits.erh', '#DIM CONST 起点 = 0\n#DIM CONST Peak_Level = 36')
        self.write('other.erh', '#DEFINE peak_level 1')
        self.assertFalse(self.session.build(self.root).files['relay.erb'][0].ops)

    def test_scalar_header_inline_comments(self):
        self.write('title.erb', '@SYSTEM_TITLE\nRETURN Sea_Level')
        for marker in (';!;', ';#;', '; ordinary'):
            with self.subTest(marker=marker):
                self.write('limits.erh', f'#DIM CONST Sea_Level = 1{marker} + 2\r\n'
                                         f'#DEFINE MAX_LEVEL 7 {marker} + 2\r\n')
                result = self.session.build(self.root)
                unit, = result.files['title.erb']
                if marker == '; ordinary':
                    self.assertEqual(unit.ops[0].value, 1)
                    self.assertEqual(result.symbols.macros['MAX_LEVEL'].number, 7)
                else:
                    self.assertIsNone(result.symbols.constant('Sea_Level'))
                    self.assertNotIn('MAX_LEVEL', result.symbols.macros)
                    self.assertFalse(unit.ops)
                    with self.assertRaisesRegex(ValueError, 'limits.erh:1: unsupported header'):
                        self.session.build(self.root, native=True)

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

    def test_gcreate_three_argument_native_form(self):
        from tools.n01.terms import Slot

        profile = Profile.native_rules()
        self.write('ok.erb', '@probe\n#DIM GID\nGCREATE GID, 100, 100')
        unit, = self.session.build(self.root, profile).files['ok.erb']
        self.assertEqual((unit.state, len(unit.ops), unit.ops[0].kind), (State.GENERATED, 1, 'gcreate'))
        gid, width, height = unit.ops[0].value
        self.assertEqual((gid, width, height), (Slot('GID', (0,)), 100, 100))
        for line in ('GCREATE GID, 0, 100', 'GCREATE GID, 100, 8193', 'GCREATE GID, 100',
                     'GCREATE GID, ARG, 100', 'GCREATE RAND:2, 100, 100', 'GCREATE -1, 100, 100'):
            self.write('bad.erb', '@bad\n#DIM GID\n' + line)
            rejected = self.session.build(self.root, profile).files['bad.erb'][0]
            self.assertNotEqual(rejected.state, State.GENERATED, line)
            self.assertFalse(rejected.ops, line)
        self.write('bad.erb', '@bad\n#DIM GCREATE\nGCREATE 0, 100, 100')
        self.assertNotEqual(self.session.build(self.root, profile).files['bad.erb'][0].state, State.GENERATED)

    def test_loops_transfer_and_output_round_trip(self):
        from tools.n01.terms import Counted, Slot

        raw = ('\ufeff@demo\r\nFOR LOCAL, 3, 0, -1\r\nWHILE ARG\r\nSIF LINECOUNT\r\nBREAK\r\n'
               'WEND\r\nCONTINUE\r\nNEXT\r\nDO\r\nDRAWLINE\r\nLOOP ARG\r\n'
               'REPEAT 2\r\nBREAK\r\nREND\r\nSETCOLOR 1, 2, 3\r\nSETBGCOLOR 0xA0B0C0\r\n'
               'CLEARLINE 1\r\nRESETBGCOLOR\r\nJUMP quiet\r\n@quiet\r\n; no output').encode()
        self.write('loop.erb', raw)
        result = self.session.build(self.root)
        demo, quiet = result.files['loop.erb']
        self.assertEqual(demo.state, State.GENERATED)
        self.assertEqual(demo.ops[0].value, Counted(Slot('LOCAL', (0,)), 3, 0, -1))
        self.assertEqual([op.value for op in demo.ops if op.kind in ('break', 'continue')],
                         ['while', 'for', 'repeat'])
        self.assertEqual([op.value for op in demo.ops if op.kind in ('foreground', 'background')],
                         [0x010203, 0xA0B0C0])
        self.assertEqual(demo.ops[-1].kind, 'jump')
        self.assertEqual(quiet.ops[0][:2], ('fallthrough', 0))
        for op, expected in ((demo.ops[0], b'FOR LOCAL, 3, 0, -1'), (quiet.ops[0], b'@quiet')):
            self.assertEqual(raw[op.at.start:op.at.stop], expected)
        draft = result.draft('loop.erb')
        self.assertIn('转入 quiet()', draft)
        self.write('copy/loop.story', draft)
        self.assertEqual(self.session.build(self.root / 'copy', drafts=True).draft('loop.story'), draft)

    def test_local_retries_and_disabled_braces(self):
        raw = (b'@entry\r\nSELECTCASE ARG\r\nCASE 1\r\n$Again\r\nINPUT\r\n'
               b'SIF RESULT == 0\r\nGOTO Again\r\nCASEELSE\r\nRETURN 2\r\nENDSELECT\r\n'
               b'[SKIPSTART]\r\n{\r\n@entry\r\n}\r\n[SKIPEND]\r\nRETURN 3')
        self.write('retry.erb', raw)
        build = self.session.build(self.root)
        unit, = build.files['retry.erb']
        self.assertEqual([o.kind for o in unit.ops], ['select', 'case', 'do', 'input-int', 'if',
                         'continue', 'end', 'break', 'loop', 'default', 'return', 'end-select', 'return'])
        for i, expected in ((2, b'$Again'), (5, b'GOTO Again')):
            at = unit.ops[i].at
            self.assertEqual(raw[at.start:at.stop], expected)
        self.assertEqual([unit.ops[i].value for i in (5, 7, 8)], ['do', 'do', 1])
        self.assertIn('继续循环\n结束\n跳出\n循环若 1', build.draft('retry.erb'))
        self.write('nested.erb', '@nested\n$Outer\n$Inner\nSIF ARG\nGOTO Inner\nSIF FLAG:2\nGOTO Outer\nRETURN 1')
        self.write('arms.erb', '@arms\n$Retry\nIF ARG\nGOTO Retry\nELSE\nRETURN 1\nENDIF\n'
                   '$Choice\nSELECTCASE ARG\nCASE 1\nGOTO Choice\nCASEELSE\nRETURN 2\nENDSELECT')
        revised = self.session.build(self.root)
        self.assertEqual(revised.draft('nested.erb').count('循环若 1'), 2)
        self.assertEqual(revised.draft('arms.erb').count('循环若 1'), 2)

        menu = '$Again\nFOR LOCAL, 1, 5\nPRINTBUTTON @"item {LOCAL}", LOCAL\nNEXT\n'
        self.write('menu.erb', '@menu\n' + menu + 'INPUT\nSIF RESULT > 4\nGOTO Again\nRETURN RESULT')
        self.write('escape.erb', '@escape\n$Again\nFOR LOCAL, 1, 5\nGOTO Again\nNEXT')
        self.write('enter.erb', '@enter\nFOR LOCAL, 1, 5\n$Again\nNEXT\nGOTO Again')
        native = self.session.build(self.root, Profile.native_rules())
        self.assertEqual([op.kind for op in native.files['menu.erb'][0].ops],
                         ['do', 'for', 'button', 'next', 'input-int', 'if', 'continue', 'end', 'break', 'loop', 'return'])
        for name in ('escape.erb', 'enter.erb'):
            self.assertFalse(native.files[name][0].ops)

    def test_core66_floor_local_anchors(self):
        raw26 = (b'@r26\nIF ARG\nIF FLAG:1\nWAIT\nELSE\n$Orphan\nWAIT\n'
                 b'ENDIF\nELSE\nWAIT\nENDIF')
        self.write('r26.erb', raw26)
        raw25 = (b'@r25\nIF ARG\nIF FLAG:1\n$Inner\nIF FLAG:2\nWAIT\n'
                 b'ELSE\nGOTO Inner\nENDIF\nENDIF\nENDIF\n$Root\nWAIT')
        self.write('r25.erb', raw25)
        raw_missing = b'@missing\n$Inner\nWAIT\nGOTO Absent'
        self.write('missing.erb', raw_missing)
        build = self.session.build(self.root, Profile.native_rules())

        r26, = build.files['r26.erb']
        self.assertEqual(r26.state, State.GENERATED)
        orphan, = (op for op in r26.ops if op.kind == 'local-anchor')
        self.assertEqual(raw26[orphan.at.start:orphan.at.stop], b'$Orphan')
        self.assertEqual(orphan.at.line, 6)
        self.assertEqual(next(op.at.line for op in r26.ops if op.kind == 'else'), 5)
        self.assertEqual(next(op.at.line for op in r26.ops if op.kind in ('if', 'if-flag') and op.at.line == 3), 3)
        self.assertNotIn('local-goto', [op.kind for op in r26.ops])

        r25, = build.files['r25.erb']
        self.assertEqual(r25.state, State.GENERATED)
        root, = (op for op in r25.ops if op.kind == 'local-anchor')
        retry, = (op for op in r25.ops if op.kind == 'do')
        jump, = (op for op in r25.ops if op.kind == 'continue')
        self.assertEqual(raw25[retry.at.start:retry.at.stop], b'$Inner')
        self.assertEqual(retry.at.line, 4)
        self.assertEqual(raw25[root.at.start:root.at.stop], b'$Root')
        self.assertEqual(root.at.line, 12)
        self.assertEqual(raw25[jump.at.start:jump.at.stop], b'GOTO Inner')
        self.assertEqual(jump.at.line, 8)
        self.assertEqual(next(op.at.line for op in r25.ops if op.kind == 'else'), 7)
        self.assertEqual(next(op.at.line for op in r25.ops if op.kind in ('if', 'if-flag') and op.at.line == 5), 5)
        self.assertEqual([op.kind for op in r25.ops].count('local-goto'), 0)
        self.assertIn('继续循环', build.draft('r25.erb'))

        missing, = build.files['missing.erb']
        self.assertEqual(missing.state, State.BLOCKED)
        self.assertFalse(missing.ops)

    def test_unsafe_local_edges_do_not_bind(self):
        bodies = ('$One\nGOTO one', '$One\n$ONE\nGOTO ONE', 'GOTO One\n$One', '$One',
                  'SIF ARG\n$One\nGOTO One', 'IF ARG\n$One\nELSE\nGOTO One\nENDIF',
                  '$One\nWHILE 1\nGOTO One\nWEND', '$One\nGOTOFORM One', '$One\nGOTO One, 1',
                  '$One\n$Two\nSIF ARG\nGOTO One\nSIF LOCAL\nGOTO Two',
                  '$One\n[SKIPSTART]\n{\n[IF_DEBUG]\n}\n[SKIPEND]\nGOTO One',
                  '[SKIPSTART]\n$One\n[SKIPEND]\nGOTO One')
        for n, body in enumerate(bodies):
            self.write(f'{n}.erb', f'@example{n}\n{body}\nRETURN 0')
        self.write('caller.erb', '@caller\nCALL example0')
        result = self.session.build(self.root)
        self.assertEqual(result.summary()['inventory']['files']['BLOCKED'], len(bodies) + 1)
        self.assertEqual(result.files['caller.erb'][0].issues[0].code, 'callee')

    def test_bad_loops_and_cached_bound_dependency(self):
        profile = Profile(config='synthetic', verified_methods=('limit',))
        self.write('entry.erb', '@entry\nFOR I, 0, limit()\nNEXT\nJUMP quiet')
        self.write('limit.erb', '@limit\n#FUNCTION\nRETURNF CHARANUM')
        self.write('quiet.erb', '@quiet')
        first = self.session.build(self.root, profile)
        self.assertEqual(first.summary()['inventory']['files']['GENERATED'], 3)
        self.assertEqual(first.files['entry.erb'][0].ops[0].value.step, 1)
        self.write('limit.erb', '@limit\n#FUNCTION\nRETURNF TALENT:1')
        changed = self.session.build(self.root, profile)
        self.assertEqual(changed.reused, 2)
        self.assertEqual(changed.files, Session().build(self.root, profile).files)
        self.assertEqual(changed.files['entry.erb'][0].issues[0].via, ('limit.erb', 0))
        self.write('limit.erb', '@limit\n#FUNCTION\nRETURNF 1')
        self.write('quiet.erb', '@quiet\nMISSING')
        self.assertEqual(self.session.build(self.root, profile).files['entry.erb'][0].issues[0].via,
                         ('quiet.erb', 0))
        for i, body in enumerate(('BREAK', 'WHILE 1\nNEXT', 'DO\nLOOP', 'SIF 1\nREPEAT 2\nREND',
                                  'FOR I, 0, 1, 0\nNEXT', 'FOR I,,2\nNEXT', 'REPEAT 1\nFOR COUNT,0,2\nNEXT\nREND',
                                  'SETCOLOR 256,0,1', 'SETBGCOLOR 1,2', 'CHARANUM = 1', 'JUMP absent')):
            self.write(f'bad/{i}.erb', f'@probe{i}\n{body}')
        self.write('bad/f.story', '场景 不可续写\n自然结束\n等候')
        failed = self.session.build(self.root / 'bad', drafts=True)
        for group in failed.files.values():
            self.assertEqual(group[0].state, State.BLOCKED)
            self.assertFalse(group[0].ops)

    def test_disabled_headers_are_not_symbols(self):
        self.write('entry.erb', '@entry\nCALL live')
        raw = ('\ufeff@live\r\nSIF LOCAL\r\n[SKIPSTART]\r\n@live\r\nBROKEN\r\n'
               '@ghost\r\n[SKIPEND]\r\nPRINTW 晴\r\nRETURN 1').encode()
        self.write('body.erb', raw)
        first = self.session.build(self.root)
        unit, = first.files['body.erb']
        self.assertEqual([op.kind for op in unit.ops], ['if', 'text', 'newline', 'wait', 'end', 'return'])
        line, begin, end = unit.ops[1].at
        self.assertEqual((line, raw[begin:end]), (8, 'PRINTW 晴'.encode()))
        self.assertEqual(first.summary()['inventory']['files']['GENERATED'], 2)
        self.write('body.erb', '[SKIPSTART]\n@live\nRETURN 1\n[SKIPEND]\n@other\nWAIT')
        changed = self.session.build(self.root)
        self.assertEqual(changed.reused, 1)
        self.assertEqual(changed.files, Session().build(self.root).files)
        self.assertEqual(changed.files['entry.erb'][0].issues[0].code, 'unresolved-call')
        for i, block in enumerate(('[SKIPSTART]\n@hidden', '[SKIPSTART]\n[SKIPSTART]\n[SKIPEND]',
                                   '[SKIPSTART]\n[IF_DEBUG]\n[SKIPEND]', '[SKIPSTART]\n@hidden\n[SKIPEND]')):
            self.write(f'bad/{i}.erb', block)
        self.assertEqual(self.session.build(self.root / 'bad').summary()['inventory']['files']['BLOCKED'], 4)

    def test_format_escapes_and_shared_table_dimensions(self):
        self.write('CSV/Palam.csv', '7,雨量')
        self.write('CSV/CSTR.csv', '2,笔名')
        self.write('scene.erb', '@sample\nUP:雨量 = JUEL:TARGET:雨量\n'
                   r'PRINTFORMW \%\{\}\s\S\t\n%CSTR:TARGET:笔名%{UP:雨量}')
        result = self.session.build(self.root)
        unit, = result.files['scene.erb']
        self.assertEqual([o.kind for o in unit.ops], ['store', 'format', 'newline', 'wait'])
        self.assertEqual(unit.ops[0].value.render(), 'UP:7 = JUEL:TARGET:7')
        fragments = unit.ops[1].value.fragments
        self.assertEqual(fragments[0], '%{} \u3000\t\n')
        self.assertEqual(fragments[1].render(), 'CSTR:TARGET:2')
        self.assertEqual(len(result.draft('scene.erb').split('\n')), 5)
        for i, statement in enumerate(('PRINTFORM trailing\\', r'PRINTFORM \@test', 'PRINTFORM %CSTR:2%',
                                       'PRINTFORM {CSTR:TARGET:2}', 'UP:1:2 = 3', 'ITEMNAME:3 = 1')):
            self.write(f'bad/{i}.erb', f'@bad{i}\n{statement}')
        for group in self.session.build(self.root / 'bad').files.values():
            self.assertFalse(group[0].ops)
            self.assertNotEqual(group[0].state, State.GENERATED)

    def test_typed_parameters_and_defaults(self):
        from tools.n01.terms import Literal, Slot

        self.write('caller.erb', '@start(ARGS, ARG)\nCALL echo()\nCALL echo, "a,b;C", ARG\n'
                   'JUMP echo(ARGS, ARG:1, ARG)')
        body = ('@echo(ARGS, ARG:1, ARG = -3)\r\nIF ARGS == "a,b;C" && ARG:1 != 0 ; tail\r\n'
                'RETURN ARG\r\nELSEIF ARGS != ""\r\nRETURN 2\r\nENDIF').encode('utf-8-sig')
        self.write('body.erb', body)
        result = self.session.build(self.root)
        self.assertEqual(result.summary()['inventory']['files']['GENERATED'], 2)
        callee, = result.files['body.erb']
        caller, = result.files['caller.erb']
        self.assertEqual([p.dest for p in callee.params], [Slot('ARGS', (0,)), Slot('ARG', (1,)), Slot('ARG', (0,))])
        empty, partial, jump = (o.value for o in caller.ops)
        self.assertEqual(empty.values_for(callee.params), (Literal(''), 0, -3))
        self.assertEqual(partial.values_for(callee.params), (Literal('a,b;C'), Slot('ARG', (0,)), -3))
        self.assertEqual(jump.values_for(callee.params), jump.args)
        guard = callee.ops[0]
        self.assertEqual(guard.value.args[0].args[1], Literal('a,b;C'))
        self.assertEqual(body[guard.at.start:guard.at.stop], body.split(b'\r\n')[1])
        for key in ('body.erb', 'caller.erb'):
            self.write('copy/' + key + '.story', result.draft(key))
        # Keep the one-generation source cache intact during the independent draft check.
        restored = Session().build(self.root / 'copy', drafts=True)
        self.assertEqual(restored.draft('body.erb.story'), result.draft('body.erb'))
        self.assertEqual(restored.draft('caller.erb.story'), result.draft('caller.erb'))
        self.write('body.erb', '@echo(ARG, ARG:1, ARG:2)\nRETURN ARG')
        changed = self.session.build(self.root)
        self.assertEqual(changed.reused, 1)
        self.assertEqual(changed.files, Session().build(self.root).files)
        issue = changed.files['caller.erb'][0].issues[0]
        self.assertEqual((issue.code, issue.at.line, issue.via), ('argument-type', 3, ('body.erb', 0)))

    def test_private_parameter_round_trip_and_relink(self):
        from tools.n01.terms import Parameter, Slot

        self.write('caller.erb', '@start\n#DIM boxKey\nCALL echo(17)\nCALL echo()\nRETURN boxKey')
        self.write('bad.erb', '@wrong\nCALL echo("text")')
        self.write('body.erb', '@echo(boxKey)\n#DIM boxKey\nboxKey++\nRETURN boxKey:0')
        build = self.session.build(self.root)
        target, = build.files['body.erb']
        caller, = build.files['caller.erb']
        dest = Slot('boxKey', (0,))
        self.assertEqual(target.params, (Parameter(dest, 0),))
        self.assertEqual(target.private[0][:3], ('boxKey', 1, False))
        self.assertEqual((target.header.line, target.private[0].at.line), (1, 2))
        self.assertEqual((target.ops[0].value.dest, target.ops[1].value), (dest, dest))
        self.assertEqual([op.value.values_for(target.params) for op in caller.ops[:2]], [(17,), (0,)])
        self.assertEqual(caller.ops[-1].value, Slot('BOXKEY', (0,)))
        self.assertEqual(build.files['bad.erb'][0].issues[0].code, 'argument-type')
        draft = build.draft('body.erb')
        self.assertIn('场景 echo(boxKey:0 = 0)\n私有 STATIC boxKey, 1\n', draft)
        self.write('copy/body.story', draft)
        self.assertEqual(Session().build(self.root / 'copy', drafts=True).draft('body.story'), draft)
        self.write('body.erb', '@echo(boxKey)\nRETURN 0')
        changed = self.session.build(self.root)
        self.assertEqual(changed.reused, 2)
        self.assertEqual(changed.files, Session().build(self.root).files)
        self.assertEqual(changed.files['caller.erb'][0].issues[0].code, 'callee')

    def test_mixed_parameter_and_style_limits(self):
        names = [f'box{i}' for i in range(17)]
        for n in (16, 17):
            self.write('mix.erb', '@panel(ARGS, ' + ', '.join(names[:n]) + ')\n' +
                       ''.join(f'#DIM {k}\n' for k in names[:n]) + 'RETURN box0')
            unit, = self.session.build(self.root).files['mix.erb']
            self.assertEqual(bool(unit.ops), n == 16)
        for body in ('@panel(ARGS:1, ink)\n#DIM ink', '@panel(ARGS = "x", ink)\n#DIM ink',
                     '@panel(ARGS, ink, ink)\n#DIM ink', '@panel(ARGS, ink)\n#DIM INK',
                     '@panel(ARGS, ink)\n#DIM ink\nFONTSTYLE INK', '@panel(ARGS, ink)\n#DIM DYNAMIC ink',
                     '@panel(ARGS, ink)\n#DIM ink, 2', '@panel(ARGS, ink)\n#DIM REF ink',
                     '@panel(ARGS, ink)\nWAIT\n#DIM ink', '@panel(ARGS, ink)\n#FUNCTION\n#DIM ink',
                     '@SYSTEM_TITLE(ARGS, ink)\n#DIM ink', '@EVENTSHOP(ARGS, ink)\n#DIM ink',
                     '@panel\n#DIM DYNAMIC ink\nSETCOLOR ink', '@panel\n#DIM ink, 2\nFONTSTYLE ink:0',
                     '@panel\n#DIM ink\nSETBGCOLOR ink', '@panel\n#DIM ink\nFONTSTYLE ink:1',
                     '@panel\nLOCAL = GETSTYLE(1)', '@panel\nRETURN GETCOLOR(1)'):
            with self.subTest(body=body):
                self.write('mix.erb', body + '\nRETURN 0')
                self.assertFalse(self.session.build(self.root).files['mix.erb'][0].ops)

    def test_private_parameter_limits(self):
        self.write('defs.erh', '#DEFINE Taken 1')
        self.write('ok.erb', '@ok(容器)\n#DIM STATIC 容器, 1\nRETURN 容器')
        bad = ('(boxKey)\n#DIM BOXKEY', '(BOXKEY)\n#DIM boxKey', '(boxKey)\n#DIM boxKey\n#DIM BOXKEY',
               '(boxKey)\n#DIM boxKey\n#DIM boxKey', '(INT)\n#DIM INT', '(boxKey)\nUNKNOWN\n#DIM boxKey',
               '(boxKey)\nWAIT\n#DIM boxKey', '(boxKey)\n[SKIPSTART]\n#DIM boxKey\n[SKIPEND]',
               '(boxKey)\n#DIM DYNAMIC boxKey', '(boxKey)\n#DIM boxKey, 2', '(boxKey)\n#DIM boxKey, 1, 1',
               '(boxKey)\n#DIM REF boxKey', '(boxKey)\n#DIMS boxKey', '(boxKey)\n#DIM CONST boxKey = 1',
               '(boxKey, ARG)\n#DIM boxKey', '(boxKey:0 = 0)\n#DIM boxKey', '(Taken)\n#DIM Taken',
               '(LOCAL)\n#DIM LOCAL', '(K)\n#DIM K', '(boxKey)\n#DIM boxKey\nRETURN BOXKEY')
        for i, body in enumerate(bad):
            self.write(f'{i}.erb', f'@probe{i}{body}\nRETURN 0')
        self.write('extra.erb', '@EVENTSHOP(boxKey)\n#DIM boxKey\nWAIT\n'
                   '@score(boxKey)\n#FUNCTION\n#DIM boxKey\nRETURNF 1\n@other(boxKey)\nWAIT')
        build = self.session.build(self.root, Profile(config='fixture', verified_methods=('score',)))
        self.assertIn('容器:0 = 0', build.draft('ok.erb'))
        for path, group in build.files.items():
            if path != 'ok.erb':
                for unit in group:
                    self.assertNotEqual(unit.state, State.GENERATED, path)
        for i, spec in enumerate(('BoxKey:0 = 0', 'boxKey:1 = 0', 'boxKey:0 = 1')):
            self.write(f'copy/{i}.story', f'场景 tail{i}({spec})\n私有 STATIC boxKey, 1\n返回 0')
        for group in Session().build(self.root / 'copy', drafts=True).files.values():
            self.assertEqual(group[0].state, State.BLOCKED)

    def test_private_parameter_system_variables(self):
        from tools.n01.review import archive, input_id

        self.write('boat.erb', '@Boat\nCALL Harbor(37)\nRETURN RESULT')
        self.write('copy/boat.story', '场景 boat\n调用 harbor(37)\n返回 RESULT:0')
        for target, extra in (('RANDDATA', ''), ('itemPrice', ''), ('GAMEBASE_AUTHER', ''),
                              ('gamebase_author', ''), ('cargo', 'ITEMPRICE'), ('cargo', 'rAnDdAtA'),
                              ('cargo', '__LINE__'), ('cargo', 'CDFLAGNAME2')):
            with self.subTest(target=target, extra=extra):
                names = [target, extra] if extra else [target]
                dims = ''.join(f'#DIM {name}\n' for name in names)
                self.write('harbor.erb', f'@Harbor({target})\n{dims}RETURN {target}')
                private = ''.join(f'私有 STATIC {name}, 1\n' for name in reversed(names))
                self.write('copy/harbor.story', f'场景 harbor({target}:0 = 0)\n{private}返回 {target}:0')
                build = self.session.build(self.root)
                draft = Session().build(self.root / 'copy', drafts=True)
                for result, ext in ((build, 'erb'), (draft, 'story')):
                    dest = 'harbor.' + ext
                    self.assertEqual(result.files[dest][0].state, State.BLOCKED)
                    issue, = result.files['boat.' + ext][0].issues
                    self.assertEqual((issue.code, issue.via, issue.state), ('callee', (dest, 0), State.BLOCKED))
                queues = archive(build, input_id(build.manifest))['queues']
                self.assertEqual((len(queues['BLOCKED']), queues['GENERATED']), (2, []))
        self.write('harbor.erb', '@Harbor(itemPriceLocal)\n#DIM itemPriceLocal\n#DIM cargo\nRETURN itemPriceLocal')
        safe = self.session.build(self.root)
        self.assertEqual(len(archive(safe, input_id(safe.manifest))['queues']['GENERATED']), 2)

    def test_typed_refusals(self):
        for n, tail in enumerate(('(ARGS, ARGS:0)', '(REF ARG)', '(ARGF)', '(ARG = RAND:3)',
                                  '(ARGS = 0)', '(ARG = "1")', '(ARG:LOCAL)', '(ARGS,)',
                                  '(ARG = 9223372036854775808)', '(ARGS = "open)')):
            self.write(f'sig{n}.erb', f'@fn{n}{tail}\nRETURN 0')
        for n, guard in enumerate(('ARGS == 0', 'ARGS < "z"', 'ARGS', 'ARGS == "open',
                                   'ARGS == "x" trailing', '!ARGS', 'ARG == "1"')):
            self.write(f'cond{n}.erb', f'@guard{n}(ARGS, ARG)\nIF {guard}\nRETURN 1\nENDIF')
        self.write('event.erb', '@EVENTSHOP(ARGS)\nWAIT')
        result = self.session.build(self.root)
        for group in result.files.values():
            self.assertFalse(group[0].ops)
            self.assertNotEqual(group[0].state, State.GENERATED)

    def test_default_output_and_shared_indexed_add(self):
        from tools.n01.terms import Slot, Store

        self.write('caller.erb', '@visit(ARGS)\nCALL note(2, ARGS)\n@again\nCALL note(1, "青")')
        raw = ('@note(ARG, ARGS)\r\nSETCOLOR 1, 2, 3\r\nPRINTD  原文;%ARGS%\r\n'
               'SIF ARG\r\nPRINTFORMDW %ARGS%;{ARG}\r\nPRINTDL 尾\r\n'
               'JUEL:ARG:1 += 2\r\nFLAG:LOCAL--\r\nPRINTL 后').encode('utf-8-sig')
        self.write('shared.erb', raw)
        build = self.session.build(self.root)
        self.assertEqual(build.summary()['inventory']['files']['GENERATED'], 2)
        ops = build.files['shared.erb'][0].ops
        self.assertEqual([o.kind for o in ops[1:]], ['default-text', 'if', 'default-pause-line', 'end',
                         'default-line', 'store', 'store', 'text', 'newline'])
        self.assertEqual(ops[1].value, ' 原文;%ARGS%')
        self.assertEqual(ops[3].value.fragments[0], Slot('ARGS', (0,)))
        self.assertEqual(raw[ops[3].at.start:ops[3].at.stop], raw.split(b'\r\n')[4])
        self.assertEqual(ops[6].value, Store(Slot('JUEL', ('ARG', 1)), 2, '+='))
        self.assertEqual(ops[7].value, Store(Slot('FLAG', ('LOCAL',)), 1, '-='))
        draft = build.draft('shared.erb')
        self.assertIn('原色插值说等候 ', draft)
        self.write('copy/scene.story', draft)
        self.assertEqual(Session().build(self.root / 'copy', drafts=True).draft('scene.story'), draft)
        # A generated helper is necessary but not sufficient: numeric-to-string
        # coercion depends on CompatiFuncArgAutoConvert, unknown by default.
        self.write('wrong.erb', '@wrong\nCALL note(1, 2)')
        wrong = self.session.build(self.root).files['wrong.erb'][0]
        self.assertEqual((wrong.issues[0].code, wrong.issues[0].via), ('argument-type', ('shared.erb', 0)))
        self.assertFalse(wrong.ops)
        self.write('shared.erb', '@note(ARG, ARGS)\nFLAG:ARG += LOCAL')
        broken = self.session.build(self.root)
        self.assertEqual(broken.reused, 2)
        self.assertEqual(broken.files, Session().build(self.root).files)
        self.assertEqual(broken.files['shared.erb'][0].issues[0].code, 'update-index')
        for caller in broken.files['caller.erb']:
            self.assertEqual(caller.issues[0].via, ('shared.erb', 0))
            self.assertFalse(caller.ops)

    def test_default_output_refusals_and_guarded_draw(self):
        from tools.n01.terms import Draw

        self.write('sample.erb', '@guard(ARG)\nIF ARG && RAND:7\nPRINTFORMDL {ARG}\nENDIF')
        unknown = self.session.build(self.root)
        self.assertEqual(unknown.files['sample.erb'][0].issues[0].code, 'expression-random-policy')
        self.assertFalse(unknown.files['sample.erb'][0].ops)
        known = self.session.build(self.root, Profile(config='synthetic', compati_rand=False))
        condition = known.files['sample.erb'][0].ops[0].value
        self.assertEqual((condition.op, condition.args[1]), ('&&', Draw(7)))
        for i, line in enumerate(('PRINTFORMDW %CALLNAME%', 'PRINTFORMD {RAND:7}', 'PRINTFORMDW %ARGS',
                                  'FLAG:ARG *= 3', 'FLAG:ARG += RAND:7', 'PRINTFORMKD test')):
            self.write(f'bad/{i}.erb', f'@bad{i}\n{line}')
        self.write('bad/m.erb', '@unsafe\n#FUNCTION\nPRINTDW stop\nRETURNF 1')
        bad = self.session.build(self.root / 'bad', Profile(config='synthetic', verified_methods=('unsafe',)))
        self.assertEqual(bad.files['m.erb'][0].issues[0].code, 'unsafe-method')
        for group in bad.files.values():
            self.assertEqual(group[0].state, State.BLOCKED)
            self.assertFalse(group[0].ops)

    def test_static_form_closure(self):
        raw = ('@entry(ARG)\r\nSIF ARG\r\nCALLFORM Day{2}, "a,b", ARG\r\n'
               'TRYCALLFORM %"Day"%2("青", 1)\r\nTRYJUMPFORM Day2\r\nJUMPFORM Day2').encode('utf-8-sig')
        self.write('entry.erb', raw)
        self.write('target.erb', '@Day2(ARGS, ARG)\nRETURN ARG')
        build = self.session.build(self.root)
        ops = build.files['entry.erb'][0].ops
        self.assertEqual([o.kind for o in ops], ['if', 'call', 'end', 'trycall', 'tryjump', 'jump'])
        self.assertEqual(raw[ops[1].at.start:ops[1].at.stop], raw.split(b'\r\n')[2])
        self.assertEqual(ops[1].exact_target, 'Day2')
        for name in ('entry.erb', 'target.erb'):
            self.write('draft/' + name + '.story', build.draft(name))
        rebound = Session().build(self.root / 'draft', drafts=True)
        self.assertEqual(rebound.draft('entry.erb.story'), build.draft('entry.erb'))
        for target, code in (('@day2(ARGS, ARG)\nWAIT', 'target-spelling'),
                             ('@Day2(ARGS, ARG)\nSIF RAND:2\nWAIT', 'callee'),
                             ('@Day2(ARG, ARG:1)\nWAIT', 'argument-type'),
                             ('@Day2\nWAIT\n@Day2\nWAIT', 'unresolved-call')):
            self.write('target.erb', target)
            changed = self.session.build(self.root)
            self.assertEqual(changed.reused, 1)
            self.assertEqual(changed.files, Session().build(self.root).files)
            caller = changed.files['entry.erb'][0]
            self.assertEqual(caller.issues[0].code, code)
            self.assertFalse(caller.ops)

    def test_font_style_replacement_and_addition(self):
        raw = ('@caption\r\nFONTSTYLE 28\r\nFONTBOLD\r\nFONTITALIC\r\nPRINTL 标题\r\n'
               'FONTREGULAR\r\nFONTSTYLE\r\nSIF ARG\r\nFONTSTYLE 9223372036854775807').encode()
        self.write('style.erb', raw)
        build = self.session.build(self.root)
        unit, = build.files['style.erb']
        self.assertEqual(unit.state, State.GENERATED)
        self.assertEqual([op[:2] for op in unit.ops[:3]],
                         [('font-style', 12), ('add-bold', None), ('add-italic', None)])
        self.assertEqual([op.value for op in unit.ops if op.kind == 'font-style'], [12, 0, 0, 15])
        at = unit.ops[5].at
        self.assertEqual(raw[at.start:at.stop], b'FONTREGULAR')
        draft = build.draft('style.erb')
        self.assertIn('字形 12\n加粗\n倾斜\n', draft)
        self.write('copy/style.story', draft.replace('字形 0', '恢复字形', 1))
        self.assertEqual(self.session.build(self.root / 'copy', drafts=True).draft('style.story'), draft)
        for line in ('FONTSTYLE -1', 'FONTSTYLE 9223372036854775808', 'FONTSTYLE 1,2',
                     'FONTSTYLE RAND:2', 'FONTSTYLE ARG', 'FONTREGULAR 0', 'FONTBOLD 1', 'FONTITALIC A'):
            with self.subTest(line=line):
                self.write('style.erb', '@caption\nPRINTL 标题\n' + line)
                rejected = self.session.build(self.root)
                self.assertFalse(rejected.files['style.erb'][0].ops)
                with self.assertRaises(ValueError):
                    rejected.draft('style.erb')

    def test_n0131_canonical_condition_budget(self):
        profile = Profile.native_rules()
        # 27 tests fit as source, but the renderer adds 53 pairs of parentheses.
        guard = ' && '.join('ARG == 1' for _ in range(27))
        self.write('gate.erb', f'@Gate(ARG)\n#FUNCTION\nIF {guard}\nRETURNF 1\nENDIF\nRETURNF 0')
        build = self.session.build(self.root, profile)
        draft = build.draft('gate.erb')
        self.assertEqual(draft.count('=='), 27)
        self.write('copy/gate.story', draft)
        self.assertEqual(self.session.build(self.root / 'copy', profile, drafts=True).draft('gate.story'), draft)
        from tools.n01.terms import render
        compact = draft.split('若式 ', 1)[1].splitlines()[0]
        verbose = render(build.files['gate.erb'][0].ops[0].value)
        self.assertLess(len(compact), len(verbose))
        self.write('gate.erb', f'@Gate\nIF {verbose}\nWAIT\nENDIF')
        self.assertEqual(self.session.build(self.root, profile).files['gate.erb'][0].issues[0].code,
                         'expression-complexity')
        self.write('copy/gate.story', draft.replace(compact, '(' + verbose + ')'))
        self.assertFalse(self.session.build(self.root / 'copy', profile, drafts=True).files['gate.story'][0].ops)

    def test_n0130_exact_table_subscript(self):
        profile = Profile.native_rules()
        table = '1,潮\n2,潮・岸\n3,潮·岸\n4,岸'
        self.write('CSV/Talent.csv', table)
        self.write('a.erb', '@Scene\nRETURN TALENT:TARGET:潮・岸 + TALENT:潮·岸')
        result = self.session.build(self.root, profile)
        self.assertIn('TALENT:TARGET:2 + TALENT:TARGET:3', result.draft('a.erb'))
        for value in ('TALENT:TARGET:潮・岸外', 'TALENT:TARGET:潮 ・岸', 'TALENT:潮・岸:2', '潮・岸'):
            self.write('a.erb', '@Scene\nRETURN ' + value)
            self.assertFalse(self.session.build(self.root, profile).files['a.erb'][0].ops)
        self.write('a.erb', '@Scene\nRETURN TALENT:TARGET:潮・岸')
        for conflict in ('5,潮・岸', '2,重号'):
            self.write('CSV/Talent.csv', table + '\n' + conflict)
            self.assertFalse(self.session.build(self.root, profile).files['a.erb'][0].ops)
        self.write('CSV/Talent.csv', table)
        self.write('collision.erh', '#DIM CONST 潮・岸 = 5')
        self.assertFalse(self.session.build(self.root, profile).files['a.erb'][0].ops)

    def test_n0130_alias_binding_and_stable_updates(self):
        profile = Profile.native_rules()
        self.write('keys.erh', '#DIM CONST StepBase = 3\n#DIM CONST StepAlias = StepBase')
        operators = ('+=', '-=', '*=', '/=', '%=')
        self.write('main.erb', '@SYSTEM_TITLE\n' + '\n'.join(
            f'FLAG:(LOCAL:1 + 1) {op} FLAG:(ARG:1 + StepAlias) + 1' for op in operators))
        result = self.session.build(self.root, profile, native=True)
        self.assertEqual(result.symbols.constant('StepAlias'), 3)
        self.assertEqual(tuple(o.value.operator for o in result.files['main.erb'][0].ops), operators)
        story = result.draft('main.erb')
        self.assertNotIn('StepAlias', story)
        self.write('other.erb', '@StepBase\nWAIT')
        shadowed = self.session.build(self.root, profile)
        self.assertNotIn('StepAlias', shadowed.symbols.constants)
        self.assertFalse(shadowed.files['main.erb'][0].ops)
        with self.assertRaisesRegex(ValueError, 'constant name conflict'):
            self.session.build(self.root, profile, native=True)
        self.write('other.erb', '@Side\n#FUNCTION\nRETURNF 1')
        self.write('main.erb', '@BadRhs\nFLAG:ARG += LOCAL + Side()\n'
                   '@BadDraw\nFLAG:ARG *= FLAG:(RAND:3)\n'
                   '@BadDest\nFLAG:(LOCAL + Side()) %= 4\n'
                   '@Fixed\nFLAG:2 += Side()')
        checked = self.session.build(self.root, profile)
        self.assertEqual(checked.symbols.constant('StepAlias'), 3)
        units = checked.files['main.erb']
        self.assertEqual([u.issues[0].code for u in units[:3]], ['update-index', 'update-index', 'unstable-index'])
        self.assertEqual(units[3].state, State.GENERATED)

    def test_index_expression_closure_and_refusals(self):
        from tools.n01.terms import Index, Slot

        self.write('a.erb', '@scene(ARG)\nPRINTFORML %CALLNAME:(ARG:1)% {FLAG:(LOCAL:2 + 3)}\n'
                   'RETURN CFLAG:(ARG:1):(offset(ARG))')
        self.write('b.erb', '@offset(ARG)\n#FUNCTION\nRETURNF ARG')
        self.assertFalse(self.session.build(self.root).files['a.erb'][0].ops)
        profile = Profile(config='synthetic', verified_methods=('offset',))
        known = self.session.build(self.root, profile)
        self.assertEqual(known.reused, 0)
        self.assertIn('CALLNAME:(ARG:1)', known.draft('a.erb'))
        value = known.files['a.erb'][0].ops[-1].value
        self.assertEqual(value.indices[0], Index(Slot('ARG', (1,))))
        self.write('b.erb', '@offset(ARG)\n#FUNCTION\nRETURNF RAND:1')
        changed = self.session.build(self.root, profile)
        self.assertEqual(changed.reused, 1)
        self.assertEqual(changed.files['a.erb'][0].issues[0].via, ('b.erb', 0))
        lines = ('CALLFORM prefix{ARG}', 'TRYCALLFORM missing', 'JUMPFORM Day{1,3}',
                 'CALLFORM Day{9223372036854775808}', 'TRYJUMPFORM Day%ARGS%',
                 'CALLFORM Day2[1]', 'CALLFORM EVENTSHOP', 'RETURN CFLAG:(ARG)',
                 'RETURN FLAG:(ARGS)', 'RETURN FLAG:(ARG:1', 'RETURN FLAG:(RAND:7)',
                 'PRINTFORM %FLAG:(ARG)%', 'PRINTFORM %UNICODE(65)%')
        self.write('bad/targets.erb', '@Day2\nWAIT\n@EVENTSHOP\nWAIT')
        for i, line in enumerate(lines):
            self.write(f'bad/{i}.erb', f'@sample{i}\n{line}')
        refused = self.session.build(self.root / 'bad')
        for i in range(len(lines)):
            unit = refused.files[f'{i}.erb'][0]
            self.assertFalse(unit.ops)
            self.assertNotEqual(unit.state, State.GENERATED)

    def test_review_input_bits_and_cases(self):
        from tools.n01.compiler import CaseTest, Inclusive
        from tools.n01.terms import Literal, Slot

        raw = ('@first\r\nSIF ARG\r\nINPUT\r\nDRAWLINEFORM ─\r\nINPUTS\r\n'
               'SELECTCASE RESULTS\nCASE "a,b;c", "A"\nSELECTCASE RESULT\n'
               'CASE IS >= -2, 3 TO 7, 9\nINVERTBIT FLAG:ARG, 63, 0, 63\n'
               'CASEELSE\nSETBIT LOCAL, 5\nENDSELECT\nCASE "a"\nCLEARBIT LOCAL, 5\nENDSELECT\n'
               'CALL show(@"A,B;C", "D")\n').encode()
        self.write('a.erb', raw)
        self.write('b.erb', '@show(ARGS, ARGS:1)\nWAIT')
        build = self.session.build(self.root)
        ops = build.files['a.erb'][0].ops
        self.assertEqual([op.kind for op in ops[:5]], ['if', 'input-int', 'end', 'custom-bar', 'input-text'])
        self.assertEqual(raw[ops[3].at.start:ops[3].at.stop], 'DRAWLINEFORM ─'.encode())
        self.assertEqual(ops[6].value, (Literal('a,b;c'), Literal('A')))
        self.assertEqual(ops[8].value, (CaseTest('>=', -2), Inclusive(3, 7), 9))
        self.assertEqual(ops[9].value.dest, Slot('FLAG', ('ARG',)))
        self.assertEqual(ops[9].value.bits, (63, 0, 63))
        self.assertEqual(ops[-1].value.args, (Literal('A,B;C'), Literal('D')))
        self.assertIn('取值 IS >= -2, 3 TO 7, 9', build.draft('a.erb'))
        self.write('b.erb', '@show(ARG, ARGS:1)\nWAIT')
        changed = self.session.build(self.root)
        self.assertEqual(changed.files, Session().build(self.root).files)
        self.assertEqual(changed.files['a.erb'][0].issues[0].code, 'argument-type')

    def test_review_refuses_unproved_variants(self):
        lines = ('INPUT 0', 'INPUTS ,1', 'DRAWLINEFORM', 'DRAWLINEFORM ***', 'DRAWLINEFORM {ARG}',
                 'DRAWLINEFORM x;y', 'SETBIT LOCAL, 64', 'CLEARBIT ARG, -1', 'INVERTBIT FLAG, ARG',
                 'SETBIT CHARANUM, 0', 'SETBIT CFLAG:1, 2', 'CALL show,@"%UNICODE(65)%"',
                 'CALL show,@"+++"', 'CALL show,@"{RAND:3}"', 'SELECTCASE ARG\nCASE "1"\nENDSELECT',
                 'SELECTCASE ARGS\nCASE "a" TO "z"\nENDSELECT', 'SELECTCASE ARG\nCASE IS + 2\nENDSELECT',
                 'SELECTCASE ARG\nCASE IS > 9223372036854775808\nENDSELECT')
        self.write('target.erb', '@show(ARGS)\nWAIT')
        for i, line in enumerate(lines):
            self.write(f'{i}.erb', f'@bad{i}\n{line}')
        self.write('method.erb', '@ask\n#FUNCTION\nINPUT\nRETURNF 0')
        result = self.session.build(self.root, Profile(config='fixture', verified_methods=('ask',)))
        self.assertEqual(result.files['method.erb'][0].issues[0].code, 'unsafe-method')
        for i, line in enumerate(lines):
            unit, = result.files[f'{i}.erb']
            self.assertNotEqual(unit.state, State.GENERATED, line)
            self.assertFalse(unit.ops, line)

    def test_review_separator_and_case_limits(self):
        self.write('ok.erb', '@ok\nINPUT ;7\nINPUTS\t;abc\nFONTSTYLE ;3\nfontstyle;3 ; tail\n'
                   'PRINT ;abc\nSELECTCASE ARGS\nCASE "x;y" ; tail\nENDSELECT\n'
                   'SELECTCASE ARG\nCASE IS >= -9223372036854775807, 0 TO 9223372036854775807\nENDSELECT')
        bad = ['INPUT;7', 'INPUTS;abc', 'FONTSTYLE;ARG', 'INPUT;!;7', 'INPUT ;#;7', 'PRINT;abc']
        for bound in ('IS >= {0}', '{0}', '{0} TO 1', '0 TO {0}'):
            for n in (-2**63, 2**63):
                bad.append('SELECTCASE ARG\nCASE ' + bound.format(n) + '\nENDSELECT')
        for i, line in enumerate(bad):
            self.write(f'{i}.erb', f'@bad{i}\n{line}')
        build = self.session.build(self.root)
        self.assertIn('输入整数\n输入文本\n字形 0\n字形 3\n接写 ;abc\n', build.draft('ok.erb'))
        for i, line in enumerate(bad):
            self.assertNotEqual(build.files[f'{i}.erb'][0].state, State.GENERATED, line)

    def test_return_separator(self):
        for line, value in (('RETURN;7', 7), ('reTurn; 17 ;end', 17), ('RETURN ;7', 0)):
            with self.subTest(line=line):
                self.write('a.erb', '@probe\n' + line)
                build = self.session.build(self.root)
                self.assertEqual(build.files['a.erb'][0].ops[0][:2], ('return', value))
                self.assertEqual(build.draft('a.erb'), f'场景 probe\n返回 {value}\n')
        for line in ('RETURN;-9223372036854775808', 'RETURN;7,8', 'RETURN;"x;y"'):
            with self.subTest(line=line):
                self.write('a.erb', '@probe\n' + line)
                build = self.session.build(self.root)
                self.assertNotEqual(build.files['a.erb'][0].state, State.GENERATED)
                with self.assertRaises(ValueError):
                    build.draft('a.erb')

    def test_integer_literal_before_unary_minus(self):
        self.write('ok.erb', '@ok(ARG = -9223372036854775807)\nLOCAL:0 = - 9223372036854775807\n'
                   'RETURN -9223372036854775807 - 1\n@direct\nRETURN -9223372036854775807')
        bad = ('@param(ARG = -9223372036854775808)\nWAIT', '@store\nLOCAL:0 = - 9223372036854775808',
               '@directbad\nRETURN -9223372036854775808')
        for i, text in enumerate(bad):
            self.write(f'{i}.erb', text)
        build = self.session.build(self.root)
        draft = build.draft('ok.erb')
        self.assertIn('返回 ((-9223372036854775807) - 1)', draft)
        self.assertIn('返回 -9223372036854775807\n', draft)
        for i, code in enumerate(('parameter-default', 'integer', 'integer')):
            unit, = build.files[f'{i}.erb']
            self.assertEqual(unit.state, State.BLOCKED)
            self.assertEqual(unit.issues[0].code, code)

    def test_archive_callee_severity(self):
        from dataclasses import replace
        from tools.n01.review import archive, input_id

        self.write('a.erb', '@caller\nCALL bad')
        self.write('b.erb', '@bad\nUNKNOWN')
        self.write('c.erb', '@ok(ARG)\nWAIT\n@late\nCALLFORM %target%\n@wrong\nCALL ok,"x"')
        build = self.session.build(self.root)
        expected = input_id(build.manifest)
        caller, = build.files['a.erb']
        issue, = caller.issues
        self.assertEqual(issue.code, 'callee')

        def changed(**fields):
            unit = replace(caller, issues=(issue._replace(**fields),))
            return replace(build, files={**build.files, 'a.erb': (unit,)})

        for via in (None, ('c.erb', 0), ('c.erb', 1)):
            with self.assertRaises(ValueError, msg=via):
                archive(changed(via=via), expected)
        report = archive(changed(state=State.LEGACY), expected)
        self.assertEqual(report['by_reason']['BLOCKED']['argument-type'], [2])

    def test_archive_after_full_link(self):
        from tools.n01.review import archive, input_id

        self.write('0.erh', '; dependency')
        self.write('a.erb', '@first\nWAIT')
        self.write('b.erb', '@bad\nUNKNOWN\n@bad2\nUNKNOWN')
        self.write('c.erb', '@caller\nCALL bad')
        self.write('d.erb', '@late\nCALLFORM %target%')
        self.write('e.erb', '@last\nRETURN 7')
        build = self.session.build(self.root)
        report = archive(build, input_id(build.manifest))
        queues = report['queues']
        self.assertEqual({k: [r['id'] for r in rows] for k, rows in queues.items()},
                         {'GENERATED': [1, 5], 'BLOCKED': [2, 3], 'LEGACY': [4], 'DRAFT_FAILED': []})
        self.assertEqual(report['by_reason']['BLOCKED'], {'unknown': [2], 'callee': [3]})
        self.assertEqual(len(queues['BLOCKED'][0]['issues']), 2)
        self.assertEqual(queues['BLOCKED'][1]['issues'][0]['via'], (2, 0))
        last = queues['GENERATED'][-1]
        self.assertEqual(last['draft'], '场景 last\n返回 7\n')
        self.assertEqual(last['source'][0]['ops'], [(2, 6, 14)])
        self.assertNotIn('b.erb', json.dumps(report))

    def test_archive_refuses_drift_and_isolates_draft_failure(self):
        from dataclasses import replace
        from tools.n01.review import archive, input_id

        self.write('a.erb', '@first\nWAIT')
        self.write('b.erb', '@second\nWAIT')
        self.write('c.erb', '@third\nWAIT')
        build = self.session.build(self.root)
        expected = input_id(build.manifest)
        with patch.object(type(build), 'draft', side_effect=['one', ValueError(), 'three']):
            queues = archive(build, expected)['queues']
        self.assertEqual([r['id'] for r in queues['DRAFT_FAILED']], [1])
        self.assertEqual([r['draft'] for r in queues['GENERATED']], ['one', 'three'])
        for invalid in (replace(build, manifest=()), replace(build, manifest=build.manifest * 2),
                        replace(build, files={'a.erb': build.files['a.erb']}), replace(build, ir_version=-1)):
            with self.assertRaises(ValueError):
                archive(invalid, expected)
        self.write('0.csv', '0,changed')
        with self.assertRaises(ValueError):
            archive(self.session.build(self.root), expected)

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

    def test_core67_joined_cflag_stable_axis(self):
        from tools.n01.terms import Index, Slot

        profile = Profile.native_rules()
        self.write('ok.erb', '@probe_ok\n{\nCFLAG:(LOCAL:1):(2) = 5\n}\nWAIT')
        self.write('bad.erb', '@probe_bad\n{\nCFLAG:(LOCAL:ARG):(2) = 5\n}\nWAIT')
        self.write('calc.erb', '@probe_calc\n{\nCFLAG:(LOCAL:1):(LOCAL:ARG + 1) = 5\n}\nWAIT')
        build = self.session.build(self.root, profile)
        unit, = build.files['ok.erb']
        store, wait = unit.ops
        self.assertEqual((unit.state, store.kind, wait.kind), (State.GENERATED, 'store', 'wait'))
        self.assertEqual(store.value.dest, Slot('CFLAG', (Index(Slot('LOCAL', (1,))), Index(2))))
        self.assertEqual((store.value.operator, store.value.value), ('=', 5))
        for name in ('bad.erb', 'calc.erb'):
            self.assertNotEqual(build.files[name][0].state, State.GENERATED)
            self.assertFalse(build.files[name][0].ops)
