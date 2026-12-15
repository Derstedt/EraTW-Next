"""Original name-domain and method binding checks, without running the host."""
import unittest

from tools.n01.batch import Build, Profile, bind
from tools.n01.compiler import _form_method, lower
from tools.n01.dispatch import may_name
from tools.n01.symbols import BUILTINS, PackageNames, Symbols, builtin_conflicts
from tools.n01.terms import Format, Slot


class DispatchTests(unittest.TestCase):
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
