"""Original nested forms: preserve lexical scope, lazy branches and draft identity."""
import json
from pathlib import Path
import tempfile
import unittest

from tools.n01.batch import Profile, Session
from tools.n01.pack import compile_pack
from tools.n01.symbols import Symbols
from tools.n01.terms import Invalid, Unsupported, arguments, expression, formatted, strip_comment


SAMPLE = r'''@SYSTEM_TITLE
FLAG:1 = 1
PRINTFORML E_ARM:\@FLAG:1?%E_Wrap(@"\@0?{E_Count()}#%"a\"#%"%\@:{E_Count()}")%#{E_Count()}\@
CALL E_Show(@"\@0?skip#\#%E_Wrap("x,;)}%")%\@", "tail") ; outside
PRINTFORML E_NEST:\@1?%\@0?no#yes\@%#none\@:{FLAG:2}
WAIT
RETURN 0
@E_Show(ARGS, ARGS:1)
PRINTFORML E_ARG:%ARGS%:%ARGS:1%
RETURN 0
@E_Wrap(ARGS)
#FUNCTIONS
RETURNF "<" + ARGS + ">"
@E_Count
#FUNCTION
FLAG:2 += 1
RETURNF FLAG:2
'''


REPETITION = '''@SYSTEM_TITLE
LOCAL = 2
LOCALS = xy
PRINTFORML E_MIX:%LOCALS * LOCAL%:%LOCAL * LOCALS%:<%0 * LOCALS%>
PRINTSL "E_ORDER:" + E_Number() * E_Word() + E_Word() * E_Number()
PRINTFORML E_CHECK:{FLAG:7}:{LOCALS * 2 == "xyxy"}:{"a" < "b"}:{LOCAL * 3}
WAIT
RETURN 0
@E_Number
#FUNCTION
FLAG:7 = FLAG:7 * 10 + 1
RETURNF 2
@E_Word
#FUNCTIONS
FLAG:7 = FLAG:7 * 10 + 2
RETURNF "z"
'''


class NativeFormatTests(unittest.TestCase):
    def test_normal_text_outputs_exclude_throw_not_unbounded_fallback(self):
        from tools.n01.dispatch import normal_text_outputs

        mapper = ('@MapKey(ARGS)\n#FUNCTIONS\n[SKIPSTART]\nRETURNF "off"\n[SKIPEND]\n'
                  'SELECTCASE ARGS\nCASE "red", "amber"\nRETURNF ARGS\n'
                  'CASE "sky"\nRETURNF "blue"\nENDSELECT\nTHROW missing')
        fallback = mapper.replace('CASE "sky"\nRETURNF "blue"',
                                  'CASEELSE\nRETURNF "other"')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = Session()
            for body, expected in ((mapper, {'red', 'amber', 'blue'}),
                                   (fallback, {'red', 'amber', 'other'}),
                                   (mapper.replace('THROW missing', 'RETURNF ARGS'), None),
                                   (mapper.replace('RETURNF ARGS', 'RETURNF ARGS:1'), None),
                                   (mapper.replace('RETURNF ARGS', 'ARGS = other\nRETURNF ARGS'), None)):
                (root / 'map.erb').write_bytes(body.encode())
                unit, = session.build(root, Profile.native_rules()).files['map.erb']
                self.assertFalse(unit.issues)
                self.assertEqual(normal_text_outputs(unit), expected)

    def test_native_ref_operands(self):
        from tools.n01.terms import Call, Index, Parameter, SharedTextSlot, Slot, render

        symbols = Symbols(native=True, compati_rand=False, methods=('tick',),
                          private={'LEAVES': None, 'CURSOR': None, 'ROW': 1},
                          private_text={'LEAVES': 'Leaves'}, private_parameters=('Leaves', 'Cursor'),
                          builtins=frozenset({'STRLENS'}))
        ref = Parameter(SharedTextSlot('Leaves', (0,)), None)
        cursor = Parameter(Slot('Cursor', (0,)), None)
        self.assertEqual((ref.render(), cursor.render()), ('Leaves', 'Cursor'))
        self.assertEqual(Parameter(cursor.dest, 0).render(), 'Cursor:0 = 0')
        for args in ((ref.dest,), (ref.dest, None)):
            with self.assertRaises(Invalid):
                Call('check', args).values_for((ref, cursor))
        for axis, index in [('Cursor', cursor.dest), ('Row', Slot('ROW', (0,)))]:
            term = expression(f'STRLENS(Leaves:{axis})', symbols)
            self.assertIsInstance(term.args[0], SharedTextSlot)
            self.assertEqual(term.args[0].indices, (Index(index),))
            self.assertEqual(expression(render(term), symbols), term)
        self.assertEqual(expression('Cursor:999999', symbols).indices, (999999,))
        self.assertEqual(expression('Leaves:65535', symbols, actual=True).indices, (65535,))
        for bad in ('Leaves:1:0', 'Cursor:0:1', 'Cursor:(-1)', 'Leaves:65536', 'Cursor:(1000000)',
                    'Leaves:Leaves', 'Leaves:(Tick())', 'Cursor:(FLAG:(RAND(3)))', 'leaves:Cursor', 'Row:1'):
            with self.assertRaises((Invalid, Unsupported), msg=bad):
                expression(bad, symbols, actual=True)
        with self.assertRaises(Invalid):
            expression('Cursor', Symbols(private={'CURSOR': None}))

    def test_native_csvflag_and_allsames(self):
        from tools.n01.symbols import builtin_conflicts

        with tempfile.TemporaryDirectory() as tmp:
            entry = Path(tmp) / 'pond.erb'
            entry.write_bytes(b'@SYSTEM_TITLE\nIF ALLSAMES(ARGS, "reed")\nRETURN CSVCFLAG(ARG, 1)\n'
                              b'ENDIF\nRETURN ALLSAMES(CSVCFLAG(ARG, 2, 0), 1, 2)')
            build = Session().build(entry.parent, Profile.native_rules())
            draft = build.draft(entry.name)
            self.assertIn('ALLSAMES(CSVCFLAG(ARG:0, 2, 0), 1, 2)', draft)
            self.assertTrue(Session().build(entry.parent).files[entry.name][0].issues)
            self.assertEqual(builtin_conflicts(b'@AllSames\n#DIM CsvCflag'), {'ALLSAMES', 'CSVCFLAG'})
            for bad in ('CSVCFLAG(1)', 'CSVCFLAG(1, ARGS)', 'CSVCFLAG(1, 2, ARGS)', 'CSVCFLAG(1, 2, 0, 1)',
                        'ALLSAMES(1)', 'ALLSAMES(1, ARGS)', 'ALLSAMES(1,, 1)'):
                with self.assertRaises((Invalid, Unsupported), msg=bad):
                    expression(bad, build.symbols)

    def test_native_cmatch_and_strlen_guards(self):
        from tools.n01.symbols import builtin_conflicts

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'garden.erb'
            source.write_bytes(b'@SYSTEM_TITLE\nRETURN CMATCH(CFLAG:1, ARG) + STRLENS(ARGS)')
            session = Session()
            profile = Profile.native_rules()
            build = session.build(root, profile)
            self.assertIn('CMATCH(', build.draft(source.name))
            self.assertTrue(session.build(root).files[source.name][0].issues)
            for expr in ('CMATCH(NAME:0, ARGS, 1)', 'CMATCH(CSTR:0:2, "a", 0, CHARANUM)'):
                self.assertEqual(expression(expr, build.symbols).name, 'CMATCH')
            for bad in ('CMATCH(FLAG, 1)', 'CMATCH(NAME:0, 1)', 'CMATCH(CFLAG:1, ARGS)',
                        'CMATCH(NO:0)', 'CMATCH(NO:0, 0, ARGS)', 'CMATCH(NO:0, 0, 1, 2, 3)',
                        'CMATCH(NO:0, 0,, 1)', 'STRLENS(1)', 'STRLENS(ARGS, 0)'):
                with self.assertRaises((Invalid, Unsupported), msg=bad):
                    expression(bad, build.symbols)
            shadow = b'@cMatch\n#DIM REF StrLens'
            self.assertEqual(builtin_conflicts(shadow), {'CMATCH', 'STRLENS'})
            (root / 'shadow.erb').write_bytes(shadow)
            blocked = session.build(root, profile)
            self.assertFalse({'CMATCH', 'STRLENS'} & blocked.symbols.builtins)
            self.assertTrue(blocked.files[source.name][0].issues)

    def test_native_base_search_and_integer_calls(self):
        from tools.n01.compiler import Inclusive
        from tools.n01.terms import Method, calls

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            entry = root / 'garden.erb'
            entry.write_bytes(b'@SYSTEM_TITLE\n#DIM Found\n#DIM Scores, 5\n'
                              b'Found = FINDELEMENT(BASENAME, ARGS)\n'
                              b'CALL Echo(@"%BASENAME:Found%:{ABS(Found)}:%CALLNAME:ARG%:%LOCALS%")\n'
                              b'IF MATCH(Scores, ARG, 0)\nRETURN POWER(2, ARG)\nENDIF\n'
                              b'RETURN CSVABL(ARG, GETNUM(ABL, "leaf"))\n@Echo(ARGS)\nRETURN')
            build = Session().build(root, Profile.native_rules())
            draft = build.draft(entry.name)
            self.assertIn('FINDELEMENT(BASENAME:0, ARGS:0)', draft)
            self.assertIn('BASENAME:', draft)
            self.assertEqual([c.name for c in calls((Inclusive(Method('low', ()), Method('high', ())),))],
                             ['low', 'high'])
            self.assertTrue(Session().build(root).files[entry.name][0].issues)
            for bad in ('FINDELEMENT(BASENAME, 1)', 'FINDELEMENT(BASENAME:1, ARGS)', 'POWER(1)',
                        'CSVABL(1, "leaf")', 'MATCH(Scores:2, 1)', 'MATCH(Scores, ARGS)', 'MATCH(2, 1)'):
                with self.assertRaises((Invalid, Unsupported), msg=bad):
                    expression(bad, Symbols(native=True, private={'SCORES': 5}, builtins=build.symbols.builtins))
            entry.write_bytes(b'@SYSTEM_TITLE\nBASENAME:0 = change')
            with self.assertRaises(ValueError):
                compile_pack(root, profile=Profile.native_rules())

    def test_native_unicode_hex_operand(self):
        from tools.n01.batch import Build
        from tools.n01.compiler import lower
        from tools.n01.symbols import BUILTINS, builtin_conflicts
        from tools.n01.terms import Builtin

        raw = (b'@Bloom(ARG)\n#FUNCTIONS\nRETURNF UNICODE(0x4e2D) * ARG\n'
               b'@LabelRow(ARG)\nLOCALS = %UNICODE( 0X0041 ) * ARG%\nRETURN 0')
        symbols = Symbols(native=True, methods={'bloom'}, text_methods={'bloom'},
                          builtins=BUILTINS - builtin_conflicts(raw, erb=True))
        units = lower(raw, author=False, aliases={}, symbols=symbols)
        draft = Build((), Profile.native_rules(), {'bloom.erb': units}, 0, symbols).draft('bloom.erb')
        self.assertIn('UNICODE(20013) * ARG:0', draft)
        self.assertIn('UNICODE(65) * ARG:0', draft)
        self.assertEqual(expression('UNICODE(0XFFFF)', symbols, actual=True), Builtin('UNICODE', (65535,)))
        self.assertEqual(formatted('%UNICODE(0x41)*256%', symbols), 'A' * 256)
        for bad in ('0x41', 'ABS(0x41)', 'UNICODE(0x)', 'UNICODE(0x41G)', 'UNICODE(0X1_2)',
                    'UNICODE(0x10000)', 'UNICODE(0x8000000000000000)', 'UNICODE(0x41 + ARG)',
                    'UNICODE(0x41, 1)', 'UNICODE(0x41'):
            with self.assertRaises((Invalid, Unsupported), msg=bad):
                expression(bad, symbols, actual=True)
        for bad in ('0x25)', '0x31)*ARG', '0x0A)*ARG', '0x41)*0', '0x41)*257', '0x41)*1000', '0x41),3,LEFT'):
            with self.assertRaises((Invalid, Unsupported), msg=bad):
                formatted('%UNICODE(' + bad + '%', symbols)

    def test_native_search_text_and_sprite_signatures(self):
        from tools.n01.batch import Build
        from tools.n01.compiler import lower
        from tools.n01.symbols import BUILTINS, builtin_conflicts

        raw = (b'@PetalLabel(ARG)\n#FUNCTIONS\n#DIM Scores, 4\n#DIMS Petals, 4\n'
               b'LOCAL = MAX(0, FINDELEMENT(Scores, ARG, 1))\n'
               b'LOCAL = FINDELEMENT(EXPNAME, ARGS)\n'
               b'LOCAL = FINDELEMENT(Petals, ARGS, 0,, 1) + MATCH(Petals, ARGS, 0, 4)\n'
               b'LOCAL = STRFINDU(ARGS, "[" + LOCALS + "]") + STRFINDU(ARGS, LOCALS, ARG)\n'
               b'LOCAL = SPRITEHEIGHT(RESULTS) + SPRITEWIDTH(RESULTS)\nRETURNF UNICODE(LOCAL) * ARG')
        symbols = Symbols(native=True, methods={'petallabel'}, text_methods={'petallabel'},
                          builtins=BUILTINS - builtin_conflicts(raw, erb=True))
        units = lower(raw, author=False, aliases={}, symbols=symbols)
        draft = Build((), Profile.native_rules(), {'petals.erb': units}, 0, symbols).draft('petals.erb')
        self.assertIn('FINDELEMENT(EXPNAME:0, ARGS:0)', draft)
        self.assertIn('MATCH(Petals:0, ARGS:0, 0, 4)', draft)
        self.assertIn('UNICODE(LOCAL:0) * ARG:0', draft)
        symbols.private = {'SCORES': 4, 'PETALS': 4, 'BORROWED': None, 'GRID': (2, 2)}
        symbols.private_text = {'PETALS': 'Petals'}
        for bad in ('FINDELEMENT(Scores, ARGS)', 'FINDELEMENT(Scores, ARG, 5)', 'MATCH(Petals, 1)',
                    'FINDELEMENT(EXPNAME:1, ARGS)', 'MATCH(EXPNAME, ARGS)', 'FINDELEMENT(EXPNAME, 1)',
                    'MATCH(Petals, ARGS, -1)', 'MATCH(Petals, ARGS, 0, 5)', 'MATCH(Borrowed, 0)',
                    'FINDELEMENT(Grid:0:0, 1)', 'STRFINDU(ARGS, ARGS, ARGS)', 'SPRITEHEIGHT(1)',
                    'SPRITEWIDTH(ARGS, 1)', 'UNICODE(ARGS)', 'UNICODE(-1)', 'UNICODE(65536)'):
            with self.assertRaises((Invalid, Unsupported), msg=bad):
                expression(bad, symbols, actual=True)

    def test_private_search_end_hole_and_native_text(self):
        from tools.n01.terms import render

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, draft = root / 'source', root / 'draft'
            source.mkdir()
            draft.mkdir()
            profile = Profile.native_rules()
            entry = source / 'garden.erb'
            entry.write_bytes(b'@SYSTEM_TITLE\n#DIMS Petals, 8\n'
                              b'LOCAL = FINDELEMENT(Petals, ESCAPE(ARGS), 1,, 0)\n'
                              b'IF STRCOUNT(Petals:LOCAL, ESCAPE(ARGS))\n'
                              b'PRINTFORM %TOFULL(MONEYSTR(LOCAL, "D2"))%:%MONEYSTR(ARG)%\nENDIF\n'
                              b'RETURN FINDELEMENT(Petals, ARGS, 1,, 1)')
            build = Session().build(source, profile)
            story = build.draft(entry.name)
            self.assertIn('FINDELEMENT(Petals:0, ESCAPE(ARGS:0), 1, , 0)', story)
            (draft / 'garden.story').write_bytes(story.encode())
            ops = json.loads(compile_pack(source, profile=profile))['units'][0]['ops']
            other = json.loads(compile_pack(draft, profile=profile, drafts=True))['units'][0]['ops']
            search = ops[0]['value']['value']['args']
            self.assertEqual((search[0]['bank'], search[1]['name']), ('Petals', 'ESCAPE'))
            self.assertEqual(search[2:], [1, None, 0])
            self.assertEqual(ops[-1]['value']['args'][2:], [1, None, 1])
            self.assertEqual([(o['kind'], o['value']) for o in ops], [(o['kind'], o['value']) for o in other])
            symbols = Symbols(native=True, private={'PETALS': 8}, private_text={'PETALS': 'Petals'},
                              builtins=build.symbols.builtins)
            explicit = expression('FINDELEMENT(Petals, ARGS, 1, 0, 1)', symbols)
            self.assertEqual(expression(render(explicit), symbols).args[3], 0)
            omitted = expression('FINDELEMENT(Petals, ESCAPE(ARGS),,,1)', symbols)
            self.assertEqual(omitted.args[2:], (0, None, 1))
            self.assertEqual(expression(render(omitted), symbols), omitted)
            for bad in ('FINDELEMENT(Petals:1, ARGS)', 'FINDELEMENT(Petals, 1)',
                        'FINDELEMENT(Petals, ARGS,, 3, 1)', 'FINDELEMENT(Petals, ARGS, 1,,)',
                        'FINDELEMENT(Petals, ARGS, 1,, ARGS)', 'FINDELEMENT(Petals, ARGS, 1,, 1, 0)',
                        'MAX(1, 2, 3,, 5)', 'STRCOUNT(ARGS, 1)', 'ESCAPE(1)', 'TOFULL(1)',
                        'MONEYSTR(ARGS)', 'MONEYSTR(1, 2)', 'MONEYSTR(1, "D", 2)'):
                with self.assertRaises((Invalid, Unsupported), msg=bad):
                    expression(bad, symbols, actual=True)

    def test_native_character_columns_and_csv_select(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profile = Profile.native_rules()
            entry, header = root / 'garden.erb', root / 'garden.erh'
            header.write_bytes(b'#DIM CHARADATA SAVEDATA Garden, 1000000\n')
            entry.write_bytes(b'@SYSTEM_TITLE\n#DIM RowId\n#DIMS Query\n'
                              b'RowId = FINDELEMENT(ABLNAME, Query)\n'
                              b'LOCAL = MAX(LOCAL + Garden:ARG:RowId, 0)\n'
                              b'SELECTCASE CSVCALLNAME(RowId)\nCASE "Petal"\n'
                              b'RETURN CSVBASE(ARG, 0)\nENDSELECT\n'
                              b'PRINTFORM %CSVCALLNAME(ARG, 0)%\nRETURN CSVBASE(ARG, 1, 0)')
            build = Session().build(root, profile)
            decl = build.symbols.shared['Garden']
            self.assertEqual((decl.chara, decl.save, decl.second, decl.cells), (True, True, None, 1000000))
            draft = build.draft(entry.name)
            self.assertIn('FINDELEMENT(ABLNAME:0, Query:0)', draft)
            self.assertIn('CSVCALLNAME(', draft)
            ops = json.loads(compile_pack(root, profile=profile))['units'][0]['ops']
            self.assertEqual(ops[2]['value']['type'], 'Builtin')
            self.assertEqual(ops[2]['value']['name'], 'CSVCALLNAME')
            self.assertEqual(ops[-1]['value']['name'], 'CSVBASE')
            self.assertTrue(Session().build(root).files[entry.name][0].issues)
            for bad in ('CSVBASE(1)', 'CSVBASE(1, "x")', 'CSVBASE(1, 2, 0, 0)', 'CSVCALLNAME()',
                        'CSVCALLNAME(1, "x")', 'CSVCALLNAME(1, 2, 3)', 'FINDELEMENT(ABLNAME, 1)',
                        'FINDELEMENT(ABLNAME:1, ARGS)', 'Garden:ARG:1000000'):
                with self.assertRaises((Invalid, Unsupported), msg=bad):
                    expression(bad, build.symbols, actual=True)
            for bad in ('DIM CHARADATA Garden, 1000001', 'DIMS CHARADATA Garden, 65537',
                        'DIM Garden, 65537', 'DIM CHARADATA Garden, 99999, 1'):
                with self.assertRaises(ValueError, msg=bad):
                    Symbols(native=True).header('garden.erh', ('#' + bad).encode(), strict=True)

    def test_core66_floor_saved_integer_extent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            entry, header = root / 'garden.erb', root / 'garden.erh'
            header.write_bytes(b'#DIM CHARADATA SAVEDATA Petals,Width\n#DIM CONST Width = 3\n')
            entry.write_bytes(b'@SYSTEM_TITLE\nPetals:0:2 = 7')
            build = Session().build(root, Profile.native_rules())
            decl = build.symbols.shared['Petals']
            self.assertEqual((decl.kind, decl.chara, decl.save, decl.size, decl.second),
                             ('int', True, True, 3, None))
            self.assertEqual(build.manifest[decl.source].path, header.name)
            self.assertEqual(decl.line, 1)
            self.assertNotIn('Width', build.symbols.shared)
            self.assertFalse(build.files[entry.name][0].issues)
            self.assertIsInstance(build.draft(entry.name), str)
            with self.assertRaises((Invalid, Unsupported)):
                expression('Petals:0:3', build.symbols, actual=True)
            header.write_bytes(b'#DIM CHARADATA SAVEDATA Petals,Width\n')
            unresolved = Session().build(root, Profile.native_rules())
            self.assertNotIn('Petals', unresolved.symbols.shared)

    def test_time_macro_is_a_live_read(self):
        raw = b'#DEFINE Dawn TIME:3\n'
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'clock.erh').write_bytes(raw)
            (root / 'clock.erb').write_bytes(b'@SYSTEM_TITLE\nRETURN GROUPMATCH(Dawn, 1, 2)')
            profile, session = Profile.native_rules(), Session()
            build = session.build(root, profile)
            self.assertIn('GROUPMATCH(TIME:3, 1, 2)', build.draft('clock.erb'))
            self.assertIsNone(build.symbols.constant('Dawn'))
            for token in ('DAWN', 'Dawn:0', 'Dawn()'):
                with self.assertRaises((Invalid, Unsupported)):
                    expression(token, build.symbols)
            (root / 'extra.erb').write_bytes(b'@Dawn\nRETURN')
            self.assertTrue(session.build(root, profile).files['clock.erb'][0].issues)
            with self.assertRaises(ValueError):
                compile_pack(root, profile=profile)
        for bad in (b'#DEFINE Dawn TIME:3+1', b'#DEFINE Dawn TIME:3;!; +1', b'[IF_DEBUG]\n' + raw + b'[ENDIF]'):
            with self.assertRaises(ValueError):
                Symbols(native=True).header('bad.erh', bad, strict=True)

    def test_live_case_and_padded_slots(self):
        from tools.n01.compiler import case_values
        from tools.n01.terms import dynamic_name

        header = b'#DIM SAVEDATA TideMark, 2'
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'tide.erh').write_bytes(header)
            (root / 'tide.erb').write_bytes(b'@SYSTEM_TITLE\nSELECTCASE ARG\nCASE TideMark:1\n'
                b'PRINTFORM {DAY,3}|{BASE:ARG:ARGS,3,RIGHT}|{MAXBASE:ARG:(ARGS:1),0,LEFT}\nENDSELECT')
            ops = json.loads(compile_pack(root, profile=Profile.native_rules()))['units'][0]['ops']
            self.assertEqual(ops[1]['value'], [dict(type='Slot', bank='TideMark', indices=[1])])
            parts = ops[2]['value']['fragments'][::2]
            self.assertEqual([(p['type'], p['value']['bank'], p['width'], p['align']) for p in parts],
                             [('PaddedInteger', 'DAY', 3, None), ('PaddedInteger', 'BASE', 3, 'RIGHT'),
                              ('PaddedInteger', 'MAXBASE', 0, 'LEFT')])
            self.assertEqual([p['value']['indices'][1]['type'] for p in parts[1:]], ['KeywordIndex'] * 2)
        symbols = Symbols(native=True)
        symbols.header('tide.erh', header, strict=True)
        self.assertFalse(dynamic_name(formatted('Tide{ARG}{DAY,3}', symbols)))
        for bad in ('{DAY,4097}', '{DAY+1,3}', '{BASE:ARGS:0}', '{MAXBASE:0:("")}'):
            with self.assertRaises((Invalid, Unsupported), msg=bad):
                formatted(bad, symbols)
        self.assertEqual(str(case_values('0 TO TideMark', False, symbols)[0]), '0 TO TideMark:0')
        self.assertEqual(str(case_values('IS > TideMark', False, symbols)[0]), 'IS > TideMark:0')
        for bad in ('TideMark:ARG', 'TideMark:2', 'IS > TideMark:2', '0 TO ARGS'):
            with self.assertRaises((Invalid, Unsupported), msg=bad):
                case_values(bad, False, symbols)

    def test_dynamic_integer_padding_width(self):
        from tools.n01.terms import PaddedInteger, Slot

        symbols = Symbols(native=True)
        padded = formatted('{DAY,ARG,RIGHT}', symbols).fragments[0]
        self.assertIsInstance(padded, PaddedInteger)
        self.assertEqual(padded.width, Slot('ARG', (0,)))
        self.assertEqual(formatted('{DAY,ARG,RIGHT}', symbols).fragments[0], padded)
        for bad in ('{DAY,ARG+1}', '{DAY,UNKNOWN}', '{DAY,NO}', '{DAY,4097}', '{DAY,ARG,CENTER}'):
            with self.assertRaises((Invalid, Unsupported), msg=bad):
                formatted(bad, symbols)

    def test_dynamic_text_padding_right_width(self):
        from tools.n01.terms import PaddedText, Slot

        symbols = Symbols(native=True)
        padded = formatted('%ARGS,ARG,RIGHT%', symbols).fragments[0]
        self.assertEqual(padded, PaddedText(Slot('ARGS', (0,)), Slot('ARG', (0,)), 'RIGHT'))
        for bad in ('%ARGS,ARG+1,RIGHT%', '%ARGS,UNKNOWN,RIGHT%', '%ARGS,NO,RIGHT%',
                    '%ARGS,ARG,CENTER%'):
            with self.assertRaises((Invalid, Unsupported), msg=bad):
                formatted(bad, symbols)

    def test_dynamic_name_padding_width(self):
        from tools.n01.terms import PaddedText, Slot

        symbols = Symbols(native=True, macro_names=set())
        padded = formatted('%CALLNAME:LOCAL,ARG,RIGHT%', symbols).fragments[0]
        self.assertEqual(padded, PaddedText(Slot('CALLNAME', ('LOCAL',)), Slot('ARG', (0,)), 'RIGHT'))

    def test_native_repetition_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'repeat.erb').write_bytes(REPETITION.encode())
            profile = Profile.native_rules()
            before = json.loads(compile_pack(root, profile=profile))['units'][0]['ops']
            draft = Session().build(root, profile).draft('repeat.erb')
            drafts = root / 'drafts'
            drafts.mkdir()
            (drafts / 'repeat.story').write_bytes(draft.encode())
            after = json.loads(compile_pack(drafts, profile=profile, drafts=True))['units'][0]['ops']
            self.assertEqual([(o['kind'], o['value']) for o in before], [(o['kind'], o['value']) for o in after])
            fields = before[2]['value']['fragments'][1::2]
            self.assertEqual([v['op'] for v in fields], ['*', '*', '*'])
            self.assertEqual([v['args'][0]['bank'] for v in fields[:2]], ['LOCALS', 'LOCAL'])
        for bad in ('"x" + 2', '2 == "2"', '"x" * "y"', '"x" / 2'):
            with self.subTest(bad=bad), self.assertRaises((Invalid, Unsupported)):
                expression(bad, Symbols(native=True), actual=True)
        with self.assertRaises(Invalid):
            expression('2 * "x"', Symbols(), actual=True)

    def test_range_draw_and_live_csv_terms(self):
        from tools.n01.symbols import BUILTINS
        from tools.n01.terms import Builtin, RandomIndex, RandomRange, Slot, calls, render, stable_index

        symbols = Symbols(native=True, compati_rand=False, builtins=BUILTINS, methods={'peak'})
        draw = expression('RAND(1, Peak(ARG) + 2)', symbols)
        self.assertIsInstance(draw, RandomRange)
        self.assertEqual((draw.low, [c.name for c in calls(draw)]), (1, ['peak']))
        self.assertEqual(expression(render(draw), symbols), draw)
        self.assertEqual(expression('RAND(0, 4)', symbols), RandomRange(0, 4))
        live = expression('RAND(LOCAL:2, ARG:1)', symbols)
        self.assertEqual(expression(render(live), symbols), RandomRange(Slot('LOCAL', (2,)), Slot('ARG', (1,))))
        self.assertEqual(expression('RAND(4)', symbols), RandomIndex(4))
        self.assertFalse(stable_index(expression('FLAG:(RAND(0, ARG))', symbols)))
        self.assertEqual(expression('RAND:CHARANUM', symbols), RandomIndex(Slot('CHARANUM', ())))
        self.assertEqual(expression('EXISTCSV(ARG)', symbols), Builtin('EXISTCSV', (Slot('ARG', (0,)),)))
        for bad in ('RAND(1, 1)', 'RAND(2, 7)', 'RAND(ARG, 7)', 'RAND(0, ARGS)', 'RAND(0, 4, 7)',
                    'EXISTCSV(ARGS)', 'EXISTCSV(0, 1)', 'EXISTCSV()'):
            with self.assertRaises((Invalid, Unsupported), msg=bad):
                expression(bad, symbols)
        with self.assertRaises(Unsupported):
            expression('EXISTCSV(0)', Symbols(native=True, methods={'existcsv'}))

    def test_numeric_operand_rename_scopes(self):
        from tools.n01.symbols import BUILTINS
        from tools.n01.terms import resolve_conditional_renames

        symbols = Symbols(native=True, builtins=BUILTINS, methods={'score'})
        symbols.table('CSV/_Rename.csv', '2,Seed\n9,S\u200be\u200bed\n'.encode())
        for line, expected in (
                ('ELSEIF STRCOUNT(CSTR:[[Seed]]:1, "x;y") ; note', 'ELSEIF STRCOUNT(CSTR:2:1, "x;y") ; note'),
                ('SIF !RAND:(1+Score([[S\u200be\u200bed]]))', 'SIF !RAND:(1+Score(9))'),
                ('RESULT:0 = [[Seed]]; [[other]]', 'RESULT:0 = 2; [[other]]'),
                ('SETBIT CFLAG:[[Seed]]:1, 3', 'SETBIT CFLAG:2:1, 3'),
                ('SELECTCASE Score([[Seed]], [[Seed]])', 'SELECTCASE Score(2, 2)'),
                ('CALLF Emit(ARGS, Score([[Seed]], "x,y"))', 'CALLF Emit(ARGS, Score(2, "x,y"))')):
            self.assertEqual(resolve_conditional_renames(line, symbols), expected)
        for bad in ('IF [[Seed]] + [[Missing]]', 'IF x[[Seed]]', 'SIF [[Seed]]2', 'IF [[Seed]] ;#; WAIT',
                    'SETBIT CFLAG:[[Seed]], 3', 'INVERTBIT CFLAG:[[Seed]]:1, [[Seed]]',
                    'RESULT:[[Seed]] = 1', 'LOCALS = [[Seed]]', 'PRINTL [[Seed]]', '@[[Seed]]',
                    'CALLF Emit("[[Seed]]")', 'CALLF Emit(TOSTR([[Seed]]))', 'CALLF Emit[[Seed]]()'):
            self.assertEqual(resolve_conditional_renames(bad, symbols), bad)

    def test_granted_rename_method_and_form_fields(self):
        from tools.n01.terms import resolve_conditional_renames

        symbols = Symbols(native=True, methods={'gate2on'})
        symbols.table('CSV/_Rename.csv', b'2,007\n5,Other\n')
        for line, expected in (
                ('SIF Gate[[007]]On() == ARG^[[Other]]', 'SIF Gate2On() == ARG^5'),
                ('SIF ARGS == @"%NAME:[[007]]%"', 'SIF ARGS == @"%NAME:2%"'),
                ('PRINTFORML n=%NAME:[[007]]% {FLAG:[[Other]]}', 'PRINTFORML n=%NAME:2% {FLAG:5}'),
                ('LOCALS = %NAME:[[007]]%', 'LOCALS = %NAME:2%')):
            self.assertEqual(resolve_conditional_renames(line, symbols), expected)
        for bad in ('SIF Gate[[Other]]On() == 0', 'SIF Gate[[007]]On == 2', 'SIF 3[[007]] == 2',
                    'SIF ARGS == "[[007]]"', 'SIF ARGS == @"[[007]]"', 'SIF Gate[007]On() == 2',
                    'PRINTFORML [[007]] {[[Other]]}', 'PRINTFORML {[[007]]} %NAME:[[7]]%',
                    'PRINTFORML %NAME:[[[007]]]%', 'PRINTFORML %NAME:[[007]]', 'PRINTL %NAME:[[007]]%',
                    'CALLFORM Gate[[007]]On()', 'SIF ARG^[[007]] ;#; WAIT'):
            self.assertEqual(resolve_conditional_renames(bad, symbols), bad)

    def test_numeric_rename_decl_and_actuals(self):
        from tools.n01.terms import resolve_conditional_renames

        symbols = Symbols(native=True)
        symbols.table('CSV/_Rename.csv', b'3,Blue\n5,Sky-2\n')
        for line, expected in (
                ('@Shade(ARG, ARG:1=[[Blue]])', '@Shade(ARG, ARG:1=3)'),
                ('CALL Shade(1, [[Blue]])', 'CALL Shade(1, 3)'),
                ('SIF ARGS == @"[x]%NAME:[[Sky-2]]%" ; ok', 'SIF ARGS == @"[x]%NAME:5%" ; ok'),
                ('RETURN ARG + [[Blue]]', 'RETURN ARG + 3')):
            self.assertEqual(resolve_conditional_renames(line, symbols), expected)
        for bad in ('@Shade[[Blue]](ARG)', '@Shade(ARGS=[[Blue]])', '@Shade(ARG:[[Blue]])',
                    '@Shade(ARG=[[Blue]],ARG:1=[[Missing]])', 'CALL Shade(1, "[[Blue]]")',
                    'CALL Shade(1, x[[Blue]])', 'RETURN [[Blue]]1', 'SIF ARGS == @"[x][[Blue]]"'):
            self.assertEqual(resolve_conditional_renames(bad, symbols), bad)

    def test_conditional_numeric_rename_boundaries(self):
        from tools.n01.terms import ConditionalText, resolve_conditional_renames

        symbols = Symbols(native=True)
        symbols.table('CSV/_Rename.csv', b'2,Seed\n3,Rain\n')
        line = r'RESULTS:1 = %\@ARG == [[Seed]]?left,;{ARG}#right\@%'
        changed = resolve_conditional_renames(line, symbols)
        self.assertEqual(changed, line.replace('[[Seed]]', '2'))
        value = formatted(changed.partition('=')[2].strip(), symbols)
        self.assertIsInstance(value.fragments[0], ConditionalText)
        self.assertEqual(value.fragments[0].test.args[1], 2)
        self.assertEqual(value.fragments[0].yes.fragments[0], 'left,;')
        self.assertEqual(formatted(value.render(), symbols), value)
        other = r'LOCALS = \@[[Seed]] < [[Rain]]?yes#no\@'
        self.assertEqual(resolve_conditional_renames(other, symbols), r'LOCALS = \@2 < 3?yes#no\@')
        for bad in (line + ',1', line[:-1], line.replace('left', '[[Rain]]'), line.replace('Seed', 'seed'),
                    line.replace('[[Seed]]', '"[[Seed]]"'), line.replace('[[Seed]]', 'x[[Seed]]'),
                    line.replace('[[Seed]]', '[[Seed]]2'), line.replace('=', '+=', 1),
                    line.replace('RESULTS:1 = ', 'PRINTFORM;'), other.replace('Rain', 'Unknown')):
            self.assertEqual(resolve_conditional_renames(bad, symbols), bad)
        self.assertEqual(resolve_conditional_renames(line, Symbols()), line)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'CSV').mkdir()
            (root / 'CSV/_Rename.csv').write_bytes(b'2,Seed\n')
            source = root / 'test.erb'
            source.write_bytes(('@SYSTEM_TITLE\n' + line).encode())
            profile = Profile.native_rules()
            op, = json.loads(compile_pack(root, profile=profile))['units'][0]['ops']
            self.assertEqual(op['value']['value']['fragments'][0]['type'], 'ConditionalText')
            self.assertEqual(op['at'][2], source.stat().st_size)
            self.assertNotIn('[[', Session().build(root, profile).draft(source.name))
            source.write_bytes(('@SYSTEM_TITLE\n' + line + ',1').encode())
            with self.assertRaises(ValueError):
                compile_pack(root, profile=profile)
        symbols.table('CSV/_Rename.csv', b'8,Seed\n')
        self.assertEqual(resolve_conditional_renames(line, symbols), line)

    def test_conditional_arguments_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, draft = root / 'source', root / 'draft'
            source.mkdir()
            draft.mkdir()
            (source / 'a.erb').write_bytes(SAMPLE.encode())
            profile = Profile.native_rules()
            packet = json.loads(compile_pack(source, profile=profile))
            ops = packet['units'][0]['ops']
            outer = ops[1]['value']['fragments'][1]
            self.assertEqual(outer['type'], 'ConditionalText')
            arg = outer['yes']['fragments'][0]['args'][0]
            self.assertEqual(arg['args'][1]['name'], 'TOSTR')
            inner = arg['args'][0]['args'][0]
            self.assertEqual(inner['yes']['fragments'][0]['name'], 'e_count')
            self.assertEqual(inner['no']['fragments'][0]['text'], 'a"#%')
            self.assertEqual(ops[3]['value']['args'][0]['no']['fragments'][0], '#')
            (draft / 'a.story').write_bytes(Session().build(source, profile).draft('a.erb').encode())
            other = json.loads(compile_pack(draft, profile=profile, drafts=True))
            for a, b in zip(packet['units'], other['units'], strict=True):
                self.assertEqual([(op['kind'], op['value']) for op in a['ops']],
                                 [(op['kind'], op['value']) for op in b['ops']])

    def test_expression_boundaries_and_rejections(self):
        symbols = Symbols(native=True)
        text = r'(\@1?left,;#right\@, "a\";,b")'
        self.assertEqual(strip_comment(text + ';tail'), text)
        self.assertEqual(arguments(text), (r'\@1?left,;#right\@', r'"a\";,b"'))
        self.assertEqual(expression(r'"\e"', symbols, actual=True).text, r'\e')
        self.assertEqual(expression(r'@"\e"', symbols, actual=True).text, 'e')
        self.assertEqual(formatted(r'\@1?\s\t#skip\@', symbols).fragments[0].yes, '')
        mixed = formatted(r'%"a\";#%" + ARGS + "b"%', symbols)
        self.assertEqual(formatted(mixed.render(), symbols), mixed)
        for bad in (r'%@"\@1?open#no"%', r'\@1?%"missing%#no\@', r'%"abc" + 2%',
                    r'%@"{ARG}"%', r'%@"+++"%', ' %' + '@"%' * 18 + 'ARGS' + '%"' * 18 + '%'):
            with self.subTest(bad=bad), self.assertRaises((Invalid, Unsupported)):
                formatted(bad, symbols)
