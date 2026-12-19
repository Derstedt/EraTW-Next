"""Original name-domain and method binding checks, without running the host."""
import unittest

from tools.n01.batch import Build, Profile, bind
from tools.n01.compiler import _form_method, lower
from tools.n01.dispatch import may_name
from tools.n01.symbols import BUILTINS, PackageNames, Symbols, builtin_conflicts
from tools.n01.terms import Format, Slot, calls


class DispatchTests(unittest.TestCase):
    def test_numeric_guard_windows(self):
        from tools.n01.numeric import dispatch_query, registration_gate

        raw = (b'@Plant(SeedKey)\n#DIMS SeedKey\n#DIM PosNum\nFOR PosNum, 0, 38\n'
               b'TRYCCALLFORM Bud%SeedKey%{PosNum}\nCALLF MarkIt(SeedKey, PosNum)\nCATCH\nENDCATCH\nNEXT\n'
               b'@Grow(ARG, Shade, YearNum)\n#FUNCTIONS\n#DIMS Shade\n#DIM YearNum\n#DIM Depth\n#DIMS Rows, 6\n'
               b'SIF !INRANGE(YearNum, 0, 37)\nRETURNF ""\nSIF !HasRow(Shade, YearNum)\nRETURNF ""\n'
               b'Depth += 1\nRows:Depth = %Shade%{YearNum}\nCALLFORMF %Shade%{YearNum}(ARG, Rows:Depth)\n'
               b'RETURNF "done"')

        def parse(data):
            symbols = Symbols(native=True, builtins=BUILTINS, methods={'markit', 'hasrow', 'grow'},
                              text_methods={'grow'})
            units = lower(data, author=False, aliases={}, symbols=symbols)
            self.assertFalse([u.issues for u in units if u.issues])
            return units

        plant, grow = parse(raw)
        self.assertEqual(registration_gate(plant, 2), ('Bud', '', ''))
        self.assertEqual(dispatch_query(grow, 8), (grow.ops[3].value.args[0], 37))
        self.assertIsNone(registration_gate(parse(raw.replace(b'MarkIt(SeedKey, PosNum)', b'MarkIt(SeedKey, 1)'))[0], 2))
        for before, after in ((b'!HasRow', b'HasRow'), (b'HasRow(Shade, YearNum)', b'HasRow(Shade, ARG)'),
                              (b'Depth += 1', b'YearNum += 1'), (b'Depth += 1', b'Depth += HasRow(Shade, ARG)')):
            self.assertIsNone(dispatch_query(parse(raw.replace(before, after))[1], 8), after)

    def test_numeric_declared_hits(self):
        from tools.n01.numeric import project_numeric

        raw = ('@BudOak20_1\n@BudOak20_1\n@BUDI_7\n@BudOak_12\n@BudOak0_12\n'
               '@Oak201(ARG)\n#FUNCTION\nRETURNF 1\n@Oak201(ARG)\n#FUNCTION\nRETURNF 1\n'
               '@ı7\nWAIT\n@I7\nUNKNOWN\n@Oak012\nWAIT\n@Oak12\nWAIT\n@Oak0012\nWAIT\n@Oak3\nWAIT')

        def project(text, trim=False):
            package = PackageNames()
            data = text.encode()
            builtin_conflicts(data, package, erb=True)
            group = lower(data, author=False, aliases={}, symbols=Symbols(native=True))
            return project_numeric(('Bud', '_', ''), 37, {'tree.erb': group[1:] if trim else group}, package)

        # The declared error, procedure, duplicate method and all valid
        # decimal splits survive. The unobserved 201 is also 'Oak20' + 1.
        self.assertEqual(project(raw), frozenset({'Oak201', 'ı7', 'I7', 'Oak012', 'Oak12'}))
        self.assertIsNone(project(raw, trim=True))
        self.assertEqual(project(raw + '\n@BudBad_1'), frozenset())
        self.assertIsNone(project(raw + '\n@BudOther_902\nCALL Oak3'))

    def test_native_case_literal_or(self):
        def parse(case):
            raw = f'@entry\nSELECTCASE ARG\nCASE {case}\nRETURN 1\nENDSELECT'.encode()
            return lower(raw, author=False, aliases={}, symbols=Symbols(native=True))[0]

        for case, expected in (('0 || 2', 1), ('0 || 0', 0), ('2 || 0', 1),
                                ('9223372036854775807 || 0', 1)):
            unit = parse(case)
            self.assertFalse(unit.issues, case)
            self.assertEqual(unit.ops[1].value, (expected,), case)
        for case in ('ARG || 2', 'RAND:2 || 0', '0 || ARG', '01 || 2',
                     '9223372036854775808 || 0'):
            unit = parse(case)
            self.assertFalse(unit.ops)
            self.assertEqual(unit.issues[0].code, 'case-value', case)

    def test_native_case_rand_diagnostic_contract(self):
        from tools.n01.terms import Unsupported, expression

        def parse(case):
            raw = f'@entry\nSELECTCASE ARG\nCASE {case}\nRETURN 1\nENDSELECT'.encode()
            return lower(raw, author=False, aliases={}, symbols=Symbols(native=True))[0]

        for case in ('RAND:2', 'RAND:2 || 0', 'IS > RAND:2'):
            unit = parse(case)
            self.assertFalse(unit.ops, case)
            self.assertEqual(unit.issues[0].code, 'case-value', case)
        for text in ('RAND:2', 'RAND:2 || 0'):
            with self.assertRaises(Unsupported, msg=text) as caught:
                expression(text, Symbols(native=True))
            self.assertEqual(caught.exception.args, ('random-policy',), text)

    def test_possible_spellings(self):
        def parse(suffix):
            return _form_method('Bud%ARGS%_' + suffix + '()', Symbols(native=True)).form

        # Same coarse template, different domains. An unknown text slot may be
        # empty, contain separators, or consume digits before the integer.
        number = parse('{ARG}')
        choice = parse('{ARG ? 3 # 7}')
        names = ('Bud_3', 'Bud_A2_7', 'Bud_8', 'Bud_03', 'bud_3', 'Bud_9223372036854775808')
        self.assertEqual([n for n in names if may_name(number, n)], list(names[:3]))
        self.assertEqual([n for n in names if may_name(choice, n)], list(names[:2]))
        self.assertTrue(may_name(number, 'Bud_9223372036854775807'))
        self.assertTrue(may_name(number, 'Bud_0'))
        self.assertTrue(may_name(parse('{ARG}{3}'), 'Bud_03'))
        self.assertTrue(may_name(parse('{ARG}{3}'), 'Bud_123'))
        self.assertFalse(may_name(parse('{-1}'), 'Bud_1'))
        self.assertFalse(may_name(parse('{0 ? 3 # 7}'), 'Bud_3'))
        text = parse(r'%\@ARG?X#Y\@%_{ARG}')
        self.assertTrue(may_name(text, 'Bud_Y_0'))
        self.assertFalse(may_name(text, 'Bud_Z_0'))

        # The trailing literal cannot match. Exhaustion must nevertheless
        # retain the candidate instead of returning a partial negative result.
        many = Format((Slot('ARGS', (0,)),) * 40 + ('Z',))
        self.assertTrue(may_name(many, 'A' * 512))

    def test_multi_hole_try_envelopes(self):
        from tools.n01.batch import _try_envelope

        def link(raw):
            package = PackageNames()
            builtin_conflicts(raw, package, erb=True)
            units = lower(raw, author=False, aliases={}, symbols=Symbols(native=True))
            return bind({'route.erb': units}, package=package)['route.erb']

        # The same folded template is used by four op kinds. Never cache a
        # site's narrower integer choices or turn a failing hit into a miss.
        raw = (b'@Route\nTRYCALLFORM Path%ARGS%_tag{ARG}_id{ARG:1}\nRETURN 0\n'
               b'@Narrow\nTRYCALLFORM Path%ARGS%_tag{ARG ? 1 # 2}_id{ARG:1}(1)\n'
               b'@Wide\nTRYCCALLFORM path%ARGS%_TAG{ARG}_ID{ARG:1}\nCATCH\nENDCATCH\n'
               b'@ArgsRoute\nTRYCCALLFORM Path%ARGS%_tag{ARG}_id{ARG:1}(1)\nCATCH\nENDCATCH\n'
               b'@PathAny_tag1_id2(ARG)\nRETURN 1\n@PathOther_1_2\nUNKNOWN\n@Path_tag01_id2\nUNKNOWN\n')
        self.assertFalse([u.issues for u in link(raw)[:4] if u.issues])
        clash = link(raw + '@PathI_tag1_id2(ARG)\nWAIT\n@Pathı_tag1_id2(ARG)\nWAIT'.encode())
        self.assertEqual([u.issues[0].code for u in clash[:4]], ['dynamic-coverage'] * 4)
        for bad in ('Path_tag3_id2', 'pATH_tag1_id2_tag3_İd4'):
            linked = link(raw + f'@{bad}\nUNKNOWN'.encode())
            self.assertFalse(linked[1].issues)
            self.assertEqual([linked[i].issues[0].code for i in (0, 2, 3)], ['callee'] * 3)

        adjacent = b'@Route\nTRYCALLFORM Petal%ARGS%_n{ARG}{ARG:1}\n@Petal_n03\nUNKNOWN\n'
        self.assertEqual(link(adjacent + b'@Petal_n12\nWAIT')[0].issues[0].code, 'callee')
        # No proven hits: keep the old nonempty envelope, even for impossible names.
        self.assertEqual(link(adjacent.replace(b'_n03', b'_no'))[0].issues[0].code, 'callee')
        index = [('A' * 510 + 'ZB', 'a' * 510 + 'zb'), ('AZ0', 'az0')]
        self.assertEqual(_try_envelope(('*',) * 40 + ('Z', '#'), index), tuple(k for _, k in index))

    def test_repeated_procedure_guards_are_per_site(self):
        # No fixed fragments. The same *#* envelope can hit different names.
        raw = (b'@Narrow\nCALLFORMF %ARGS%{ARG ? 3 # 7}%ARGS:1%(1)\n'
               b'@Wide\nCALLFORMF %ARGS%{ARG}%ARGS:1%(1)\n'
               b'@Surplus\nCALLFORMF %ARGS%{ARG ? 1 # 3}%ARGS:1%(1)\n'
               b'@Exact\nCALLFORMF Pod{ARG}()\n'
               b'@Bud3(ARG)\n#FUNCTION\nRETURNF ARG\n@Bud1\n#FUNCTION\nRETURNF 1\n'
               b'@pod8\nWAIT\n@Pod8\nWAIT\n@Leaf\nWAIT\n@Leaf\nWAIT')
        package = PackageNames()
        builtin_conflicts(raw, package, erb=True)
        symbols = Symbols(native=True, methods=package.methods(set()))
        units = lower(raw, author=False, aliases={}, symbols=symbols)
        self.assertFalse([u.issues for u in units if u.issues])
        linked = bind({'buds.erb': units}, package=package)['buds.erb']
        self.assertEqual(linked[0].ops[0].kind, 'call-form-method')
        self.assertEqual([u.issues[0].code for u in linked[1:4]],
                         ['dynamic-coverage', 'arity', 'dynamic-coverage'])
        self.assertEqual(linked[6].issues[0].code, 'ambiguous')
        # The scan still counts two Leaf declarations. One missing Unit is not
        # evidence that both original spellings are outside the site's domain.
        partial = bind({'buds.erb': units[:-1]}, package=package)['buds.erb']
        self.assertEqual(partial[0].issues[0].code, 'dynamic-coverage')

    def test_method_defaults_and_edges_in_ir26(self):
        callers = (b'@PickNote\n#DIM STATIC NOTES, 3 = -1, 0, 4\nSELECTCASE ARG\n'
                   b'CASE Pitch(), 9\nRETURN 1\nENDSELECT\n'
                   b'@ScaleNote\nPOWER LOCAL:0, Pitch(2), Pitch()\n'
                   b'@AddNote\nSOURCE:TARGET:2 += Pitch()\n')
        method = b'@Pitch(ARG = -2, ARGS = "sun")\n#FUNCTION\n'
        package = PackageNames()
        builtin_conflicts(callers + method, package, erb=True)
        symbols = Symbols(native=True, system_no_target=False, methods=package.methods(set()))
        units = lower(callers + method + b'RETURNF ARG', author=False, aliases={}, symbols=symbols)
        linked = bind({'song.erb': units}, package=package)
        self.assertFalse([u.issues for u in linked['song.erb'] if u.issues])
        self.assertEqual(linked['song.erb'][2].ops[0].kind, 'character-update')
        # draft() re-lowers the generated text and checks semantic equality.
        draft = Build((), Profile.native_rules(), linked, 0, symbols).draft('song.erb')
        self.assertIn('私有 STATIC NOTES, 3 = -1, 0, 4\n', draft)
        self.assertIn('取值 pitch((-2), "sun"), 9\n', draft)
        self.assertIn('求幂写入 LOCAL:0, pitch(2, "sun"), pitch((-2), "sun")\n', draft)
        self.assertIn('赋值 SOURCE:TARGET:2 += pitch((-2), "sun")\n', draft)

        # Rebind the unchanged caller units against a failed implementation.
        broken = lower(method + b'UNKNOWN', author=False, aliases={}, symbols=symbols)
        failed = bind({'song.erb': units[:-1] + broken}, package=package)['song.erb']
        self.assertEqual([(u.issues[0].code, u.issues[0].via) for u in failed[:3]],
                         [('callee', ('song.erb', 3))] * 3)

    def test_times_and_csv_selector_draft(self):
        raw = (b'@Entry\nCALL TunePanel\n@TunePanel\nSELECTCASE CSVCALLNAME(VoiceId())\n'
               b'CASE "Dawn"\nTIMES EQUIP:TARGET:Chime, -0.12500\nPRINTFORM %EQUIPNAME:Chime%\n'
               b'ENDSELECT\n@VoiceId(ARG = 5)\n#FUNCTION\nRETURNF ARG')
        package = PackageNames()
        package.builtins = BUILTINS - builtin_conflicts(raw, package, erb=True)
        symbols = Symbols(native=True, methods=package.methods(set()), builtins=package.builtins)
        symbols.table('CSV/EQUIP.csv', b'4,Chime\n', strict=True)
        units = lower(raw, author=False, aliases={}, symbols=symbols)
        self.assertFalse([u.issues for u in units if u.issues])
        linked = bind({'chime.erb': units}, package=package)
        draft = Build((), Profile.native_rules(), linked, 0, symbols).draft('chime.erb')
        self.assertIn('选择 CSVCALLNAME(voiceid(5))\n取值 "Dawn"\n', draft)
        self.assertIn('倍率写入 EQUIP:TARGET:4, -0.12500\n', draft)
        self.assertIn('%EQUIPNAME:4%', draft)

        # A missing nested method invalidates the selector and its caller.
        failed = bind({'chime.erb': units[:-1]}, package=package)['chime.erb']
        self.assertEqual([u.issues[0].code for u in failed], ['callee', 'unresolved-call'])

    def test_callformf_entry_branch_domain(self):
        route = (b'@Route\nIF ARG\nLOCAL = 3\nELSE\nLOCAL = 7\nENDIF\nCALLFORMF Chime{LOCAL}(1)\n'
                 b'@Wide\nCALLFORMF Chime{LOCAL}(1)\n')
        targets = (b'@Chime3(ARG)\n#FUNCTION\nRETURNF ARG\n@Chime7(ARG)\n#FUNCTION\nRETURNF ARG\n'
                   b'@Chime9\n#FUNCTION\nRETURNF 0\n@Touch\nLOCAL = 9')

        def link(source, peers=targets, extra=b''):
            raw = source + peers
            package = PackageNames()
            builtin_conflicts(raw, package, erb=True)
            units = lower(raw, author=False, aliases={}, symbols=Symbols(native=True, methods=package.methods(set())))
            self.assertFalse([u.issues for u in units if u.issues])
            if extra:
                builtin_conflicts(extra, package, erb=True)
            return bind({'notes.erb': units}, package=package)['notes.erb']

        branch = b'@Entry\nIF 0\nLOCAL = 2\nELSE\nLOCAL = 6\nENDIF\nCALLFORMF Echo{LOCAL}(5)\n'
        only_six = b'@Echo6(ARG)\n#FUNCTION\nRETURNF ARG'
        self.assertFalse(link(branch, only_six)[0].issues)
        self.assertFalse(link(branch.replace(b'IF 0', b'IF 1'), only_six.replace(b'Echo6', b'Echo2'))[0].issues)
        for test in (b'IF ARG', b'IF FLAG:0', b'IF 1'):
            self.assertEqual(link(branch.replace(b'IF 0', test), only_six)[0].issues[0].code, 'dynamic-coverage')

        joined, wide = link(route)[:2]
        self.assertEqual(joined.ops[-1].value.form.fragments, ('Chime', Slot('LOCAL', (0,))))
        self.assertEqual(wide.issues[0].code, 'arity')
        self.assertFalse(link(route.replace(b'= 7', b'= 3'))[0].issues)
        for bad in (route.replace(b'ELSE\nLOCAL = 7\n', b''), route.replace(b'LOCAL = 7', b'LOCAL:1 = 7'),
                    route.replace(b'= 7', b'= ARG'), route.replace(b'= 7', b'= 9'),
                    route.replace(b'ENDIF', b'ENDIF\nCALL Touch'), route.replace(b'ENDIF', b'ENDIF\nTRYCALL Touch'),
                    route.replace(b'ENDIF', b'ENDIF\nREPEAT 1\nLOCAL = 9\nREND')):
            self.assertEqual(link(bad)[0].issues[0].code, 'arity', bad)
        for peers in (targets.replace(b'Chime7', b'chime7'), targets.replace(b'Chime7', b'Chime8')):
            self.assertEqual(link(route, peers)[0].issues[0].code, 'dynamic-coverage')
        partial = link(route, extra=b'@Chime7(ARG)\n#FUNCTION\nRETURNF 2')
        self.assertEqual(partial[0].issues[0].code, 'dynamic-coverage')

    def test_callformf_private_prefix_is_a_site_local_proof(self):
        raw = (b'@Fixed\n#DIMS CONST Stems, 2 = "Fog", "Iris"\nCALLFORMF %Stems:1%{ARG}(1)\n'
               b'@Mutable\n#DIMS STATIC Stems = "Iris"\nCALLFORMF %Stems%{ARG}(1)\n'
               b'@Indexed\n#DIMS CONST Stems, 2 = "Fog", "Iris"\nCALLFORMF %Stems:ARG%{ARG}(1)\n'
               b'@Reachable\n#DIMS CONST Stems = "Fog"\nCALLFORMF %Stems%{ARG}(1)\n'
               b'@Iris2(ARG)\n#FUNCTION\nRETURNF ARG\n@Fog9\nWAIT\n@Fog9\nWAIT')
        package = PackageNames()
        builtin_conflicts(raw, package, erb=True)
        symbols = Symbols(native=True, methods=package.methods(set()))
        units = lower(raw, author=False, aliases={}, symbols=symbols)
        self.assertFalse([u.issues for u in units if u.issues])
        linked = bind({'iris.erb': units}, package=package)['iris.erb']
        self.assertEqual(linked[0].ops, units[0].ops)  # retain the original slot read
        self.assertEqual([u.issues[0].code for u in linked[1:4]], ['dynamic-coverage'] * 3)
        # A possible declaration with no Unit must still block the proven prefix.
        builtin_conflicts(b'@Iris7\n#FUNCTION', package, erb=True)
        partial = bind({'iris.erb': units}, package=package)['iris.erb']
        self.assertEqual(partial[0].issues[0].code, 'dynamic-coverage')

    def test_character_cell_methods_and_search_hole_round_trip(self):
        raw = (b'@Entry\nCALL MixNotes\n@MixNotes\n#DIMS STATIC Hues, 2 = "sun", "sky"\n'
               b'EXP:(PickOwner()):(PickAxis(, 3)) += 1\nEXP:TARGET:(PickAxis()) -= 2\n'
               b'STAIN:TARGET:0 |= FINDELEMENT(Hues, ESCAPE(ARGS), 0,, MatchFlag())\n'
               b'@PickOwner(ARG = 4)\n#FUNCTION\nRETURNF ARG\n'
               b'@PickAxis(ARG = 5, ARG:1 = 8)\n#FUNCTION\nRETURNF ARG\n'
               b'@MatchFlag(ARG = 1)\n#FUNCTION\nRETURNF ARG')
        package = PackageNames()
        package.builtins = BUILTINS - builtin_conflicts(raw, package, erb=True)
        symbols = Symbols(native=True, methods=package.methods(set()), builtins=package.builtins)
        units = lower(raw, author=False, aliases={}, symbols=symbols)
        self.assertFalse([u.issues for u in units if u.issues])
        linked = bind({'notes.erb': units}, package=package)
        ops = linked['notes.erb'][1].ops
        self.assertEqual([op.kind for op in ops], ['character-update'] * 3)
        search = ops[2].value.value
        self.assertIsNone(search.args[3])
        self.assertEqual(search.args[4].args, (1,))
        draft = Build((), Profile.native_rules(), linked, 0, symbols).draft('notes.erb')
        self.assertIn('赋值 EXP:(pickowner(4)):(pickaxis(5, 3)) += 1\n', draft)
        self.assertIn('赋值 EXP:TARGET:(pickaxis(5, 8)) -= 2\n', draft)
        self.assertIn('赋值 STAIN:TARGET:0 |= FINDELEMENT(Hues:0, ESCAPE(ARGS:0)', draft)

        # The only use of PickOwner is the destination of an AddConst update.
        failed = bind({'notes.erb': units[:2] + units[3:]}, package=package)['notes.erb']
        self.assertEqual([u.issues[0].code for u in failed[:2]], ['callee', 'unresolved-call'])

    def test_print_values_in_debug_case_round_trip(self):
        raw = (b'@Entry\nCALL Rhythm\n@Rhythm\nSELECTCASE ARG\nCASE 2\n;#; CALLF CueText()\n'
               b'PRINTV "cue," + CueText(), 1 + BeatTick() * 2, BeatTick(3)\n'
               b'PRINTVL ARGS + "!", ARG + 2\nPRINTVW "done"\nENDSELECT\n'
               b'@CueText(ARGS = "go")\n#FUNCTIONS\nRETURNF ARGS\n'
               b'@BeatTick(ARG = 4)\n#FUNCTION\nFLAG:3 += 1\nRETURNF ARG')
        package = PackageNames()
        builtin_conflicts(raw, package, erb=True)
        symbols = Symbols(native=True, methods=package.methods(set()), text_methods=frozenset(package.strings))
        units = lower(raw, author=False, aliases={}, symbols=symbols)
        self.assertFalse([u.issues for u in units if u.issues])
        linked = bind({'beat.erb': units}, package=package)
        ops = linked['beat.erb'][1].ops
        self.assertEqual([op.kind for op in ops], ['select', 'case', 'debug-if', 'call-method', 'debug-end',
                                                   'print-values', 'print-values-line', 'print-values-wait', 'end-select'])
        self.assertEqual([c.name for c in calls(ops[5].value)], ['cuetext', 'beattick', 'beattick'])
        draft = Build((), Profile.native_rules(), linked, 0, symbols).draft('beat.erb')
        self.assertIn('取值 2\n调试开始\n执行方法 cuetext("go")\n调试结束\n'
                      '逐项输出 ("cue," + cuetext("go")), (1 + (beattick(4) * 2)), beattick(3)\n'
                      '逐项输出行 (ARGS:0 + "!"), (ARG:0 + 2)\n逐项输出等待 "done"\n结束选择\n', draft)

        # A failed method used only by PRINTV still blocks both callers.
        broken = lower(b'@BeatTick(ARG = 4)\n#FUNCTION\nUNKNOWN', author=False, aliases={}, symbols=symbols)
        failed = bind({'beat.erb': units[:-1] + broken}, package=package)['beat.erb']
        self.assertEqual([(u.issues[0].code, u.issues[0].via) for u in failed[:2]],
                         [('callee', ('beat.erb', 1)), ('callee', ('beat.erb', 3))])

    def test_required_callform_guards_and_edges(self):
        raw = (b'@Entry\nCALL Route\n@Route\nCALLFORM Pier{MarkId()}(MarkId(7))\n'
               b'@Pier1(ARG)\nWAIT\n@MarkId(ARG = 1)\n#FUNCTION\nRETURNF ARG\n')
        package = PackageNames()
        builtin_conflicts(raw, package, erb=True)
        symbols = Symbols(native=True, methods=package.methods(set()))
        units = lower(raw, author=False, aliases={}, symbols=symbols)
        linked = bind({'pier.erb': units}, package=package)
        draft = Build((), Profile.native_rules(), linked, 0, symbols).draft('pier.erb')
        self.assertIn('插值调用 Pier{markid(1)}(markid(7))', draft)
        # A second possible target must be checked even with one valid target.
        builtin_conflicts(b'@Pier2(ARG)\nWAIT', package, erb=True)
        partial = bind({'pier.erb': units}, package=package)['pier.erb']
        self.assertEqual(partial[1].issues[0].code, 'dynamic-coverage')
        broken = lower(b'@Pier2(ARG)\nUNKNOWN', author=False, aliases={}, symbols=symbols)
        failed = bind({'pier.erb': units + broken}, package=package)['pier.erb']
        self.assertEqual([u.issues[0].code for u in failed[:2]], ['callee', 'callee'])
        builtin_conflicts(b'@pier2(ARG)\nRETURN 0', package, erb=True)
        clash = lower(b'@Pier2(ARG)\nWAIT\n@pier2(ARG)\nRETURN 0', author=False, aliases={}, symbols=symbols)
        ambiguous = bind({'pier.erb': units + clash}, package=package)['pier.erb']
        self.assertEqual(ambiguous[1].issues[0].code, 'dynamic-coverage')

        for prefix in ('COM', 'COM_ABLE', 'ABLUP'):
            raw = (f'@Required\nCALLFORM {prefix}{{ARG}}(1)\n@Optional\nTRYCALLFORM {prefix}{{ARG}}(1)\n'
                   f'TRYCALLFORM Absent{{ARG}}(1)\n@{prefix}1(ARG)\nWAIT').encode()
            package = PackageNames()
            builtin_conflicts(raw, package, erb=True)
            units = lower(raw, author=False, aliases={}, symbols=Symbols(native=True))
            required, optional, target = bind({'system.erb': units}, package=package)['system.erb']
            self.assertEqual(required.issues[0].code, 'dispatch', prefix)
            self.assertFalse(optional.issues or target.issues, prefix)

    def test_debug_array_references_are_direct_and_required(self):
        caller = (b'@Entry\nCALL Panel\n@Panel\n#DIMS Keys, 3\n#DIMS Captions, 3\n#DIM Scores, 3\n#DIM PosCell\n'
                  b'SELECTCASE ARGS\nCASE "left"\n;#; CALLF ShowPair7(Keys, Captions, Scores, PosCell)\n'
                  b'CASE "right"\n;#; CALLF ShowPair7(Keys, Captions, Scores, PosCell)\nENDSELECT\n')
        method = (b'@ShowPair7(Tags, Words, Counts, CursorCell)\n#FUNCTIONS\n#DIMS REF Tags\n#DIMS REF Words\n'
                  b'#DIM REF Counts\n#DIM REF CursorCell\n#DIM ScanPos\nDEBUGPRINTFORM %Tags:CursorCell%\n'
                  b'DEBUGPRINTFORML {CursorCell}\nDEBUGPRINTFORM\nFOR ScanPos, 1, 3\n'
                  b'SIF !STRLENS(Tags:ScanPos)\nBREAK\nDEBUGPRINTFORM %Words:ScanPos%\nNEXT\nDEBUGPRINTFORML')
        package = PackageNames()
        package.builtins = BUILTINS - builtin_conflicts(caller + method, package, erb=True)
        symbols = Symbols(native=True, methods=package.methods(set()), text_methods=frozenset(package.strings),
                          builtins=package.builtins)

        def parse(raw):
            return lower(raw, author=False, aliases={}, symbols=symbols)

        units = parse(caller + method)
        self.assertFalse([u.issues for u in units if u.issues])
        linked = bind({'panel.erb': units}, package=package)
        draft = Build((), Profile.native_rules(), linked, 0, symbols).draft('panel.erb')
        self.assertIn('场景 ShowPair7(Tags, Words, Counts, CursorCell)\n字符串方法\n私有字符串 REF Tags\n', draft)
        self.assertIn('私有 REF CursorCell\n', draft)
        self.assertEqual(draft.count('执行方法 showpair7('), 2)
        self.assertEqual([line.rstrip() for line in draft.splitlines() if line.rstrip() in ('调试插值', '调试插值行')],
                         ['调试插值', '调试插值行'])
        self.assertTrue(all(p.default is None for p in linked['panel.erb'][2].params))

        # Every argument is checked, even the unused third reference. No TOSTR or default insertion.
        for old, new in ((b'Keys, Captions', b'Scores, Captions'), (b'Keys, Captions', b'Keys:1, Captions'),
                         (b'Scores, PosCell', b', PosCell'), (b'Scores, PosCell', b'Scores + 1, PosCell'),
                         (b'Scores, PosCell', b'Scores'), (b'#DIMS Keys, 3', b'#DIMS CONST Keys = "x"'),
                         (b'#DIM PosCell', b'#DIM CONST PosCell = 2'),
                         (b';#; CALLF ShowPair7', b'CALLFORMF ShowPair{ARG}'),
                         (b';#; CALLF ShowPair7', b'PRINTS ShowPair7')):
            changed = parse(caller.replace(old, new))
            self.assertFalse(changed[1].issues, new)
            bad = bind({'panel.erb': changed + units[2:]}, package=package)['panel.erb']
            self.assertEqual(bad[0].issues[0].code, 'callee', new)
            self.assertIn(bad[1].issues[0].code, ('ref-argument', 'dispatch'), new)
        broken = parse(method + b'\nUNKNOWN')
        failed = bind({'panel.erb': units[:2] + broken}, package=package)['panel.erb']
        self.assertEqual([u.issues[0].via for u in failed[:2]], [('panel.erb', 1), ('panel.erb', 2)])

    def test_native_case_constant_arithmetic(self):
        from tools.n01.compiler import Inclusive

        def parse(case):
            raw = f'@entry\nSELECTCASE ARG\nCASE {case}\nRETURN 1\nENDSELECT'.encode()
            return lower(raw, author=False, aliases={}, symbols=Symbols(native=True))[0]

        for case, expected in (('1 + 2 * (3 + 4)', 15), ('10 - 3 * 2', 4),
                               ('3 + 4 TO 2 * 5', Inclusive(7, 10))):
            unit = parse(case)
            self.assertFalse(unit.issues, case)
            self.assertEqual(unit.ops[1].value, (expected,), case)
        for case in ('9223372036854775807 + 1', '3037000500 * 3037000500',
                     'ARG + 1'):
            unit = parse(case)
            self.assertFalse(unit.ops)
            self.assertEqual(unit.issues[0].code, 'case-value', case)

    def test_native_repeat_bound_normalization(self):
        def parse(bounds, **options):
            raw = '@Entry\n' + ''.join(f'REPEAT {bound}\nWAIT\nREND\n' for bound in bounds)
            return lower(raw.encode(), author=False, aliases={},
                         symbols=Symbols(builtins=BUILTINS, **options))[0]

        unit = parse(('ARG', 'LOCAL', 'MAX(2, 9, 3)', 'MIN(7, 4)', 'ARG:2'), native=True)
        self.assertFalse(unit.issues)
        loops = [op.value for op in unit.ops if op.kind == 'repeat']
        self.assertEqual([loop.limit for loop in loops],
                         [Slot('ARG', (0,)), Slot('LOCAL', (0,)), 9, 4, Slot('ARG', (2,))])
        self.assertTrue(all(loop.counter == Slot('COUNT', (0,)) for loop in loops))
        for bound, options in (('MAX(ARG, 3)', {}), ('MAX(1, 0)', {}), ('MIN(2, -1)', {}),
                               ('ARG:LOCAL', {}), ('LOCAL', {'headers_known': False}),
                               ('MAX(2, 3)', {'reserved': {'COUNT'}})):
            bad = parse((bound,), native=True, **options)
            self.assertTrue(bad.issues, bound)
            self.assertFalse(bad.ops, bound)
        self.assertTrue(parse(('ARG',), native=False).issues)

    def test_native_for_text_extent(self):
        def parse(raw, macros=frozenset()):
            symbols = Symbols(native=True, builtins=BUILTINS, macro_names=set(macros))
            return lower(raw, author=False, aliases={}, symbols=symbols)[0]

        raw = (b'@Entry\n#DIM LINENUM\n#DIMS AA,50\n#DIMS SPOTNAME,100\n'
               b'FOR LINENUM,0,VARSIZE("AA")\nNEXT\n'
               b'FOR LINENUM,0,VARSIZE("SPOTNAME")\nNEXT\n'
               b'FOR LINENUM,3,VARSIZE("AA", 0),2\nNEXT')
        unit = parse(raw)
        self.assertFalse(unit.issues)
        counter = Slot('LINENUM', (0,))
        self.assertEqual([op.value for op in unit.ops if op.kind == 'for'],
                         [(counter, 0, 50, 1), (counter, 0, 100, 1), (counter, 3, 50, 2)])
        at = unit.ops[0].at
        self.assertEqual(raw[at.start:at.stop], b'FOR LINENUM,0,VARSIZE("AA")')
        for bad in (raw.replace(b'#DIMS AA', b'#DIMS DYNAMIC AA'),
                    raw.replace(b'"AA", 0', b'"AA", 1'), raw.replace(b'"AA"', b'"aa"'),
                    raw.replace(b'VARSIZE("AA")', b'VARSIZE("AA") + 1'),
                    b'@Entry\n#DIMS AA,50\nRETURN VARSIZE("AA")'):
            self.assertTrue(parse(bad).issues, bad)
        self.assertTrue(parse(raw, {'AA'}).issues)

    def test_native_varset_short_range(self):
        def parse(body, **options):
            symbols = Symbols(native=True, macro_names=set(), **options)
            return lower(b'@Entry\n' + body, author=False, aliases={}, symbols=symbols)[0]

        line = b'VARSET TFLAG, 0, 951,958'
        unit = parse(line + b'\nVARSET FLAG, 7, 4, 2\nVARSET LOCAL, 9, 0, 1\nVARSET TFLAG, 0')
        self.assertFalse(unit.issues)
        self.assertEqual([op.kind for op in unit.ops], ['store'] * 10 + ['fill'])
        self.assertEqual([(op.value.dest, op.value.value) for op in unit.ops[:-1]],
                         [(Slot('TFLAG', (i,)), 0) for i in range(951, 958)] +
                         [(Slot('FLAG', (2,)), 7), (Slot('FLAG', (3,)), 7), (Slot('LOCAL', (0,)), 9)])
        self.assertEqual([tuple(op.at) for op in unit.ops[:7]], [(2, 7, 7 + len(line))] * 7)
        for body in (b'VARSET FLAG, 1, 3, 3', b'VARSET FLAG, 1, 17, 0',
                     b'#LOCALSIZE 3\nVARSET LOCAL, 0, 4, 2', b'VARSET TFLAG, ARG, 0, 1',
                     b'VARSET LOCAL, 1, ARG, 3', b'SIF ARG\n' + line):
            bad = parse(body)
            self.assertEqual(bad.issues[0].code, 'fill-range', body)
            self.assertFalse(bad.ops, body)
        self.assertEqual(parse(line, reserved={'TFLAG'}).issues[0].code, 'fill-range')

    def test_native_local_list_store(self):
        def parse(body):
            raw = b'@Entry\n' + body
            symbols = Symbols(native=True, macro_names=set())
            return lower(raw, author=False, aliases={}, symbols=symbols)[0]

        for line, start, expected in ((b'LOCAL = 5, 6, 7, 14, 111', 0, [5, 6, 7, 14, 111]),
                                      (b'LOCAL:2 = 8, 9', 2, [8, 9])):
            unit = parse(line)
            self.assertFalse(unit.issues)
            self.assertEqual([op.value.value for op in unit.ops], expected)
            for i, op in enumerate(unit.ops, start):
                self.assertEqual(op.kind, 'store')
                self.assertEqual(op.value.dest, Slot('LOCAL', (i,)))
                self.assertEqual(tuple(op.at), (2, 7, 7 + len(line)))

        for body in (b'#LOCALSIZE 3\nLOCAL:2 = 8, 9', b'LOCAL = 1, ARG',
                     b'LOCAL:ARG = 1, 2', b'SIF ARG\nLOCAL = 1, 2',
                     b'[IF_DEBUG]\nLOCAL = 1, 2\n[ENDIF]', b'{\nLOCAL = 1, 2\n}'):
            bad = parse(body)
            self.assertTrue(bad.issues, body)
            self.assertFalse(bad.ops, body)

    def test_native_substring_commands(self):
        from tools.n01.terms import Builtin, Literal, TextStore

        def parse(body, *, builtins=BUILTINS, **options):
            symbols = Symbols(native=True, builtins=builtins, **options)
            return lower(b'@Entry\n' + body, author=False, aliases={}, symbols=symbols)[0]

        unit = parse(b'#DIMS AA, 4\n#DIM LINENUM\n#DIM X_POINT\nSUBSTRINGU AA:LINENUM, X_POINT, 1\n'
                     b'SUBSTRING "a,b"\nSUBSTRINGU RESULTS, 2')
        self.assertFalse(unit.issues)
        dest = Slot('RESULTS', (0,))
        self.assertEqual([op.kind for op in unit.ops], ['string-store'] * 3)
        self.assertEqual(unit.ops[0].value.dest, dest)
        self.assertEqual(unit.ops[0].value.value.name, 'SUBSTRINGU')
        text, start, count = unit.ops[0].value.value.args
        self.assertEqual(text.bank, 'AA')
        self.assertEqual((start, count), (Slot('X_POINT', (0,)), 1))
        self.assertEqual(unit.ops[1].value, TextStore(dest, Builtin('SUBSTRING', (Literal('a,b'),))))
        self.assertEqual(unit.ops[2].value, TextStore(dest, Builtin('SUBSTRINGU', (dest, 2))))
        for body in (b'SUBSTRING 1', b'SUBSTRINGU ARGS, "x"', b'SUBSTRING ARGS, 0, 1, 2'):
            bad = parse(body)
            self.assertTrue(bad.issues, body)
            self.assertFalse(bad.ops)
        for options in ({'methods': {'substringu'}}, {'reserved': {'RESULTS'}},
                        {'headers_known': False}, {'builtins': frozenset()}):
            bad = parse(b'SUBSTRINGU ARGS', **options)
            self.assertEqual(bad.issues[0].code, 'builtin-shadow', options)
            self.assertFalse(bad.ops)

    def test_native_color_vectors(self):
        def parse(decl):
            return lower(b'@Entry\n' + decl + b'\nWAIT', author=False, aliases={},
                         symbols=Symbols(native=True, macro_names=set()))[0]

        colors = b'{\n#DIM CONST ANIMATIONCOLORS =\n0x555555,\n0X777777\n}'
        blood = b'#DIM CONST BLOODPONDCOLORSR = 0x660000, 0x990000'
        version = b'{\n#DIM CONST CURVER =\n1,\n23, 4\n}'
        unit = parse(b'\n'.join((colors, blood, version)))
        self.assertFalse(unit.issues)
        self.assertEqual([(d.size, d.initial) for d in unit.private],
                         [(2, (0x555555, 0x777777)), (2, (0x660000, 0x990000)), (3, (1, 23, 4))])
        self.assertEqual([d.at.line for d in unit.private], [2, 7, 8])
        explicit = parse(colors.replace(b' =', b', 2 ='))
        self.assertFalse(explicit.issues)
        self.assertEqual(explicit.private[0].initial, unit.private[0].initial)
        for bad in (colors.replace(b' =', b', 3 ='), blood.replace(b'0x660000', b'0x8000000000000000'),
                    blood.replace(b'0x660000', b'0x12 + 1'), colors.replace(b'0X777777', b'WAIT'),
                    colors.replace(b'0X777777', b'{\n0X777777\n}')):
            self.assertTrue(parse(bad).issues, bad)

    def test_joined_const_vectors(self):
        def parse(raw):
            return lower(raw, author=False, aliases={}, symbols=Symbols(native=True))[0]

        labels = b'{\n#DIMS CONST DISP_MEMO , 2 =\n "a,b",\n "c"\n}'
        ids = b'{\n#DIM CONST MEMO_ID , 2 =\n 7,\n 9\n}'
        raw = b'@Entry\n' + labels + b'\n' + ids + b'\nWAIT'
        unit = parse(raw)
        self.assertFalse(unit.issues)
        self.assertEqual([d.initial for d in unit.private], [('a,b', 'c'), (7, 9)])
        for decl, block, number in zip(unit.private, (labels, ids), (2, 7)):
            self.assertTrue(decl.const)
            self.assertEqual(decl.at.line, number)
            self.assertEqual(raw[decl.at.start:decl.at.stop], block)
        self.assertEqual(unit.ops[0].at.line, 12)
        for block, code in ((ids.replace(b' 9', b' 9, 11'), 'private-size'),
                            (labels.replace(b' 2 =', b' 3 ='), 'private-text-size'),
                            (ids.replace(b' 9', b' WAIT'), 'unsupported-join'),
                            (labels.replace(b'a,b', b'a,\nb'), 'unsupported-join')):
            bad = parse(b'@Entry\n' + block + b'\nWAIT')
            self.assertEqual(bad.issues[0].code, code, block)
            self.assertFalse(bad.ops)

    def test_native_twait_header_constant(self):
        from tools.n01.symbols import Definition

        def parse(source, ms=123):
            symbols = Symbols(native=True, constants={'WAIT_MS': Definition('wait.erh', 1, ms)})
            return lower(source.encode(), author=False, aliases={}, symbols=symbols)[0]

        valid = parse('@entry\nTWAIT WAIT_MS, 1')
        self.assertFalse(valid.issues)
        self.assertEqual(valid.ops[0].value, (123, 1))
        for source, ms in (('@entry\nTWAIT WAIT_MS, 0', 2147483648),
                           ('@entry\nTWAIT WAIT_MS, 0', -1),
                           ('@entry\nTWAIT WAIT_MS + 1, 0', 123),
                           ('@entry\nTWAIT -1, 0', 123),
                           ('@entry\nTWAIT ARG, 0', 123),
                           ('@entry\nTWAIT WAIT_MS, 2', 123),
                           ('@entry\n#DIM CONST WAIT_MS = 123\nTWAIT WAIT_MS, 1', 123)):
            unit = parse(source, ms)
            self.assertEqual(unit.issues[0].code, 'timed-wait', source)

    def test_integer_constant_and_live_case_bound_draft(self):
        raw = (b'@Chorus\n#DIM CONST CUE_LIMIT = 8\nSELECTCASE ARG\n'
               b'CASE IS >= CUE_LIMIT + LOCAL:1\nRETURN 1\nENDSELECT')
        symbols = Symbols(native=True)
        units = lower(raw, author=False, aliases={}, symbols=symbols)
        self.assertFalse(units[0].issues)
        draft = Build((), Profile.native_rules(), {'cue.erb': units}, 0, symbols).draft('cue.erb')
        self.assertIn('私有 CONST CUE_LIMIT, 1 = 8\n', draft)
        self.assertIn('取值 IS >= (CUE_LIMIT:0 + LOCAL:1)\n', draft)

    def test_suffix_dispatch_requires_all_entries_and_rebuilds_on_cache_hits(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from tools.n01.batch import Session

        # The two sites share a template but not an argument list or prefix domain.
        script = (b'@SYSTEM_TITLE\nCALL Register("_7")\nCALLF WrapTone()\n'
                  b'@Register(ARGS)\nTRYCCALLFORM Open%ARGS%Now\nCALLF RelayTone(, "gate", ARGS)\n'
                  b'CATCH\nRETURN 0\nENDCATCH\n@Open_7Now\nRETURN 1\n'
                  b'@WrapTone\n#FUNCTION\nCALLF RelayTone(1, "mapped", MapStem("seed"), "end")\nRETURNF 1\n'
                  b'@MapStem(ARGS)\n#FUNCTIONS\nSELECTCASE ARGS\nCASE "seed"\nRETURNF "Oak"\nENDSELECT\nTHROW absent\n'
                  b'@RelayTone(ARG, ArmTag, StemKey, ExtraTag)\n#FUNCTION\n#DIMS ArmTag\n#DIMS StemKey\n#DIMS ExtraTag\n'
                  b'SELECTCASE ArmTag\nCASE "gate"\nCALLFORMF %StemKey%Tone(ARG, ArmTag)\n'
                  b'CASE "mapped"\nCALLFORMF %StemKey%Tone(ARG, ArmTag, ExtraTag)\nENDSELECT\nRETURNF 0\n'
                  b'@_7Tone(ARG, ARGS)\n#FUNCTION\nRETURNF 0\n@OakTone(ARG, ARGS, ARGS:1)\n#FUNCTION\nRETURNF 1\n'
                  b'@BadTone(ARGS)\n#FUNCTION\nRETURNF 0\n')
        with TemporaryDirectory() as directory:
            root, session = Path(directory), Session()
            main, peer = root / 'music.erb', root / 'peer.erb'
            main.write_bytes(script)
            peer.write_bytes(b'@Peer\nCALLF RelayTone(1, "mapped", "Oak", "x")')

            def build():
                return session.build(root, Profile.native_rules())

            first = build()
            relay = first.files[main.name][5]
            self.assertFalse(relay.issues)
            self.assertEqual([len(o.value.args) for o in relay.ops if o.kind == 'call-form-method'], [2, 3])
            self.assertIn('插值执行方法 %StemKey:0%Tone', first.draft(main.name))
            # The old callers are still cached. Rejected source must not hide
            # either kind of entry; a concrete back edge cannot seed its own proof.
            for extra in (b'UNKNOWN\nCALLF RelayTone(1, "mapped", "Bad", "x")',
                          b'{\nPRINTFORML row\n;{RelayTone(1, "mapped", "Bad", "x")}\n}',
                          b'UNKNOWN\nCALLFORMF %ARGS%Tone(1)',
                          b'CALLF RelayTone(1, "mapped", "Relay", "x")'):
                peer.write_bytes(b'@Peer\n' + extra)
                changed = build()
                self.assertGreater(changed.reused, 0)
                self.assertEqual(changed.files[main.name][5].issues[0].code, 'arity', extra)
            peer.write_bytes(b'@Peer\nWAIT')
            main.write_bytes(script.replace(b'RETURNF 1\n@BadTone', b'UNKNOWN\n@BadTone'))
            failed = build().files[main.name]
            self.assertEqual((failed[5].issues[0].code, failed[5].issues[0].via), ('callee', (main.name, 7)))

    def test_suffix_dispatch_projects_rejected_and_nested_calls(self):
        from tools.n01.domains import method_domains

        raw = (b'@Route(ARGS)\nTRYCCALLFORM Open%ARGS%Now\nCALLF RelayTap(, "gate", ARGS)\n'
               b'CATCH\nRETURN 0\nENDCATCH\n@OpenPineNow\nRETURN 1\n'
               b'@WrapTap\n#FUNCTION\nCALLF SinkPair(8, RelayTap(ARG, "draw", "Blue", "x"))\n'
               b'LOCAL = RelayTap(, "draw", ShadeKey(ARGS), ARGS)\nRETURNF LOCAL\n'
               b'@SinkPair(ARG, ARG:1)\n#FUNCTION\nRETURNF ARG\n'
               b'@ShadeKey(ARGS)\n#FUNCTIONS\nSELECTCASE ARGS\nCASE "sun"\nRETURNF "Amber"\nENDSELECT\nTHROW missing\n'
               b'@Refused\nUNKNOWN\nLOCAL = RelayTap(ARG, "draw", "Rose", ARGS)\n'
               b'@RelayTap(ARG, BranchKey, StemKey, ExtraKey)\n#FUNCTION\n#DIMS BranchKey\n#DIMS StemKey\n#DIMS ExtraKey\n'
               b'#DIM NestLevel\n#DIMS ScratchRows, 6\n#DIMS SummaryRow\nSELECTCASE BranchKey\n'
               b'CASE "gate"\nCALLFORMF %StemKey%Tap(ARG, BranchKey)\nCASE "draw"\nNestLevel += 1\n'
               b'ScratchRows:NestLevel = %StemKey%{NestLevel}:%BranchKey%\n'
               b'CALLFORMF %StemKey%Tap(ARG, ExtraKey, ScratchRows:NestLevel)\n'
               b'SummaryRow = %ScratchRows:NestLevel%\nScratchRows:NestLevel =\nNestLevel -= 1\n'
               b'RETURNF FinishRow(SummaryRow)\nENDSELECT\nRETURNF 0\n@FinishRow(ARGS)\n#FUNCTION\nRETURNF 1\n'
               b'@PineTap(ARG, ARGS)\n#FUNCTION\nRETURNF 0\n@BlueTap(ARG, ARGS, ARGS:1)\n#FUNCTION\nRETURNF 0\n'
               b'@AmberTap(ARG, ARGS, ARGS:1)\n#FUNCTION\nRETURNF 1\n@RoseTap(ARG, ARGS, ARGS:1)\n#FUNCTION\nUNKNOWN\n'
               b'@BadTap(ARGS)\n#FUNCTION\nRETURNF 0')
        package = PackageNames()
        builtin_conflicts(raw, package, erb=True)
        symbols = Symbols(native=True, methods=package.methods(set()), text_methods=frozenset(package.strings))

        def parse(data):
            return {'tap.erb': lower(data, author=False, aliases={}, symbols=symbols)}

        files, sources = parse(raw), {'tap.erb': raw}
        self.assertEqual(method_domains(files, sources, package), {
            ('relaytap', 2): {'PineTap'}, ('relaytap', 6): {'AmberTap', 'BlueTap', 'RoseTap'}})
        linked = bind(files, package=package, sources=sources)['tap.erb']
        self.assertEqual(linked[5].issues, files['tap.erb'][5].issues)
        self.assertEqual((linked[6].issues[0].code, linked[6].issues[0].via), ('callee', ('tap.erb', 11)))
        self.assertEqual(linked[2].issues[0].via, ('tap.erb', 6))
        for old, new in ((b'"Rose", ARGS', b'ARGS, ARGS'), (b'"Rose", ARGS', b'"Relay", ARGS'),
                         (b'NestLevel += 1', b'StemKey = Blue'), (b'NestLevel += 1', b'NestLevel += FinishRow(ARGS)'),
                         (b'8, RelayTap', b'RelayTap(1, "draw", "Blue", "x"), RelayTap')):
            changed = raw.replace(old, new)
            self.assertFalse(method_domains(parse(changed), {'tap.erb': changed}, package), new)

    def test_core67_certified_method_group_private_gate(self):
        from tools.n01.equivalence import certify_methods, method_candidates
        caller = b'@Narrow\nCALLFORMF Bud{ARG}(1)'
        def link(other):
            sources = {'a.erb': b'@Bud3(ARG)\n#FUNCTION\nRETURNF ARG', 'b.erb': other, 'call.erb': caller}
            package = PackageNames()
            for raw in sources.values():
                builtin_conflicts(raw, package, erb=True)
            symbols = Symbols(native=True, methods=package.methods(set()))
            grants = method_candidates(package, symbols, sources)
            symbols.methods |= frozenset(grants)
            files = {p: lower(raw, author=False, aliases={}, symbols=symbols) for p, raw in sources.items()}
            groups = certify_methods(grants, files, sources)
            self.assertEqual(sorted(groups), ['bud3'] if other == sources['a.erb'] else [])
            linked = bind(files, package=package, method_groups=groups)['call.erb']
            return linked[0]
        self.assertFalse(link(b'@Bud3(ARG)\n#FUNCTION\nRETURNF ARG').issues)
        for bad in (b'@Bud3(ARG)\n#FUNCTION\n#DIM Note\nRETURNF ARG',
                    b'@Bud3(ARG)\n#FUNCTION\nRETURNF ARG + 1',
                    b'@bud3(ARG)\n#FUNCTION\nRETURNF ARG'):
            self.assertEqual(link(bad).issues[0].code, 'dynamic-coverage', bad)

    def test_unresolved_call_equivalent_duplicate_targets(self):
        def link(targets):
            raw = b'@Entry\nCALL Leaf\n' + targets
            package = PackageNames()
            builtin_conflicts(raw, package, erb=True)
            symbols = Symbols(native=True, methods=package.methods(set()))
            units = lower(raw, author=False, aliases={}, symbols=symbols)
            builtin_conflicts(b'@Leaf\nWAIT', package, erb=True)
            return bind({'dup.erb': units}, package=package)['dup.erb']

        linked = link(b'@Leaf\nWAIT\n@Leaf\nWAIT')
        self.assertFalse(linked[0].issues)
        self.assertFalse(linked[1].issues or linked[2].issues)
        for target in (b'@Leaf\nWAIT\n@Leaf\nRETURN 0',
                       b'@Leaf\nWAIT\n@Leaf(ARG)\nWAIT',
                       b'@Leaf\nWAIT\n@Leaf\n#DIM Note\nWAIT',
                       b'@Leaf\nWAIT\n@leaf\nWAIT'):
            linked = link(target)
            self.assertEqual(linked[0].issues[0].code, 'unresolved-call', target)
