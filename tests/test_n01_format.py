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
        for bad in ('{DAY,ARG}', '{DAY,4097}', '{DAY+1,3}', '{BASE:ARGS:0}', '{MAXBASE:0:("")}'):
            with self.assertRaises((Invalid, Unsupported), msg=bad):
                formatted(bad, symbols)
        for bad in ('TideMark:ARG', 'TideMark:2', 'IS > TideMark', '0 TO TideMark'):
            with self.assertRaises((Invalid, Unsupported), msg=bad):
                case_values(bad, False, symbols)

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
