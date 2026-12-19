"""Original inputs only. These checks stop at the native pack boundary."""
import contextlib
from hashlib import sha256
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools.n01.batch import Profile, Session
from tools.n01.pack import compile_pack, main


class NativeReturnBitTests(unittest.TestCase):
    def test_ir35_header_and_restart_boundaries(self):
        from collections import Counter
        from tools.n01.compiler import lower
        from tools.n01.symbols import PackageNames, Symbols, builtin_conflicts

        raw = ('@TryAgain(ARG)\n#FUNCTION\nIF ARG\nARG -= 1\nRESTART\nELSE\n'
               '[IF_DEBUG]\n; note\n[ENDIF]\nENDIF\nRETURNF ARG\n'
               '@Start\n{\nCALL Show(\n@"%ARGS%")\n}\n@Leaf、East2(ARG)\nRETURN ARG\n@【森】\nWAIT')
        symbols = Symbols(native=True, methods={'tryagain'})

        def parse(text):
            return lower(text.encode(), symbols=symbols, author=False, aliases={})

        package = PackageNames()
        builtin_conflicts(raw.encode(), package, erb=True)
        method, caller, *rejected = parse(raw)
        self.assertEqual(Counter(u.name for u in (method, caller, *rejected)), package.labels)
        self.assertEqual([op.kind for op in caller.ops], ['call'])
        self.assertEqual(method.ops[2].kind, 'restart-method')
        self.assertEqual([u.issues[0].code for u in rejected], ['header', 'header'])
        for invalid in ('RESTART 1', 'REPEAT 1\nRESTART\nREND', 'RESTART\nGOTO End\n$End'):
            self.assertTrue(parse(raw.replace('RESTART', invalid))[0].issues)

    def test_native_direct_digit_columns(self):
        from tools.n01.compiler import lower
        from tools.n01.symbols import Symbols

        symbols = Symbols(native=True, macro_names=set())
        symbols.table('CSV/FLAG.csv', '5,２段\n6,2段\n7,0x10\n8,16'.encode(), strict=True)
        symbols.table('CSV/CFLAG.csv', '9,２段'.encode(), strict=True)

        def unit(body):
            result, = lower(('@SYSTEM_TITLE\n' + body).encode(), author=False, aliases={}, symbols=symbols)
            return result

        good = unit('FLAG:２段 = CFLAG:TARGET:２段\nFLAG:0x10 = FLAG:0B11\nFLAG:16 = 4\nPRINT FLAG:２段')
        self.assertFalse(good.issues)
        first, second, third, literal = (op.value for op in good.ops)
        self.assertEqual((first.dest.indices, first.value.indices), ((5,), ('TARGET', 9)))
        self.assertEqual((second.dest.indices, second.value.indices, third.dest.indices), ((16,), (3,), (16,)))
        self.assertEqual(literal, 'FLAG:２段')
        for bad in ('FLAG:2段 = 1', 'FLAG:２段外 = 1', 'FLAG:0b12 = 1', 'FLAG:0xF4240 = 1',
                    'CFLAG:２段:1 = 1', 'LOCAL = FLAG:"２段"', 'CALLFORM Step{FLAG:２段}'):
            self.assertTrue(unit(bad).issues, bad)
        for actor in (1000000, 2147483647, 'TARGET', 'MASTER'):
            pair = unit(f'CFLAG:{actor}:0x1 = CFLAG:{actor}:２段')
            self.assertFalse(pair.issues)
            store = pair.ops[0].value
            self.assertEqual((store.dest.indices, store.value.indices), ((actor, 1), (actor, 9)))
        for actor in ('2147483648', '9' * 5000):
            for column in ('0x1', '２段'):
                cell = f'CFLAG:{actor}:{column}'
                self.assertTrue(unit(f'LOCAL = {cell}').issues)
                self.assertTrue(unit(f'{cell} = 1').issues)
        symbols.reserved.add('２段')
        self.assertTrue(unit('FLAG:２段 = 1').issues)
        symbols.reserved.clear()
        symbols.table('CSV/FLAG.csv', '3,２段'.encode())
        self.assertTrue(unit('FLAG:２段 = 1').issues)

    def test_return_values_and_live_bits(self):
        from tools.n01.compiler import lower
        from tools.n01.pack import _encode
        from tools.n01.symbols import Symbols

        native = Symbols(native=True, builtins=frozenset({'GETBIT', 'MAX'}), methods=('pulse',))

        def unit(body, symbols=native, *, author=False):
            header = '场景 SYSTEM_TITLE' if author else '@SYSTEM_TITLE'
            result, = lower((header + '\n' + body).encode(), author=author, aliases={}, symbols=symbols)
            return result

        source = unit('GETBIT FLAG:1, ARG\nINVERTBIT LOCAL, 63, LOCAL, LOCAL\nRETURN RESULT, MAX(2, 3)')
        draft = unit('赋值 RESULT:0 = GETBIT(FLAG:1, ARG:0)\n翻位 LOCAL:0, 63, LOCAL:0, LOCAL:0\n返回 RESULT:0, MAX(2, 3)',
                     author=True)
        self.assertEqual([op.kind for op in source.ops], ['store', 'invertbit', 'return-values'])
        self.assertEqual([o[:2] for o in source.ops], [o[:2] for o in draft.ops])
        bits = _encode(source.ops[1].value, {}, 'live bits')['bits']
        self.assertEqual(bits, [63] + [dict(type='Slot', bank='LOCAL', indices=[0])] * 2)
        self.assertEqual(unit('RETURN MAX(1, 2)').ops[0].kind, 'return')
        self.assertEqual(unit('RETURN').ops[0][:2], ('return', 0))
        self.assertEqual(len(unit('RETURN ' + ','.join(['1'] * 256)).ops[0].value), 256)
        for bad in ('RETURN 1,,2', 'RETURN 1,2,', 'RETURN 1, ARGS', 'RETURN 1, Pulse()',
                    'RETURN ' + ','.join(['1'] * 257), 'GETBIT 1', 'GETBIT 1, 2, 3', 'GETBIT 1, 64',
                    'SETBIT ARG, 64', 'CLEARBIT ARG, -1', 'SETBIT ARG, ARGS', 'SETBIT ARG, FLAG:(Pulse())'):
            self.assertTrue(unit(bad).issues, bad)
        for bad in ('RETURN 1,2', 'INVERTBIT LOCAL, ARG', 'GETBIT 1, 0'):
            self.assertTrue(unit(bad, Symbols()).issues, bad)
        self.assertTrue(unit('GETBIT 1, 0', Symbols(native=True)).issues)
        method, = lower(b'@Pulse\n#FUNCTION\nRETURN 1, 2', author=False, aliases={}, symbols=native)
        self.assertIn('unsafe-method', {issue.code for issue in method.issues})
        self.assertTrue(unit('RETURN ,1').issues)


class NativePackTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_ir48_scalar_origins_and_callf_syntax(self):
        profile = Profile.native_rules()
        entry = self.root / 'entry.erb'
        entry.write_bytes(b'@SYSTEM_TITLE\nCALLF Prism\nCALLF Prism,9,\nRETURN Prism()')
        block = b'@Prism(ShadeKey=4)\n#FUNCTION\n#DIM ShadeKey\nRETURNF ShadeKey\n'
        copies = (self.root / 'left.erb', self.root / 'right.erb')
        for path in copies:
            path.write_bytes(block)
        caller, method = json.loads(compile_pack(self.root, profile=profile))['units']
        self.assertEqual([op['value']['args'] for op in caller['ops']], [[4], [9], [4]])
        self.assertEqual([o['source'] for o in method['origins']], [2])
        self.assertEqual(method['private'][0]['type'], 'Private')
        entry.write_bytes(b'@SYSTEM_TITLE\nCALLF Prism,2)\nRETURN 0')
        with self.assertRaises(ValueError):
            compile_pack(self.root, profile=profile)
        entry.write_bytes(b'@SYSTEM_TITLE\nRETURN Prism(1)')
        for path in copies:
            path.write_bytes(b'@Prism(ARG)\n#FUNCTION\nRETURNF SUMARRAY(ARG)\n')
        with self.assertRaises(ValueError):
            compile_pack(self.root, profile=profile)

    def test_ir48_instruction_method_and_callf_omissions(self):
        profile = Profile.native_rules()
        entry = self.root / 'prism.erb'
        script = (b'@SYSTEM_TITLE\nCALLF BAR,7,,9,\nCALLF BAR,7,,,\nRETURN BAR()\n'
                  b'@BAR(ARG=1,ARG:1=2,ARG:2=3)\n#FUNCTION\nRETURNF ARG + ARG:1 + ARG:2')
        entry.write_bytes(script)
        caller, bar = json.loads(compile_pack(self.root, profile=profile))['units']
        self.assertEqual(bar['name'], 'BAR')
        self.assertEqual([(op['value']['target'], op['value']['args']) for op in caller['ops']],
                         [(1, [7, 2, 9]), (1, [7, 2, 3]), (1, [1, 2, 3])])
        Session().build(self.root, profile, native=True).draft(entry.name)
        for bad in (script.replace(b'7,,,', b'7,,,,'), script.replace(b'BAR()', b'bar()'),
                    script + b'\n@BAR\n#FUNCTION\nRETURNF 0'):
            entry.write_bytes(bad)
            with self.assertRaises(ValueError):
                compile_pack(self.root, profile=profile)

    def test_n0145_method_origins_and_recursive_binding(self):
        profile, session = Profile.native_rules(), Session()
        src, draft = self.root / 'src', self.root / 'draft'
        src.mkdir()
        draft.mkdir()
        (src / 'entry.erb').write_bytes(b'@SYSTEM_TITLE\nCALLFORMF Chord{ARG}(1,"x")\n'
                                        b'RETURN Chord7(Chord7(1,"lead"),"next")\n')
        block = (b'@Chord7(ARG, VoiceKey, NoteKey)\n#FUNCTION\n#LOCALSIZE 1\n#LOCALSSIZE 1\n'
                 b'#DIMS VoiceKey\n#DIMS NoteKey\nSIF ARG\nRETURNF Chord7(ARG-1,VoiceKey,NoteKey)\n'
                 b'RETURNF ScaleTone(RAND:5)\n')
        (src / 'left.erb').write_bytes(block)
        (src / 'right.erb').write_bytes(b'; second\n' + block)
        leaf = src / 'scale.erb'
        leaf.write_bytes(b'@ScaleTone(ARG)\n#FUNCTION\nRETURNF ARG')
        build = session.build(src, profile)
        self.assertEqual(len(build.method_groups['chord7']), 2)
        for source in build.manifest:
            (draft / Path(source.path).with_suffix('.story')).write_bytes(build.draft(source.path).encode())
        for root in (src, draft):
            packet = json.loads(compile_pack(root, drafts=root == draft, profile=profile))
            entry, chord, scale = packet['units']
            origin, = chord['origins']
            self.assertEqual((chord['source'], origin['source']), (1, 2))
            self.assertEqual((origin['header'][0], origin['method'][0]), (2, 3) if root == src else (1, 4))
            self.assertEqual([at[0] for at in origin['private']], [6, 7] if root == src else [5, 6])
            self.assertEqual(len(origin['ops']), len(chord['ops']))
            outer = entry['ops'][1]['value']
            self.assertEqual([outer['target'], outer['args'][0]['target'], chord['ops'][1]['value']['target']], [1]*3)
            self.assertEqual((len(outer['args']), len(entry['ops'][0]['value']['args'])), (3, 2))
            self.assertEqual(json.dumps(packet).count('"Draw"'), 1)
        leaf.write_bytes(b'@ScaleTone(ARG)\n#FUNCTION\nUNKNOWN')
        failed = session.build(src, profile)
        self.assertEqual(failed.reused, 3)
        for path in ('entry.erb', 'left.erb', 'right.erb'):
            self.assertEqual(failed.files[path][0].issues[0].code, 'callee')

    def test_n0145_whole_group_and_effective_view(self):
        from tools.n01.equivalence import equal_ir
        from tools.n01.terms import SharedTextSlot, Slot

        profile, session = Profile.native_rules(), Session()
        a, b = self.root / 'a.erb', self.root / 'b.erb'
        entry = self.root / 'entry.erb'
        entry.write_bytes(b'@SYSTEM_TITLE\nRETURN EchoRank(2)')
        body = b'@EchoRank(ARG)\n#FUNCTION\nRETURNF ARG + 7\n'
        a.write_bytes(body)
        b.write_bytes(body)
        self.assertFalse(equal_ir(Slot('Note', (0,)), SharedTextSlot('Note', (0,))))
        with self.assertRaises(ValueError):
            compile_pack(self.root)
        self.assertTrue(session.build(self.root, profile).method_groups)
        for other in (body + b'; changed bytes', body.replace(b'7', b'8'), body.lower(),
                      body.replace(b'\n', b'\r\n'), body + body):
            b.write_bytes(other)
            denied = session.build(self.root, profile)
            self.assertFalse(denied.method_groups)
            self.assertTrue(denied.files[entry.name][0].issues)
        for extra in (b'#DIM Hidden', b'#DIMS Unbound', b'#LOCALSIZE 2', b'UNKNOWN', b'LOCAL = ARG'):
            rejected = body.replace(b'RETURNF', extra + b'\nRETURNF')
            a.write_bytes(rejected)
            b.write_bytes(rejected)
            self.assertFalse(session.build(self.root, profile).method_groups, extra)
        a.write_bytes(body)
        b.write_bytes(body)
        for path, number in (('west.erb', 1), ('east.erb', 2)):
            (self.root / path).write_bytes(f'@ChooseTint\n#FUNCTION\nRETURNF {number}'.encode())
        for selected, number in (('west.erb', 1), ('east.erb', 2)):
            packet = json.loads(compile_pack(self.root, profile=profile, method_source=selected))
            units = {u['name']: u for u in packet['units']}
            self.assertEqual(len(units['EchoRank']['origins']), 1)
            self.assertEqual(units['ChooseTint']['ops'][0]['value'], number)
            self.assertFalse(units['ChooseTint']['origins'])

    def test_n0143_gate_prefixes(self):
        from tools.n01.compiler import lower
        from tools.n01.gates import gate_prefixes, gate_targets
        from tools.n01.symbols import PackageNames, Symbols, builtin_conflicts

        script = ('@Entry(ARGS)\nTRYCCALLFORM Open%ARGS%Gate\nCALLF Relay(ARGS)\nCATCH\nRETURN 0\nENDCATCH\n'
                  '@Relay(ARGS)\n#FUNCTION\nRETURNF 0\n@Open海Gate\nRETURN 1\n@OPEN川GATE\nRETURN 2')

        def prove(text, suffix=None):
            package = PackageNames()
            builtin_conflicts(text.encode(), package, erb=True)
            units = {u.name: u for u in lower(text.encode(), author=False, aliases={},
                                              symbols=Symbols(native=True, methods=('relay',)))}
            caller = units['entry']
            index = next(i for i, op in enumerate(caller.ops) if op.kind == 'call-method')
            args = caller, index, caller.params[0].dest, units, package
            return gate_prefixes(*args) if suffix is None else gate_targets(*args, suffix)

        self.assertEqual(prove(script), frozenset({'海', '川'}))
        for bad in (script + '\n@Open海Gate\nRETURN 3', script + '\n@OpenBlueGate\nRETURN 3',
                    script.replace('RETURN 2', 'CALL Entry, "new"'), script.replace('\nCALLF ', '\nARGS = new\nCALLF '),
                    script.replace('CALLF Relay(ARGS)\nCATCH', 'CATCH\nCALLF Relay(ARGS)')):
            self.assertIsNone(prove(bad))

        # An ordinal hit is not a proof of the original argument spelling.
        # Include the dotless-I alternative even though its body cannot bind.
        paired = (script + '\n@OpenIGate\n@IEnd(ARG)\nRETURN 0\n@ıEnd(ARGS)\nUNKNOWN'
                  '\n@海End\nRETURN 1\n@川End\nRETURN 2\n@OtherEnd\nRETURN 3')
        self.assertIsNone(prove(paired))
        self.assertEqual(prove(paired, 'End'), frozenset({'IEnd', 'ıEnd', '海End', '川End'}))
        for bad in (paired.replace('@IEnd', '@iEnd'), paired.replace('@IEnd', '@Iend'),
                    paired + '\n@IEnd\nRETURN 1', paired + '\n@OpenIGate\nRETURN 0',
                    paired.replace('@OpenIGate', '@OpenIGate\nFLAG:1 = 1'),
                    paired.replace('@OpenIGate', '@OpenIGate\nCALL OtherEnd')):
            self.assertIsNone(prove(bad, 'End'))

    def test_static_try_first_integer_form(self):
        from tools.n01.pack import _pack

        profile = Profile.native_rules()
        entry = self.root / 'quay.erb'
        line = b'TRYCALL QuayBell,@"n={LOCAL:1,3,LEFT}/{DAY,4,RIGHT}",LOCAL:1'
        head = b'@SYSTEM_TITLE\n#LOCALSIZE 2\n' + line + b'\nRETURN 0\n'
        body = b'@QuayBell(ARGS,ARG)\nRETURN 0'
        entry.write_bytes(head + body)
        build = Session().build(self.root, profile, native=True)
        units = json.loads(_pack(build))['units']
        op = units[0]['ops'][0]
        self.assertEqual((op['kind'], op['exact_target'], op['value']['target']), ('trycall', 'QuayBell', 1))
        self.assertEqual(head[slice(*op['at'][1:])], line)
        first, second = op['value']['args']
        self.assertEqual(first['type'], 'Format')
        self.assertEqual(second, dict(type='Slot', bank='LOCAL', indices=[1]))
        self.assertEqual([(p['type'], p['value']['bank'], p['width'], p['align']) for p in first['fragments'][1::2]],
                         [('PaddedInteger', 'LOCAL', 3, 'LEFT'), ('PaddedInteger', 'DAY', 4, 'RIGHT')])
        self.assertIn(r'尝试调用 quaybell(@"n\={LOCAL:1,3,LEFT}\/{DAY:0,4,RIGHT}", LOCAL:1)', build.draft(entry.name))
        # No target ID exists for a miss. Never emit the argument as a standalone evaluation.
        entry.write_bytes(head)
        with self.assertRaisesRegex(ValueError, 'unresolved-call'):
            compile_pack(self.root, profile=profile)
        for before, after in ((b'QuayBell,', b'quaybell,'), (b'TRYCALL', b'TRYJUMP'),
                              (b'TRYCALL', b'TRYCALLFORM'), (b'ARGS,ARG', b'ARG:1,ARG'),
                              (b'LOCAL:1,3', b'LOCAL:(QuayRead()),3'), (b'",LOCAL:1', b'",QuayRead()'),
                              (b'DAY,4,RIGHT', b'ITEMPRICE:1'), (b'DAY,4', b'DAY,4097')):
            entry.write_bytes((head + body).replace(before, after) + b'\n@QuayRead\n#FUNCTION\nRETURNF 1')
            with self.assertRaises(ValueError, msg=after):
                compile_pack(self.root, profile=profile)

    def test_first_call_integer_and_price_form(self):
        from tools.n01.pack import _pack

        profile = Profile.native_rules()
        entry = self.root / 'cost.erb'
        tables = self.root / 'CSV'
        tables.mkdir()
        (tables / 'VariableSize.CSV').write_bytes(b'ITEMPRICE,120\n')
        raw = (b'@SYSTEM_TITLE\nCALL ShowCost,@"n={LOCAL,3,LEFT} {DAY,4,RIGHT}",1\n'
               b'CALL ShowCost,@"price {ITEMPRICE:119}",2\n'
               b'CALL ShowCost,@"{ITEMPRICE:(LOCAL:1)}\\@FLAG:1?yes#no\\@",3\n'
               b'@ShowCost(ARGS,ARG)\nRETURN 0')
        entry.write_bytes(raw)
        build = Session().build(self.root, profile, native=True)
        ops = json.loads(_pack(build))['units'][0]['ops']
        for i, op in enumerate(ops, 1):
            line, begin, end = op['at']
            self.assertEqual((line, raw[begin:end]), (i + 1, raw.splitlines()[i]))
            first, last = op['value']['args']
            self.assertEqual((op['kind'], first['type'], last), ('call', 'Format', i))
        pad, fixed, live = [op['value']['args'][0]['fragments'] for op in ops]
        self.assertEqual([(p['type'], p['value']['bank'], p['width'], p['align']) for p in pad[1::2]],
                         [('PaddedInteger', 'LOCAL', 3, 'LEFT'), ('PaddedInteger', 'DAY', 4, 'RIGHT')])
        self.assertEqual(fixed, ['price ', dict(type='Slot', bank='ITEMPRICE', indices=[119])])
        self.assertEqual(live[0]['indices'], [dict(type='Index', value=dict(type='Slot', bank='LOCAL', indices=[1]))])
        self.assertEqual(live[1]['type'], 'ConditionalText')
        self.assertIn('@"price {ITEMPRICE:119}"', build.draft(entry.name))
        for bad in (b'ITEMPRICE:1,1', b'@"{ITEMPRICE:120}",1', b'@"{ITEMPRICE:(LOCAL:1000)}",1',
                    b'@"{ITEMPRICE:1,3}",1', b'@"{LOCAL,4097}",1', b'@"{LOCAL,2}" + "x",1',
                    b'@"{LOCAL:(InkRead()),2}",1', b'"ok",@"{DAY,2}"'):
            entry.write_bytes(b'@SYSTEM_TITLE\nCALL ShowCost,' + bad + b'\n@ShowCost(ARGS,ARGS:1)\nRETURN 0\n'
                              b'@InkRead\n#FUNCTION\nRETURNF 1')
            with self.assertRaises(ValueError, msg=bad):
                compile_pack(self.root, profile=profile)

    def test_n0143_padded_button(self):
        profile = Profile.native_rules()
        entry = self.root / 'button.erb'
        entry.write_bytes(b'@SYSTEM_TITLE\nPRINTBUTTON @"row {LOCAL,3,RIGHT}", 7\nPRINTBUTTON @"plain", 8')
        ops = json.loads(compile_pack(self.root, profile=profile))['units'][0]['ops']
        self.assertEqual(ops[0]['value']['text']['fragments'][1]['type'], 'PaddedInteger')
        self.assertEqual(ops[1]['value']['text']['type'], 'Literal')
        self.assertIn('@"row {LOCAL:0,3,RIGHT}"', Session().build(self.root, profile).draft(entry.name))
        for bad in ('@"{LOCAL,3}" + "tail", 1', '"ok", @"{ARG,2}"', '@"{ARG,4097}", 2'):
            entry.write_bytes(('@SYSTEM_TITLE\nPRINTBUTTON ' + bad).encode())
            with self.assertRaises(ValueError, msg=bad):
                compile_pack(self.root, profile=profile)

    def test_n0142_private_constants_and_masks(self):
        source, draft = self.root / 'source', self.root / 'draft'
        source.mkdir()
        draft.mkdir()
        profile = Profile.native_rules()
        entry = source / 'shore.erb'
        (source / 'limits.erh').write_bytes(b'#DIM CONST HighMask = 8192')
        table = '\n@HueWord(ARG)\n#FUNCTIONS\n#DIMS CONST HueWord = "", "blue"\nRETURNF HueWord:ARG'
        entry.write_bytes(('@SYSTEM_TITLE\n#DIM CONST Steps = 8, 9\nGETCOLOR\nSELECTCASE RESULT\n'
                           'CASE IS > Steps:1 - 1, IS == ARG\nCFLAG:ARG:2 |= HighMask\nTEQUIP:ARG:0 |= 4\n'
                           'ENDSELECT\nPRINTS HueWord(1)' + table + '\n@Other\n#DIM Steps\nSteps = 1').encode())
        units = json.loads(compile_pack(source, profile=profile))['units']
        self.assertTrue(units[0]['private'][0]['const'])
        self.assertFalse(units[2]['private'][0]['const'])
        ops = units[0]['ops']
        self.assertEqual(ops[0]['value'], dict(type='Store', dest=dict(type='Slot', bank='RESULT', indices=[0]),
                                                value=dict(type='StyleRead', name='GETCOLOR'), operator='='))
        self.assertEqual([test['value']['type'] for test in ops[2]['value']], ['Expr', 'Slot'])
        self.assertEqual([(o['kind'], o['value']['operator'], o['value']['value']) for o in ops[3:5]],
                         [('character-update', '|=', 8192), ('character-update', '|=', 4)])
        story = Session().build(source, profile).draft(entry.name)
        (draft / 'shore.story').write_text(story, encoding='utf-8')
        rebound = json.loads(compile_pack(draft, drafts=True, profile=profile))['units']
        for a, b in zip(units, rebound, strict=True):
            self.assertEqual([(o['kind'], o['value']) for o in a['ops']], [(o['kind'], o['value']) for o in b['ops']])
        for bad in ('steps = 1', 'VARSET Steps, 2', 'FOR Steps, 0, 2\nNEXT', 'SETBIT Steps, 1',
                    'ARRAYCOPY "FLAG", "Steps"', 'CFLAG:ARG:2 &= 4', 'TEQUIP:(RAND:2):1 |= 1', 'GETCOLOR 1',
                    'SELECTCASE ARG\nCASE IS > FLAG:(RAND:2)\nWAIT\nENDSELECT',
                    'RETURN 0\n@Other(Steps)\n#DIM CONST Steps = 1\nWAIT', '#DIM CONST Half, 2 = 1\nWAIT',
                    'CALLF ReadSteps(Steps)\n@ReadSteps(Vector)\n#FUNCTIONS\n#DIM REF Vector\nDEBUGPRINTFORM {Vector}'):
            entry.write_bytes(('@SYSTEM_TITLE\n#DIM CONST Steps = 8\n' + bad).encode())
            with self.assertRaises(ValueError, msg=bad):
                compile_pack(source, profile=profile)

    def test_writer_fixed_and_builtin_or(self):
        from tools.n01.pack import _pack

        profile = Profile.native_rules()
        entry = self.root / 'mooring.erb'
        raw = (b'@SYSTEM_TITLE\n#DIMS Tags,4\nCALL Solo,Tags\nCALL Tandem,Tags,Tags\n'
               b'@Solo(Slip)\n#DIMS REF Slip\n'
               b'SIF FLAG:1 == 2 || CFLAG:MASTER:5 != 0 || INRANGE(TALENT:TARGET:8,1,2)\nSlip:1 = ready\n'
               b'@Tandem(PortBuf,StarBuf)\n#DIMS REF PortBuf\n#DIMS REF StarBuf\n'
               b'IF CFLAG:0:2 != 3\nPortBuf:2 = first\nENDIF\n'
               b'SIF PortBuf:3 == "" || CFLAG:TARGET:3 || GROUPMATCH(TALENT:MASTER:2,1,2)\nStarBuf:1 = done\n'
               b'@Wake(ARG,ARGS)\n#FUNCTION\nRETURNF ARG')
        entry.write_bytes(raw)
        build = Session().build(self.root, profile, native=True)
        caller, solo, pair, _ = json.loads(_pack(build))['units']
        self.assertEqual([a['bank'] for a in caller['ops'][1]['value']['args']], ['Tags', 'Tags'])
        self.assertEqual(pair['ops'][0]['value']['args'][0]['indices'], [0, 2])
        for ops, name in ((solo['ops'], 'INRANGE'), (pair['ops'][3:], 'GROUPMATCH')):
            self.assertEqual([o['kind'] for o in ops], ['if', 'text-store', 'end'])
            outer = ops[0]['value']
            left, right = outer['args']
            self.assertEqual((outer['op'], left['op'], right['type'], right['name']), ('||', '||', 'Builtin', name))
            line, begin, end = ops[0]['at']
            self.assertEqual(raw[begin:end], raw.splitlines()[line - 1])
        self.assertIn('GROUPMATCH(', build.draft(entry.name))
        for old, new in ((b'Tags,4', b'Tags,3'), (b'CFLAG:0:2', b'CFLAG:0:1000'),
                         (b'TARGET:8', b'TARGET:1000'), (b'CFLAG:0:2', b'CFLAG:0:ARG'),
                         (b'TARGET:8', b'TARGET:(RAND:2)'), (b'INRANGE(TALENT:TARGET:8,1,2)', b'Wake(1,"x")'),
                         (b'GROUPMATCH(TALENT:MASTER:2,1,2)', b'GROUPMATCH(Wake(1,"x"),1,2)'),
                         (b'IF CFLAG:0:2 != 3', b'IF INRANGE(FLAG:0,1,2)')):
            entry.write_bytes(raw.replace(old, new))
            with self.assertRaises(ValueError, msg=new):
                compile_pack(self.root, profile=profile)

    def test_writer_master_column(self):
        from tools.n01.pack import _pack

        profile = Profile.native_rules()
        entry = self.root / 'shore.erb'
        (self.root / 'CSV').mkdir()
        (self.root / 'CSV/CFLAG.csv').write_bytes(b'119,ShoreMark\n')
        (self.root / 'CSV/VariableSize.CSV').write_bytes(b'CFLAG,120\n')
        raw = (b'@SYSTEM_TITLE\n#DIMS DeckA,3\n#DIMS DeckB,4\nCALL ShorePair,DeckA,DeckB\n'
               b'CALL ShorePair,DeckB,DeckB\n@ShorePair(LeftBuf,RightBuf)\n#DIMS REF LeftBuf\n#DIMS REF RightBuf\n'
               b'IF CFLAG:MASTER:ShoreMark != 7\nLeftBuf:2 = mark\nRightBuf:3 = %LeftBuf:2%\nENDIF\n'
               b'@ShoreGate(ARG,ARGS)\n#FUNCTION\nRETURNF ARG')
        entry.write_bytes(raw)
        build = Session().build(self.root, profile, native=True)
        caller, pair, gate = json.loads(_pack(build))['units']
        self.assertEqual([a['bank'] for a in caller['ops'][1]['value']['args']], ['DeckB', 'DeckB'])
        self.assertEqual([o['kind'] for o in pair['ops']], ['if', 'text-store', 'string-store', 'end'])
        guard = pair['ops'][0]
        self.assertEqual(guard['at'][0], 9)
        self.assertEqual(guard['value'], dict(type='Expr', op='!=', args=[
            dict(type='Slot', bank='CFLAG', indices=['MASTER', 119]), 7]))
        self.assertIn('CFLAG:MASTER:119 != 7', build.draft(entry.name))
        for old, new in ((b'DeckB,4', b'DeckB,3'), (b'ShoreMark', b'120'), (b'ShoreMark', b'FLAG'),
                         (b'MASTER', b'TARGET'), (b'!= 7', b'!= 7 || ShoreGate(7,"ok")'),
                         (b'LeftBuf:2 = mark', b'IF ShoreGate(7,"ok")\nLeftBuf:2 = mark\nENDIF')):
            entry.write_bytes(raw.replace(old, new))
            with self.assertRaises(ValueError, msg=new):
                compile_pack(self.root, profile=profile)

    def test_pair_writer_method_guard(self):
        from tools.n01.pack import _pack

        profile = Profile.native_rules()
        entry = self.root / 'ink.erb'
        raw = (b'@SYSTEM_TITLE\n#DIMS NotesA,3\n#DIMS NotesB,5\nCALL PairInk,NotesA,NotesB\n'
               b'CALL PairInk,NotesB,NotesB\n@PairInk(FrontBuf,BackBuf)\n#DIMS REF FrontBuf\n'
               b'#DIMS REF BackBuf\nIF InkGate(7,"ink")\nFrontBuf:2 = mark\nBackBuf:4 = %FrontBuf:2%\nENDIF\n'
               b'@InkGate(ARG,ARGS)\n#FUNCTION\nLOCAL:0 = ARG\nRETURNF InkSize(ARGS) == LOCAL:0\n'
               b'@InkSize(ARGS)\n#FUNCTION\nRETURNF STRLENS(ARGS)')
        entry.write_bytes(raw)
        build = Session().build(self.root, profile, native=True)
        caller, writer, gate, size = json.loads(_pack(build))['units']
        self.assertEqual([a['bank'] for a in caller['ops'][1]['value']['args']], ['NotesB', 'NotesB'])
        test = writer['ops'][0]
        self.assertEqual((test['kind'], test['at'][0], test['value']['type'], test['value']['target']),
                         ('if', 9, 'Method', 2))
        self.assertEqual(test['value']['args'], [7, dict(type='Literal', text='ink')])
        self.assertEqual([op['kind'] for op in gate['ops']], ['store', 'return-method'])
        self.assertEqual(gate['ops'][1]['value']['args'][0]['target'], 3)
        build.draft(entry.name)
        for bad in (raw.replace(b'NotesB,5', b'NotesB,4'), raw.replace(b'(7,"ink")', b'(7,BackBuf:0)'),
                    raw.replace(b'InkGate(ARG,ARGS)', b'InkGate(ARGS:1,ARGS)').replace(b'= ARG\n', b'= 0\n'),
                    raw.replace(b'InkGate(7,', b'InkLost(7,'), raw + b'\n@InkGate(ARG,ARGS)\n#FUNCTION\nRETURNF 1',
                    raw.replace(b'STRLENS(ARGS)', b'InkGate(7,"ink")'),
                    raw.replace(b'STRLENS(ARGS)', b'InkLost(ARGS)'),
                    raw.replace(b'LOCAL:0 = ARG', b'FLAG:0 = ARG')):
            entry.write_bytes(bad)
            with self.assertRaises(ValueError):
                compile_pack(self.root, profile=profile)

    def test_writer_typed_short_circuit_guards(self):
        from tools.n01.pack import _pack

        profile = Profile.native_rules()
        entry = self.root / 'guards.erb'
        raw = (b'@SYSTEM_TITLE\n#DIMS NotesA,3\n#DIMS NotesB,5\nCALL Stamp,NotesA,1\n'
               b'CALL PairInk,NotesA,NotesB\nCALL PairInk,NotesB,NotesB\n'
               b'@Stamp(LineBuf,ARG)\n#DIMS REF LineBuf\nSIF ARG != 0\nLineBuf:1 = mark\n'
               b'@PairInk(FrontBuf,BackBuf)\n#DIMS REF FrontBuf\n#DIMS REF BackBuf\n'
               b'IF FLAG:9999 != 0\nFrontBuf:0 = first\nENDIF\n'
               b'SIF FrontBuf:2 == "" || BackBuf:4 != "ok"\nBackBuf:1 = second')
        entry.write_bytes(raw)
        build = Session().build(self.root, profile, native=True)
        caller, single, pair = json.loads(_pack(build))['units']
        self.assertEqual([a['bank'] for a in caller['ops'][2]['value']['args']], ['NotesB', 'NotesB'])
        self.assertEqual(single['ops'][0]['value']['args'][0]['bank'], 'ARG')
        self.assertEqual(pair['ops'][0]['value']['args'][0]['indices'], [9999])
        either = pair['ops'][3]['value']
        self.assertEqual(either['op'], '||')
        self.assertEqual([v['args'][0]['indices'] for v in either['args']], [[2], [4]])
        self.assertIn('||', build.draft(entry.name))
        for before, after in ((b'NotesA,3', b'NotesA,2'), (b'NotesB,5', b'NotesB,4'),
                              (b'FLAG:9999', b'FLAG:10000'), (b'FLAG:9999', b'RAND:2'),
                              (b'BackBuf:4', b'BackBuf:ARG'), (b'FLAG:9999', b'FrontBuf:0'),
                              (b'ARG != 0', b'ARG:1 != 0')):
            entry.write_bytes(raw.replace(before, after))
            with self.assertRaises(ValueError, msg=after):
                compile_pack(self.root, profile=profile)

    def test_text_writer_lowered_guards(self):
        from tools.n01.pack import _pack

        profile = Profile.native_rules()
        entry = self.root / 'ink.erb'
        table = self.root / 'CSV/VariableSize.CSV'
        table.parent.mkdir(exist_ok=True)
        table.write_bytes(b'FLAG,120\n')
        raw = (b'@SYSTEM_TITLE\n#DIMS NotesA,3\nCALL Stamp,NotesA\nCALL PairInk,NotesA,NotesA\n'
               b'@Stamp(LineBuf)\n#DIMS REF LineBuf\nSIF LineBuf:2 != ""\nLineBuf:00 = mark\n'
               b'@PairInk(FrontBuf,BackBuf)\n#DIMS REF FrontBuf\n#DIMS REF BackBuf\n'
               b'SIF FLAG:119\nFrontBuf:00 = first\nSIF FLAG:0\nBackBuf:01 = second')
        entry.write_bytes(raw)
        build = Session().build(self.root, profile, native=True)
        caller, single, pair = json.loads(_pack(build))['units']
        self.assertEqual([o['kind'] for o in single['ops']], ['if', 'text-store', 'end'])
        self.assertEqual([o['kind'] for o in pair['ops']], ['if-flag', 'text-store', 'end'] * 2)
        self.assertEqual([pair['ops'][j]['value'] for j in (0, 3)], [119, 0])
        self.assertEqual([a['bank'] for a in caller['ops'][1]['value']['args']], ['NotesA', 'NotesA'])
        self.assertTrue(build.draft(entry.name))
        for before, after in ((b'NotesA,3', b'NotesA,2'), (b'FLAG:119', b'FLAG:120'),
                              (b'FLAG:119', b'RAND:2'), (b'FLAG:119', b'FLAG:ARG')):
            entry.write_bytes(raw.replace(before, after))
            with self.assertRaises(ValueError, msg=after):
                compile_pack(self.root, profile=profile)

    def test_pair_writer_live_body(self):
        from tools.n01.pack import _pack

        profile = Profile.native_rules()
        entry = self.root / 'ink.erb'
        raw = (b'@SYSTEM_TITLE\n#DIMS NotesA,3\n#DIMS NotesB,5\nCALL Stamp,NotesA,NotesB\n'
               b'CALL Stamp,NotesB,NotesB\n@Stamp(LineBuf,OtherBuf)\n#DIMS REF OtherBuf,0\n'
               b'#DIMS REF LineBuf\nIF LineBuf:2 != ""\nOtherBuf:00 = [%LineBuf:0%] %OtherBuf:4%{7}\n'
               b'ELSE\nLineBuf:1 = blank\nENDIF\nRETURN 1')
        entry.write_bytes(raw)
        build = Session().build(self.root, profile, native=True)
        caller, writer = json.loads(_pack(build))['units']
        self.assertEqual([a['bank'] for a in caller['ops'][1]['value']['args']], ['NotesB', 'NotesB'])
        form = writer['ops'][1]['value']['value']
        self.assertEqual(form['type'], 'Format')
        self.assertEqual(form['fragments'], ['[', dict(type='Slot', bank='LineBuf', indices=[0]), '] ',
                                             dict(type='Slot', bank='OtherBuf', indices=[4]), 7])
        self.assertIn('%OtherBuf:4%', build.draft(entry.name))
        for before, after in ((b'NotesA,3', b'NotesA,2'), (b'NotesB,5', b'NotesB,4'),
                              (b'{7}', b'{RAND:2}'), (b'LineBuf:2', b'LineBuf:ARG')):
            entry.write_bytes(raw.replace(before, after))
            with self.assertRaises(ValueError, msg=after):
                compile_pack(self.root, profile=profile)

    def test_pair_text_writer(self):
        entry = self.root / 'ink.erb'
        profile = Profile.native_rules()
        raw = (b'@SYSTEM_TITLE\n#DIMS NotesA,2\n#DIMS NotesB,11\nCALL Stamp,NotesA,NotesB\n'
               b'CALL Stamp(NotesB,NotesB)\n@Stamp(LineBuf,OtherBuf)\n#DIMS REF OtherBuf,0\n'
               b"#DIMS REF LineBuf\nLineBuf:00 = mark\nOtherBuf:10 '= LineBuf:00\n"
               b'LineBuf:01 = %OtherBuf:10%\nRETURN 1')
        entry.write_bytes(raw)
        build = Session().build(self.root, profile, native=True)
        from tools.n01.pack import _pack
        caller, writer = json.loads(_pack(build))['units']
        for op, banks in zip(caller['ops'], (('NotesA', 'NotesB'), ('NotesB', 'NotesB')), strict=True):
            self.assertEqual(op['value']['args'], [dict(type='BorrowedTextVector', bank=b) for b in banks])
        self.assertEqual(writer['ops'][2]['value']['value'], dict(type='Slot', bank='OtherBuf', indices=[10]))
        self.assertIn('stamp(NotesB, NotesB)', build.draft(entry.name))
        for before, after in ((b'NotesB,11', b'NotesB,10'), (b'NotesA,NotesB', b'NotesA,NotesB:0'),
                              (b'OtherBuf:10', b'OtherBuf:65536'), (b'#DIMS NotesB', b'#DIMS DYNAMIC NotesB'),
                              (b'#DIMS REF OtherBuf', b'#DIM REF OtherBuf'), (b'CALL Stamp', b'JUMP Stamp')):
            entry.write_bytes(raw.replace(before, after))
            with self.assertRaises(ValueError, msg=after):
                compile_pack(self.root, profile=profile)

    def test_array_bounds_and_static_text_writer(self):
        profile = Profile.native_rules()
        entry = self.root / 'ink.erb'
        script = (b'@SYSTEM_TITLE\n#DIMS Words,11\n#LOCALSIZE 3\nCALL Stamp,Words,7\n'
                  b'RETURN STRLENS(Words:0)+SUMARRAY(LOCAL:1,,3)+VARSIZE("GLOBAL")+VARSIZE("CSTRNAME",0)\n'
                  b'@Stamp(LineBuf,ARG)\n#DIMS REF LineBuf,0\nLineBuf:00 = mark\nLineBuf:10 = text\nRETURN 1')
        entry.write_bytes(script)
        caller, writer = json.loads(compile_pack(self.root, profile=profile))['units']
        self.assertEqual(caller['ops'][0]['value']['args'], [dict(type='BorrowedTextVector', bank='Words'), 7])
        self.assertEqual([op['value']['dest']['indices'] for op in writer['ops'][:2]], [[0], [10]])
        self.assertEqual(writer['ops'][1]['value']['value'], 'text')
        draft = Session().build(self.root, profile, native=True).draft(entry.name)
        self.assertIn('SUMARRAY(LOCAL:1, 0, 3)', draft)
        for old, new in ((b'Words,11', b'Words,10'), (b'Words,7', b'Words:0,7'), (b'Words,7', b'Words'),
                         (b'#DIMS Words', b'#DIMS DYNAMIC Words'), (b'CALL Stamp', b'JUMP Stamp'),
                         (b'Words,7', b'Words,RAND:2'), (b'LineBuf:00', b'LineBuf:65536'),
                         (b':10 = text', b':ARG = text'), (b'= mark', b'= {RAND:2}'), (b'RETURN 1', b'WAIT'),
                         (b'LOCAL:1', b'LOCAL:3'), (b',,3', b',,4'), (b',,3', b',,ARG,1'),
                         (b'"GLOBAL"', b'"LOCAL"'), (b'"CSTRNAME",0', b'"CSTRNAME",1')):
            entry.write_bytes(script.replace(old, new))
            with self.assertRaises(ValueError, msg=new):
                compile_pack(self.root, profile=profile)

    def test_native_gcreated_expression(self):
        profile = Profile.native_rules()
        entry = self.root / 'entry.erb'
        source = b'@SYSTEM_TITLE\nRETURN GCREATED(0) + GCREATED(LOCAL:1) + GCREATED(2147483647)'
        entry.write_bytes(source)
        result = json.loads(compile_pack(self.root, profile=profile))['units'][0]['ops'][0]['value']
        first, last = result['args']
        self.assertEqual(first['args'] + [last], [
            dict(type='Builtin', name='GCREATED', args=[gid])
            for gid in (0, dict(type='Slot', bank='LOCAL', indices=[1]), 2147483647)])
        for arg in (b'', b'1,2', b'-1', b'2147483648', b'"sprite"', b'LOCAL + 1'):
            entry.write_bytes(b'@SYSTEM_TITLE\nRETURN GCREATED(' + arg + b')')
            with self.assertRaises(ValueError, msg=arg):
                compile_pack(self.root, profile=profile)
        entry.write_bytes(source + b'\n@GCREATED\nRETURN 0')
        with self.assertRaises(ValueError):
            compile_pack(self.root, profile=profile)

    def test_unavailable_native_operations(self):
        profile = Profile.native_rules()
        entry = self.root / 'entry.erb'
        entry.write_text('@SYSTEM_TITLE\nRETURN 1 + GETMILLISECOND()', encoding='utf-8')
        result = json.loads(compile_pack(self.root, profile=profile))['units'][0]['ops'][0]
        self.assertEqual(result['kind'], 'return')
        self.assertEqual(result['value'], dict(type='Expr', op='+', args=[
            1, dict(type='Builtin', name='GETMILLISECOND', args=[])]))
        entry.write_text('@SYSTEM_TITLE\nGCREATE 1,2,2\nGCREATE LOCAL:0,1,8192\nRETURN 0', encoding='utf-8')
        ops = json.loads(compile_pack(self.root, profile=profile))['units'][0]['ops']
        self.assertEqual([(op['kind'], op['value']) for op in ops[:2]], [
            ('gcreate', [1, 2, 2]), ('gcreate', [dict(type='Slot', bank='LOCAL', indices=[0]), 1, 8192])])
        entry.write_text('@SYSTEM_TITLE\nGETTIME\nRETURN 0', encoding='utf-8')
        self.assertIn(b'get-time', compile_pack(self.root, profile=profile))

    def test_varsize_const_vector_exact(self):
        from tools.n01.pack import _pack
        profile = Profile.native_rules()
        (self.root / 'consts.erh').write_bytes(b'#DIM CONST MEMO_IDS, 3 = 4, 5, 6')
        entry = self.root / 'entry.erb'
        entry.write_text('@SYSTEM_TITLE\n#DIMS CONST DISP_MEMO, 3 = "a", "b", "c"\n'
                         '#DIM CONST LOCAL_IDS = 7, 8\n'
                         'RETURN VARSIZE("DISP_MEMO") + VARSIZE("LOCAL_IDS") + VARSIZE("MEMO_IDS", 0)\n',
                         encoding='utf-8')
        build = Session().build(self.root, profile, native=True)
        self.assertFalse(build.files[entry.name][0].issues)
        value = build.files[entry.name][0].ops[0].value
        self.assertEqual((value.args[0].args, value.args[1]), ((3, 2), 3))
        self.assertFalse(any(type(arg).__name__ == 'Builtin' for arg in (*value.args[0].args, value.args[1])))
        self.assertEqual(json.loads(_pack(build))['units'][0]['ops'][0]['kind'], 'return')
        cases = ((b'', 'VARSIZE(ARG)'), (b'', '#DIMS DISP_MEMO, 2\nRETURN VARSIZE("DISP_MEMO")'),
                 (b'#DIM MEMO_IDS, 3\n', 'VARSIZE("MEMO_IDS")'),
                 (b'#DIM CONST MEMO_IDS, 3 = 4, 5, 6\n', 'VARSIZE("MEMO_IDS", 1)'),
                 (b'#DIM CONST MEMO_IDS, 3 = 4, 5, 6\n', 'VARSIZE("memo_ids")'),
                 (b'#DEFINE MEMO_IDS 3\n', 'VARSIZE("MEMO_IDS")'),
                 (b'', '@MEMO_IDS\n#FUNCTION\nRETURNF 1\n@Probe\nRETURN VARSIZE("MEMO_IDS")'))
        for i, (header, body) in enumerate(cases):
            case = self.root / f'bad{i}'; case.mkdir()
            (case / 'consts.erh').write_bytes(header)
            (case / 'entry.erb').write_text('@SYSTEM_TITLE\n' + body, encoding='utf-8')
            with self.assertRaises(ValueError, msg=body): compile_pack(case, profile=profile)

    def test_ir49_sumarray_frozen_extent(self):
        profile = Profile.native_rules()
        entry, story = self.root / 'sum.erb', self.root / 'sum.story'
        table = self.root / 'CSV/VariableSize.CSV'
        table.parent.mkdir()
        session = Session()
        for rows, size in ((None, 10000), (b'FLAG,120\n', 120),
                           (b'FLAG,120\nFLAGNAME,10017\n', 10017)):
            if rows is not None:
                table.write_bytes(rows)
            source = f'@SYSTEM_TITLE\nRETURN SUMARRAY(FLAG,,{size})'.encode()
            entry.write_bytes(source)
            build = session.build(self.root, profile, native=True)
            draft = build.draft(entry.name)
            self.assertIn(f'SUMARRAY(FLAG:0, 0, {size})', draft)
            entry.unlink()
            story.write_bytes(draft.encode())
            packet = json.loads(compile_pack(self.root, profile=profile, drafts=True))
            self.assertEqual(packet['units'][0]['ops'][0]['value']['args'][1:], [0, size])
            for path, data in ((story, draft.encode()), (entry, source)):
                path.write_bytes(data.replace(str(size).encode(), str(size + 1).encode()))
                with self.assertRaisesRegex(ValueError, 'builtin-arguments'):
                    compile_pack(self.root, profile=profile, drafts=path == story)
                path.unlink()

    def test_mastername_decimal_character_set(self):
        from tools.n01.pack import _pack

        profile = Profile.native_rules()
        entry = self.root / 'harbor.erb'
        raw = (b'@SYSTEM_TITLE\nCALL Harbor,1\nRETURN 0\n@Harbor(ARG)\n'
               b'MASTERNAME:0 = North;{ARG}\nSIF ITEMPRICE:ARG > ITEMPRICE:0\n'
               b'MASTERNAME:1 = South\nRETURN 0')
        entry.write_bytes(raw)
        build = Session().build(self.root, profile, native=True)
        _, unit = json.loads(_pack(build))['units']
        stores = [o for o in unit['ops'] if o['kind'] == 'text-store']
        self.assertEqual([o['at'][0] for o in stores], [5, 7])
        for actor, op in enumerate(stores):
            self.assertEqual(op['value']['dest'], dict(type='Slot', bank='MASTERNAME', indices=[actor]))
            line, start, end = op['at']
            self.assertEqual(raw[start:end], raw.splitlines()[line - 1])
        self.assertEqual(stores[0]['value']['value']['fragments'][0], 'North;')
        guard, = (o for o in unit['ops'] if o['kind'] == 'if')
        self.assertEqual(guard['value']['args'][0], dict(type='Slot', bank='ITEMPRICE', indices=['ARG']))
        self.assertIn('MASTERNAME:0 = North;', build.draft(entry.name))
        for bad in (b'MASTERNAME:2147483648 = North', b'MASTERNAME:ARG = North', b'MASTERNAME:0:0 = North',
                    b'MASTERNAME = North', b'NAME:0 = North', b'MASTERNAME:0 += "x"',
                    b'ITEMPRICE:ARG = 1', b'LOCAL = ITEMPRICE:ARG'):
            entry.write_bytes(raw.replace(raw.splitlines()[4], bad))
            with self.assertRaises(ValueError, msg=bad):
                compile_pack(self.root, profile=profile)

    def test_local_price_private_threshold(self):
        from tools.n01.pack import _pack

        profile = Profile.native_rules()
        entry = self.root / 'lantern.erb'
        raw = (b'@SYSTEM_TITLE\n#LOCALSIZE 1\n#DIM STATIC DockFee,2\nDockFee:1 = 17\n'
               b'SIF ITEMPRICE:LOCAL > DockFee:1\nFLAG:2 = 1\nDockFee:0 = 21\n'
               b'SIF ITEMPRICE:LOCAL > DockFee\nFLAG:3 = 1\nRETURN 0')
        entry.write_bytes(raw)
        build = Session().build(self.root, profile, native=True)
        unit, = json.loads(_pack(build))['units']
        self.assertFalse(unit['private'][0]['dynamic'])
        guards = [op for op in unit['ops'] if op['kind'] == 'if']
        self.assertEqual([op['at'][0] for op in guards], [5, 8])
        for op, cell in zip(guards, (1, 0)):
            self.assertEqual(op['value']['args'], [dict(type='Slot', bank='ITEMPRICE', indices=['LOCAL']),
                                                   dict(type='Slot', bank='DOCKFEE', indices=[cell])])
            line, start, stop = op['at']
            self.assertEqual(raw[start:stop], raw.splitlines()[line - 1])
        self.assertIn('ITEMPRICE:LOCAL > DOCKFEE:1', build.draft(entry.name))
        for old, new in ((b'STATIC', b'DYNAMIC'), (b'> DockFee:1', b'> DockFee:2'),
                         (b'> DockFee:1', b'> DockFee:LOCAL'), (b'> DockFee:1', b'> dockfee:1'),
                         (b'LOCAL >', b'LOCAL <'), (b'LOCAL >', b'RESULT >'),
                         (b'LOCAL > DockFee:1', b'(DockFee:1) > ITEMPRICE:1'),
                         (b'RETURN 0', b'RETURN 0\n@OtherPier\nSIF ITEMPRICE:LOCAL > DockFee:1\nRETURN 1')):
            entry.write_bytes(raw.replace(old, new))
            with self.assertRaises(ValueError, msg=new):
                compile_pack(self.root, profile=profile)

    def test_sif_price_counter_and_bare_limit(self):
        from tools.n01.pack import _pack

        profile = Profile.native_rules()
        entry = self.root / 'toll.erb'
        table = self.root / 'CSV/VariableSize.CSV'
        table.parent.mkdir(exist_ok=True)
        sizes = b'COUNT,100\nITEMPRICE,100\nFLAG,100\n'
        table.write_bytes(sizes)
        raw = (b'@SYSTEM_TITLE\n#LOCALSIZE 1\nREPEAT 2\nSIF ITEMPRICE:COUNT < 101\nFLAG:1 = 1\nREND\n'
               b'SIF ITEMPRICE:LOCAL > FLAG\nFLAG:2 = 1\nRETURN 0')
        entry.write_bytes(raw)
        build = Session().build(self.root, profile, native=True)
        ops = json.loads(_pack(build))['units'][0]['ops']
        guards = [op for op in ops if op['kind'] == 'if']
        self.assertEqual([g['value']['op'] for g in guards], ['<', '>'])
        self.assertEqual([g['value']['args'] for g in guards], [
            [dict(type='Slot', bank='ITEMPRICE', indices=['COUNT']), 101],
            [dict(type='Slot', bank='ITEMPRICE', indices=['LOCAL']), dict(type='Slot', bank='FLAG', indices=[0])]])
        for guard in guards:
            line, start, stop = guard['at']
            self.assertEqual(raw[start:stop], raw.splitlines()[line - 1])
        draft = build.draft(entry.name)
        self.assertIn('ITEMPRICE:COUNT < 101', draft)
        self.assertIn('ITEMPRICE:LOCAL > FLAG:0', draft)
        for old, new in ((b'COUNT,100', b'COUNT,-1'), (b'ITEMPRICE,100', b'ITEMPRICE,-1'),
                         (b'FLAG,100', b'FLAG,-1'), (b'COUNT < 101', b'COUNT > 101'),
                         (b'COUNT < 101', b'COUNT < FLAG:1'), (b'COUNT < 101', b'(COUNT:0) < 101'),
                         (b'LOCAL > FLAG', b'LOCAL > FLAG:100'), (b'LOCAL > FLAG', b'LOCAL > LOCAL:1')):
            table.write_bytes(sizes.replace(old, new))
            entry.write_bytes(raw.replace(old, new))
            with self.assertRaises(ValueError, msg=new):
                compile_pack(self.root, profile=profile)

    def test_sif_live_price_threshold(self):
        from tools.n01.pack import _pack

        profile = Profile.native_rules()
        entry = self.root / 'market.erb'
        raw = (b'@SYSTEM_TITLE\n#LOCALSIZE 2\nSIF ITEMPRICE:LOCAL < 1001\nFLAG:1 = 1\n'
               b'SIF ITEMPRICE:RESULT > LOCAL:1\nFLAG:2 = 1\n'
               b'SIF ITEMPRICE:LOCAL > ITEMPRICE:999\nFLAG:3 = 1')
        entry.write_bytes(raw)
        build = Session().build(self.root, profile, native=True)
        ops = json.loads(_pack(build))['units'][0]['ops']
        guards = [o for o in ops if o['kind'] == 'if']
        self.assertEqual([(o['at'][0], o['value']['op']) for o in guards], [(3, '<'), (5, '>'), (7, '>')])
        self.assertEqual([o['value']['args'][1] for o in guards], [1001, dict(type='Slot', bank='LOCAL', indices=[1]),
                         dict(type='Slot', bank='ITEMPRICE', indices=[999])])
        self.assertIn('ITEMPRICE:RESULT > LOCAL:1', build.draft(entry.name))
        for old, new in ((b'LOCAL:1', b'LOCAL:2'), (b'< 1001', b'< ITEMPRICE:9'),
                         (b'< 1001', b'< RAND:3'), (b'< 1001', b'< FLAG:LOCAL'),
                         (b'ITEMPRICE:999', b'ITEMPRICE:1000'), (b'LOCAL <', b'1 <')):
            entry.write_bytes(raw.replace(old, new))
            with self.assertRaises(ValueError, msg=new):
                compile_pack(self.root, profile=profile)

    def test_ir51_bare_local_price_extent(self):
        profile = Profile.native_rules()
        entry, story = self.root / 'price.erb', self.root / 'price.story'
        tables = self.root / 'CSV'
        tables.mkdir()
        (tables / 'VariableSize.CSV').write_bytes(b'ITEMPRICE,170\nITEMNAME,120\nFLAG,150\n')
        (tables / '_Rename.csv').write_bytes(b'119,Last\n120,Past\n')
        raw = b'@SYSTEM_TITLE\nSIF ITEMPRICE:LOCAL > ITEMPRICE:119\nRETURN 1\nRETURN 0'
        entry.write_bytes(raw)
        draft = Session().build(self.root, profile, native=True).draft(entry.name).encode()
        self.assertIn(b'ITEMPRICE:119', draft)
        for path, text, last, past in ((entry, raw, b'119', b'120'),
                                      (entry, raw, b'[[Last]]', b'[[Past]]'),
                                      (story, draft, b'119', b'120')):
            path.write_bytes(text.replace(b'119', last))
            packet = json.loads(compile_pack(self.root, profile=profile, drafts=path == story))
            pair = packet['units'][0]['ops'][0]['value']['args']
            self.assertEqual([cell['indices'] for cell in pair], [['LOCAL'], [119]])
            path.write_bytes(text.replace(b'119', past))
            with self.assertRaisesRegex(ValueError, 'price-context'):
                compile_pack(self.root, profile=profile, drafts=path == story)
            path.unlink()

    def test_ir51_price_cell_and_guarded_skip(self):
        profile = Profile.native_rules()
        entry = self.root / 'pier.erb'
        raw = (b'@SYSTEM_TITLE\n#LOCALSIZE 2\nREPEAT 2\nSIF COUNT\nGOTO PierEnd\n'
               b'SIF ITEMPRICE:(LOCAL:1) > ITEMPRICE:99\nFLAG:1 += 1\n$ PierEnd\nREND\nRETURN 0')
        (self.root / 'CSV').mkdir()
        (self.root / 'CSV/VariableSize.CSV').write_bytes(b'ITEMPRICE,150\nITEMNAME,100\n')
        entry.write_bytes(raw)
        ops = json.loads(compile_pack(self.root, profile=profile))['units'][0]['ops']
        self.assertEqual([o['kind'] for o in ops[:4]], ['repeat', 'if', 'else', 'if'])
        self.assertEqual(ops[3]['value']['args'][0]['indices'], [
            dict(type='Index', value=dict(type='Slot', bank='LOCAL', indices=[1]))])
        for old, new in ((b'LOCAL:1', b'LOCAL:2'), (b'PRICE:99', b'PRICE:100'),
                         (b'$ PierEnd\nREND', b'REND\n$ PierEnd')):
            entry.write_bytes(raw.replace(old, new))
            with self.assertRaises(ValueError, msg=new):
                compile_pack(self.root, profile=profile)

    def test_itemprice_sale_format(self):
        profile = Profile.native_rules()
        entry = self.root / 'sale.erb'
        (self.root / 'CSV').mkdir()
        (self.root / 'CSV/VariableSize.CSV').write_bytes(b'ITEMPRICE,150\n')
        raw = ('@SYSTEM_TITLE\n#DIM 候補番号\n#DIM 売却個数\n'
               'PRINTFORML {ITEMPRICE:(候補番号) / 2 * 売却個数}\n'
               'MONEY:0 += ITEMPRICE:(候補番号) / 2 * 売却個数\nRETURN 0').encode()
        entry.write_bytes(raw)
        packet = json.loads(compile_pack(self.root, profile=profile))
        ops = packet['units'][0]['ops']
        self.assertEqual([op['kind'] for op in ops], ['format', 'newline', 'store', 'return'])
        self.assertEqual(ops[0]['value']['fragments'][0]['op'], '*')
        self.assertEqual(ops[2]['value']['value']['op'], '*')
        for bad in ('PRINTFORML {ITEMPRICE:150 / 2 * 1}',
                    'PRINTFORML {ITEMPRICE:(候補番号) / 0 * 売却個数}'):
            entry.write_text('@SYSTEM_TITLE\n#DIM 候補番号\n#DIM 売却個数\n' + bad, encoding='utf-8')
            with self.assertRaises(ValueError, msg=bad):
                compile_pack(self.root, profile=profile)

    def test_itemprice_stable_axis_arithmetic(self):
        profile = Profile.native_rules()
        entry = self.root / 'shop.erb'
        (self.root / 'CSV').mkdir()
        (self.root / 'CSV/VariableSize.CSV').write_bytes(b'ITEMPRICE,150\n')
        text = ('@SYSTEM_TITLE\n#DIM 候補番号\n#DIM 売却個数\n'
                'MONEY:0 += ITEMPRICE:(候補番号) / 2 * 売却個数\n'
                'MONEY:0 += ITEMPRICE:(候補番号) / 0 * 7\nRETURN 0')
        raw = text.encode(); entry.write_bytes(raw)
        packet = json.loads(compile_pack(self.root, profile=profile))
        ops = packet['units'][0]['ops']
        self.assertEqual([o['kind'] for o in ops], ['store', 'store', 'return'])
        self.assertEqual(ops[0]['value']['value']['args'][0]['args'][1], 2)
        self.assertEqual(ops[0]['value']['value']['args'][1], dict(type='Slot', bank='売却個数', indices=[0]))
        self.assertEqual(ops[1]['value']['value']['args'][1], 7)
        for op in ops[:2]:
            line, start, stop = op['at']
            self.assertEqual(raw[start:stop], raw.splitlines()[line - 1])
        for old, new in (('/ 2 *', '/ -2 *'), ('/ 2 *', '/ (売却個数) *'),
                         ('* 売却個数', '* (売却個数 + 1)'), ('(候補番号) /', '(候補番号 + 1) /'),
                         ('* 売却個数', '* RAND:2')):
            entry.write_bytes(text.replace(old, new).encode())
            with self.assertRaises(ValueError, msg=new):
                compile_pack(self.root, profile=profile)

    def test_ir50_dialogue_name_cells(self):
        profile = Profile.native_rules()
        entry = self.root / 'harbor.erb'
        raw = (b'@SYSTEM_TITLE\nPRINTFORML A:\\@LOCAL?***#+++\\@\n'
               b'PRINTFORML B:%EXPNAME:1%:%EXPNAME:LOCAL,7,RIGHT%\nRETURN 0')
        entry.write_bytes(raw)
        ops = json.loads(compile_pack(self.root, profile=profile))['units'][0]['ops']
        dialogue, parts = [op['value']['fragments'] for op in ops if op['kind'] == 'format']
        self.assertEqual([dialogue[1][arm]['fragments'][0] for arm in ('yes', 'no')], [
            dict(type='Slot', bank='NAME', indices=['TARGET']),
            dict(type='Slot', bank='CALLNAME', indices=['MASTER'])])
        self.assertEqual(parts[0], 'B:')
        self.assertEqual(parts[1], dict(type='Slot', bank='EXPNAME', indices=[1]))
        self.assertEqual(parts[3], dict(type='PaddedText', width=7, align='RIGHT',
                                       value=dict(type='Slot', bank='EXPNAME', indices=['LOCAL'])))
        entry.write_bytes(raw.replace(b'EXPNAME:1', b'EXPNAME:(LOCAL + 1)'))
        with self.assertRaises(ValueError):
            compile_pack(self.root, profile=profile)

    def test_name_table_declared_axis(self):
        profile = Profile.native_rules()
        entry = self.root / 'bell.erb'
        raw = (b'@SYSTEM_TITLE\n#DIM CursorCell,2\nSELECTCASE EXPNAME:CursorCell\n'
               b'CASE "east","west","south"\nWAIT\nENDSELECT\n'
               b'CALL SendTo(@"note %EXPNAME:CursorCell%", ARG, 1)\n'
               b'@SendTo(ARGS,ARG,ARG:1)\nRETURN 1')
        entry.write_bytes(raw)
        ops = json.loads(compile_pack(self.root, profile=profile))['units'][0]['ops']
        self.assertEqual(ops[0]['value'], dict(type='Slot', bank='EXPNAME', indices=[
            dict(type='Index', value=dict(type='Slot', bank='CURSORCELL', indices=[0]))]))
        for axis in (b'ARGS', b'UnknownCell', b'(CursorCell:1)', b'(CursorCell + 1)', b'(RAND:2)'):
            entry.write_bytes(raw.replace(b'EXPNAME:CursorCell', b'EXPNAME:' + axis))
            with self.assertRaises(ValueError):
                compile_pack(self.root, profile=profile)

    def test_sumarray_last_axis(self):
        from tools.n01.pack import _pack

        profile = Profile.native_rules()
        entry = self.root / 'rows.erb'
        table = self.root / 'CSV/VariableSize.CSV'
        table.parent.mkdir(exist_ok=True)
        table.write_bytes(b'CFLAG,100\nCFLAGNAME,123')
        (self.root / 'rows.erh').write_bytes(b'#DIM TideGrid,2,4\n#DIM CHARADATA Dew,5')
        raw = (b'@SYSTEM_TITLE\n#DIM AuxGrid,2,3\nLOCAL = SUMARRAY(TideGrid:1:3,1,4)\n'
               b'LOCAL = SUMARRAY(AuxGrid:0:2,3,0)\nLOCAL = SUMARRAY(Dew:0:1,0,5)\n'
               b'RETURN SUMARRAY(CFLAG:TARGET:122,2,123)')
        entry.write_bytes(raw)
        build = Session().build(self.root, profile, native=True)
        ops = json.loads(_pack(build))['units'][0]['ops']
        sums = [o['value']['value'] for o in ops[:-1]] + [ops[-1]['value']]
        for op, (bank, axes, start, end) in zip(sums, (
                ('TideGrid', [1, 3], 1, 4), ('AUXGRID', [0, 2], 3, 0),
                ('Dew', [0, 1], 0, 5), ('CFLAG', ['TARGET', 122], 2, 123)), strict=True):
            self.assertEqual(op['args'], [dict(type='Slot', bank=bank, indices=axes), start, end])
        self.assertIn('SUMARRAY(CFLAG:TARGET:122, 2, 123)', build.draft(entry.name))
        for before, after in ((b'1:3,1,4', b'2:3,1,4'), (b'1:3,1,4', b'1:3,1,5'),
                              (b'2,3,0', b'2,4,0'), (b'0:1,0,5', b'0:5,0,5'),
                              (b'TARGET', b'(RAND:2)'), (b'122,2,123', b'122,2,124')):
            entry.write_bytes(raw.replace(before, after))
            with self.assertRaises(ValueError, msg=after):
                compile_pack(self.root, profile=profile)

    def test_sumarray_explicit_range(self):
        profile = Profile.native_rules()
        entry = self.root / 'lens.erb'
        source = b'@SYSTEM_TITLE\nRETURN SUMARRAY(FLAG,1,10000)'
        entry.write_bytes(source)
        draft = Session().build(self.root, profile, native=True).draft(entry.name)
        self.assertIn('SUMARRAY(FLAG:0, 1, 10000)', draft)
        for bounds in (b'1,10001', b'+0,10001', b'LOCAL,+10001', b'10001,LOCAL', b'10001'):
            entry.write_bytes(source.replace(b'1,10000', bounds))
            with self.assertRaisesRegex(ValueError, 'builtin-arguments'):
                compile_pack(self.root, profile=profile)

    def test_ir49_fallen_exact_method(self):
        entry = self.root / 'glow.erb'
        profile = Profile.native_rules()
        script = '@SYSTEM_TITLE\nRETURN 陥落状態()\n@陥落状態(ARG=23)\n#FUNCTION\nRETURNF ARG'
        entry.write_bytes(script.encode())
        caller, method = json.loads(compile_pack(self.root, profile=profile))['units']
        call = caller['ops'][0]['value']
        self.assertEqual((call['target'], call['args'], method['name']), (1, [23], '陥落状態'))
        for bad in (script.replace('陥落状態()', '陷落状态()'), script.replace('ARG=23', 'ARGS'),
                    script + '\n@陥落状態\n#FUNCTION\nRETURNF 9'):
            entry.write_bytes(bad.encode())
            with self.assertRaises(ValueError):
                compile_pack(self.root, profile=profile)

    def test_literal_defaults_and_fixed_ref_operands(self):
        profile = Profile.native_rules()
        entry = self.root / 'ink.erb'
        script = (b'@SYSTEM_TITLE\n#DIM Cells,3\nCALL Stamp,Cells\nRETURN TagWord()\n'
                  b'@Stamp(LineBuf)\n#DIM REF LineBuf,0\nLineBuf:02 = 008\nLineBuf:01 = LineBuf:02\nRETURN 1\n'
                  b'@TagWord(CaptionKey="a\\tb",ARGS="one,+" + "two\\n")\n#FUNCTION\n#DIMS CaptionKey\n'
                  b'RETURNF STRLENS(CaptionKey) + STRLENS(ARGS)')
        entry.write_bytes(script)
        caller, writer, tag = json.loads(compile_pack(self.root, profile=profile))['units']
        self.assertEqual(writer['ops'][0]['value']['value'], 8)
        self.assertEqual(writer['ops'][1]['value']['value']['indices'], [2])
        defaults = [dict(type='Literal', text=t) for t in ('a\tb', 'one,+two\n')]
        self.assertEqual([p['default'] for p in tag['params']], defaults)
        self.assertEqual(caller['ops'][1]['value']['args'], defaults)
        Session().build(self.root, profile, native=True).draft(entry.name)
        for old, new in ((b'= LineBuf:02', b'= LineBuf:03'), (b'= 008', b'= 09223372036854775808'),
                         (b'= 008', b'= RAND:2'), (b'"two\\n"', b'ARGS'), (b'"two\\n"', b'1'),
                         (b'#DIMS CaptionKey', b'#DIM CaptionKey'), (b'"two\\n"', b'@"{ARG}"')):
            entry.write_bytes(script.replace(old, new))
            with self.assertRaises(ValueError, msg=new):
                compile_pack(self.root, profile=profile)

    def test_static_call_separator_and_literal_parameter_chain(self):
        profile = Profile.native_rules()
        entry = self.root / 'chain.erb'
        raw = (b'@SYSTEM_TITLE\nCALL Relay\nRETURN 0\n@Relay\nCALL Leaf,008,,\n'
               b'CALL Leaf(,7,)\nRETURN 1\n@Leaf(CountKey:0=0x1A,ARG:01=009,)\n'
               b'#DIM CountKey\nRETURN CountKey + ARG:1')
        entry.write_bytes(raw)
        _, relay, leaf = json.loads(compile_pack(self.root, profile=profile))['units']
        self.assertEqual([p['default'] for p in leaf['params']], [26, 9])
        self.assertEqual([o['value']['args'] for o in relay['ops'][:2]], [[8, 9], [26, 7]])
        Session().build(self.root, profile, native=True).draft(entry.name)
        for old, new in ((b'008,,', b'008,,,'), (b'008,,', b'"8",,'), (b'0x1A', b'0x8000000000000000'),
                         (b'0x1A', b'RAND:3'), (b'009,)', b'009,,)'), (b'ARG:01', b'ARG:65536'),
                         (b'ARG:01=009,', b'ARG:01=009,ARG:1,'), (b'008,,', b'008,7,1,')):
            entry.write_bytes(raw.replace(old, new))
            with self.assertRaises(ValueError, msg=new):
                compile_pack(self.root, profile=profile)

    def test_ir46_defaults_to_static_player(self):
        profile = Profile.native_rules()
        src = self.root / 'src'
        src.mkdir()
        entry = src / 'relay.erb'
        raw = (b'@SYSTEM_TITLE\nCALL Relay\nRETURN PLAYER\n'
               b'@Relay(ARG=0xA,ARG:1=0b11,ARGS="a\\tb\\\\c\\[\\[x\\]\\]\\[\\[\\[")\nCALL Seat,ARG + ARG:1\nRETURN 0\n'
               b'@Seat(PLAYER)\nRETURN PLAYER')
        entry.write_bytes(raw)
        units = json.loads(compile_pack(src, profile=profile))['units']
        self.assertEqual([p['default'] for p in units[1]['params']], [10, 3, dict(type='Literal', text='a\tb\\c[[x]][[[')])
        story = Session().build(src, profile).draft(entry.name)
        draft = self.root / 'draft'
        draft.mkdir()
        (draft / 'relay.story').write_bytes(story.encode())
        restored = json.loads(compile_pack(draft, drafts=True, profile=profile))['units']
        self.assertEqual([u['params'] for u in units], [u['params'] for u in restored])
        for bad in (b'0x8000000000000000', b'0b12', b'RAND:3'):
            entry.write_bytes(raw.replace(b'0xA', bad))
            with self.assertRaises(ValueError, msg=bad):
                compile_pack(src, profile=profile)

    def test_static_integer_ref_writer(self):
        entry = self.root / 'stamp.erb'
        profile = Profile.native_rules()
        script = ('@SYSTEM_TITLE\n#DIM Cells,3\nCALL Stamp,Cells,3\nRETURN Cells:1\n'
                  '@Stamp(LineBuf,MarkKey)\n#DIM REF LineBuf,0\n#DIM MarkKey\n'
                  'LineBuf:01 = MarkKey\nLineBuf:1++\nLineBuf = LineBuf:2\nRETURN LineBuf:1')

        def packet(text):
            entry.write_bytes(text.encode())
            return json.loads(compile_pack(self.root, profile=profile))['units']

        caller, writer = packet(script)
        self.assertEqual(caller['ops'][0]['value']['args'], [dict(type='BorrowedIntVector', bank='CELLS'), 3])
        self.assertIsNone(writer['params'][0]['default'])
        self.assertEqual(writer['ops'][0]['value']['dest']['indices'], [1])
        self.assertEqual([o['kind'] for o in writer['ops']], ['store'] * 3 + ['return'])
        packet(script.replace('#DIM MarkKey\n', '').replace('MarkKey', 'ARG'))
        single = script.replace('#DIM MarkKey\n', '').replace(',MarkKey', '').replace('MarkKey', '3')
        packet(single.replace('Stamp,Cells,3', 'Stamp,Cells'))
        for old, new in (('Cells,3\nCALL', 'Cells,2\nCALL'), ('Stamp,Cells', 'Stamp,Cells:0'),
                         ('Stamp,Cells', 'Stamp,FLAG'), ('CALL Stamp', 'JUMP Stamp'),
                         ('LineBuf:01', 'LineBuf:03'), ('CALL Stamp', 'TRYCALLFORM Sta%ARGS%'),
                         ('#DIM Cells', '#DIM DYNAMIC Cells'), ('LineBuf:1++', 'LineBuf:ARG++'),
                         ('LineBuf:1++', 'CALL Stamp,LineBuf,3'), ('= MarkKey', '= RAND:2'),
                         ('Stamp,Cells,3', 'Stamp,Cells,RAND:2')):
            with self.assertRaises(ValueError, msg=new):
                packet(script.replace(old, new))

    def test_ref_signature_allows_dynamic_locals(self):
        entry = self.root / 'locals.erb'
        profile = Profile.native_rules()
        script = ('@SYSTEM_TITLE\n#DIM Cells,3\nCALL Stamp,Cells,3\nRETURN Cells:1\n'
                  '@Stamp(LineBuf,MarkKey)\n#DIM REF LineBuf,0\n#DIM MarkKey\n'
                  '#DIM DYNAMIC Scratch, 3\n#DIM DYNAMIC CNT_CHARA\n'
                  'LineBuf:01 = MarkKey\nLineBuf:1++\nLineBuf = LineBuf:2\nRETURN LineBuf:1')

        def packet(text):
            entry.write_bytes(text.encode())
            return json.loads(compile_pack(self.root, profile=profile))['units']

        caller, writer = packet(script)
        self.assertEqual([p['default'] for p in writer['params']], [None, 0])
        self.assertEqual([o['kind'] for o in writer['ops']], ['store'] * 3 + ['return'])
        for old, new in (('LineBuf,MarkKey)', 'LineBuf:0,MarkKey)'),
                         ('#DIM DYNAMIC CNT_CHARA', '#DIM StaticExtra'),
                         ('LineBuf:01 = MarkKey', 'LineBuf:01 = RAND:2'),
                         ('#DIM DYNAMIC CNT_CHARA', '#DIM DYNAMIC REF LineBuf')):
            with self.assertRaises(ValueError, msg=new):
                packet(script.replace(old, new))

    def test_numbered_system_restart(self):
        from tools.n01.compiler import lower
        from tools.n01.pack import _pack
        from tools.n01.symbols import Symbols

        entry = self.root / 'relay.erb'
        one = 'IF Lap < 2\nRESTART\nENDIF'
        two = 'IF Lap > 0\n' + one + '\nENDIF'
        parts = [f'@{name}\n#DIM DYNAMIC Lap\nLap += 1\n{body}\nRETURN 1'
                 for name, body in [('COM7', one), ('COM_ABLE7', two), ('ABLUP7', two)]]
        raw = ('@SYSTEM_TITLE\nRETURN 0\n' + '\n'.join(parts)).encode()
        entry.write_bytes(raw)
        build = Session().build(self.root, Profile.native_rules(), native=True)
        units = json.loads(_pack(build))['units'][1:]
        self.assertEqual([u['name'] for u in units], ['COM7', 'COM_ABLE7', 'ABLUP7'])
        for unit in units:
            self.assertFalse(unit['params'])
            restart, = (o for o in unit['ops'] if o['kind'] == 'restart-procedure')
            self.assertIsNone(restart['value'])
            _, start, end = restart['at']
            self.assertEqual(raw[start:end], b'RESTART')
        draft = build.draft(entry.name)
        self.assertEqual(draft.count('重启过程'), 3)
        for before, after in [('COM7', 'SYSTEM_TITLE'), ('COM7', 'EVENTFIRST'), ('COM7', 'COM7(ARG)'),
                              (one, 'RESTART'), (one, 'SELECTCASE Lap\nCASE 1\nRESTART\nENDSELECT'),
                              ('RESTART', 'RESTART 1'), ('RETURN 1', 'REPEAT 1\nREND\nRETURN 1'),
                              ('RETURN 1', 'TRYCALL Bell\nRETURN 1'), ('RETURN 1', 'DEBUGPRINTL test\nRETURN 1'),
                              ('RETURN 1', 'SIF Lap\nGOTO Exit\n$Exit\nRETURN 1'),
                              ('#DIM DYNAMIC Lap', '#DIM REF Link\n#DIM DYNAMIC Lap'),
                              ('#DIM DYNAMIC Lap', '#FUNCTION\n#DIM DYNAMIC Lap')]:
            rejected, = lower(parts[0].replace(before, after).encode(), author=False,
                              symbols=Symbols(native=True), aliases={})
            self.assertTrue(rejected.issues, after)
        for bad in ('场景 COM7\n重启过程', draft.replace('重启过程', '重启过程 1', 1),
                    draft.replace('场景 COM7', '场景 COM7(ARG:0 = 0)', 1)):
            self.assertTrue(any(u.issues for u in lower(bad.encode(), author=True,
                                                       symbols=Symbols(native=True), aliases={})))

    def test_static_player_procedure(self):
        entry = self.root / 'turn.erb'
        profile = Profile.native_rules()
        direct = 'CALL Switch7,RAND:3'
        source = f'@SYSTEM_TITLE\n{direct}\nRETURN PLAYER\n@Switch7(PLAYER)\nRETURN PLAYER'
        entry.write_bytes(source.encode())
        caller, role = json.loads(compile_pack(self.root, profile=profile))['units']
        param, = role['params']
        self.assertIsNone(role['method'])
        self.assertIsNone(param['default'])
        self.assertEqual(param['dest'], dict(type='Slot', bank='PLAYER', indices=[0]))
        call, after = caller['ops']
        self.assertEqual(call['kind'], 'call')
        actual, = call['value']['args']
        self.assertEqual(actual['type'], 'Draw')
        self.assertEqual(after['value'], param['dest'])
        for bad in ('CALL Switch7', 'CALL Switch7,"x"', 'CALL Switch7,1,2', 'JUMP Switch7,1',
                    'TRYCALL Switch7,1', 'CALLFORM Switch7,1', 'CALLFORM Switch{ARG},1',
                    'TRYCALLFORM Switch{ARG}'):
            entry.write_bytes(source.replace(direct, bad).encode())
            with self.assertRaises(ValueError, msg=bad):
                compile_pack(self.root, profile=profile)
        for bad in ('(TARGET)', '(PLAYER=0)', '(PLAYER,ARG)', '(PLAYER)\n#DIM TurnKey',
                    '(PLAYER)\n#LOCALSIZE 2', '(PLAYER)\n#DIMS REF TurnKey'):
            entry.write_bytes(source.replace('(PLAYER)', bad).encode())
            with self.assertRaises(ValueError, msg=bad):
                compile_pack(self.root, profile=profile)

    def test_ir38_mandatory_target_and_compound_call(self):
        entry = self.root / 'route.erb'
        source = (b'@SYSTEM_TITLE\n; note ;#; IF TARGET == [[ignored]]\n'
                  b'CALLFORM Path_%RESULTS%_{ARG}(ARG,ARGS,1)\nRETURN Relay(7)\n'
                  b'@Path_East_1(ARG,ARGS,ARG:1)\nRETURN ARG\n@Relay(TARGET)\n#FUNCTION\nRETURNF TARGET')
        entry.write_bytes(source)
        profile = Profile.native_rules()
        units = json.loads(compile_pack(self.root, profile=profile))['units']
        self.assertEqual(units[0]['ops'][0]['kind'], 'call-compound-args')
        self.assertIsNone(units[-1]['params'][0]['default'])
        for before, after in ((b'Relay(7)', b'Relay()'), (b'(TARGET)', b'(TARGET=0)'),
                              (b'; note ;#;', b';#;'), (b'Path_East_1', b'Other_1')):
            entry.write_bytes(source.replace(before, after))
            with self.assertRaises(ValueError):
                compile_pack(self.root, profile=profile)

    def test_ir37_jump_catch_rejects_structural_retry(self):
        entry = self.root / 'again.erb'
        entry.write_bytes(b'@SYSTEM_TITLE\n$Again\nTRYCJUMPFORM Flower%ARGS%{ARG}(1)\n'
                          b'CATCH\nGOTO Again\nENDCATCH\nRETURN 0')
        with self.assertRaisesRegex(ValueError, 'unsupported-transfer'):
            compile_pack(self.root, profile=Profile.native_rules())

    def test_ir37_indexed_store_and_padded_suffix(self):
        entry = self.root / 'scene.erb'
        (self.root / 'table.erh').write_bytes(b'#DIM SAVEDATA TideMark, 12')
        source = b'''@SYSTEM_TITLE
#DIMS Memo
Memo '= @"%LOCALS,24,LEFT%" + "end" + "-" * 3
TideMark:Pick(ARG, "A") = 1
RETURN 0
@Pick(ARG, ARGS)
#FUNCTION
RETURNF ARG'''
        entry.write_bytes(source)
        profile = Profile.native_rules()
        draft = Session().build(self.root, profile).draft(entry.name)
        self.assertIn('TideMark:(pick(', draft)
        ops = json.loads(compile_pack(self.root, profile=profile))['units'][0]['ops']
        head, tail = ops[0]['value']['value']['fragments']
        self.assertEqual((head['width'], tail['args'][1]['op']), (24, '*'))
        self.assertEqual(ops[1]['value']['dest']['indices'][0]['value']['target'], 1)
        for before, after in ((b' = 1\n', b' += 1\n'), (b'Pick(ARG, "A")', b'Pick(RAND:4, "A")'),
                              (b'@Pick(ARG, ARGS)', b'@Pick(ARGS, ARGS:1)')):
            entry.write_bytes(source.replace(before, after))
            with self.assertRaises(ValueError):
                compile_pack(self.root, profile=profile)

    def test_mixed_ref_scalar_head_read(self):
        profile = Profile.native_rules()
        entry = self.root / 'cards.erb'
        source = ('@SYSTEM_TITLE\n#DIMS Deck,4\nRETURN DrawCard(Deck,4)\n'
                  '@DrawCard(Pile,CountLeft)\n#FUNCTION\n#DIMS REF Pile\n#DIM CountLeft\n'
                  'IF DropOne(Pile,2,CountLeft)\nRETURNF STRLENS(Pile) + TOINT(Pile)\nENDIF\n'
                  'IF DropOne(Pile,1,CountLeft)\nRETURNF CountLeft\nENDIF\nRETURNF 0\n'
                  '@DropOne(StackCards,CardIdx,Unspent)\n#FUNCTION\n#DIMS REF StackCards\n'
                  '#DIM CardIdx\n#DIM REF Unspent\nARRAYREMOVE StackCards,CardIdx,1\nUnspent--\nRETURNF 1')

        def operations(script):
            entry.write_bytes(script.encode())
            units = json.loads(compile_pack(self.root, profile=profile))['units']
            return [[(op['kind'], op['value']) for op in unit['ops']] for unit in units]

        implicit = operations(source)
        self.assertEqual(len(implicit), 3)
        self.assertEqual(implicit, operations(source.replace('(Pile)', '(Pile:0)')))
        for decrement in ('Unspent += -1', 'Unspent:0 -= (1)'):
            self.assertEqual(implicit, operations(source.replace('Unspent--', decrement)))
        for bad in ('Unspent:1 += -1', 'Unspent += -2', 'Unspent += -RAND:2', 'IF 1\nUnspent += -1\nENDIF'):
            with self.assertRaises(ValueError, msg=bad):
                operations(source.replace('Unspent--', bad))
        for bad in (source.replace('DropOne(Pile,2', 'DropOne(Pile:0,2'),
                    source.replace('STRLENS(Pile)', 'STRLENS(Pile:(RAND:2))'),
                    source.replace('RETURNF CountLeft', 'Pile:0 = changed\nRETURNF CountLeft')):
            with self.assertRaises(ValueError):
                operations(bad)

    def test_n0147_unreferenced_reader_index(self):
        entry = self.root / 'reader.erb'
        source = (b'@SYSTEM_TITLE\nRETURN 0\n@ReadPair(Bag, LeftNum)\n#FUNCTION\n#DIMS REF Bag\n#DIM LeftNum\n'
                  b'IF CutOne(Bag, 65535, LeftNum)\nRETURNF LeftNum\nENDIF\n'
                  b'IF CutOne(Bag, 1, LeftNum)\nRETURNF LeftNum\nENDIF\nRETURNF 0\n'
                  b'@CutOne(ItemsVec, OffsetNum, Remaining)\n#FUNCTION\n#DIMS REF ItemsVec\n#DIM OffsetNum\n'
                  b'#DIM REF Remaining\nARRAYREMOVE ItemsVec, OffsetNum, 1\nRemaining--\nRETURNF 1')
        entry.write_bytes(source)
        self.assertEqual(len(json.loads(compile_pack(self.root, profile=Profile.native_rules()))['units']), 3)
        entry.write_bytes(source.replace(b'65535', b'65536'))
        with self.assertRaises(ValueError):
            compile_pack(self.root, profile=Profile.native_rules())

    def test_n0141_read_only_debug_refs(self):
        from tools.n01.compiler import lower

        source, draft = self.root / 'source', self.root / 'draft'
        source.mkdir()
        draft.mkdir()
        profile = Profile.native_rules()
        entry = source / 'trace.erb'
        caller = ('@SYSTEM_TITLE\n#DIMS Coasts, 101\n#DIMS Routes, 101\n#DIM Scores, 101\n#DIM ChoiceKey\n'
                  'SELECTCASE ARGS\nCASE "bay"\n;#; CALLF TraceRow(Coasts, Routes, Scores, ChoiceKey)\nENDSELECT\n')
        header = ('@TraceRow(Front, Back, Points, RowKey)\n#FUNCTIONS\n#DIMS REF Front,0\n#DIMS REF Back\n'
                  '#DIM REF Points, 0\n#DIM REF RowKey\n#DIM CursorKey\n')
        body = ('DEBUGPRINTFORM %Front:RowKey%\nDEBUGPRINTFORML {RowKey}\nDEBUGPRINTFORM\n'
                'FOR CursorKey, 1, 100 + 1\nSIF !STRLENS(Front:CursorKey)\nBREAK\n'
                'DEBUGPRINTFORM {CursorKey}\nDEBUGPRINTFORM %Front:CursorKey%\nDEBUGPRINTFORM %Back:CursorKey%\n'
                'DEBUGPRINTFORM %Back:CursorKey%\nNEXT\nDEBUGPRINTFORML')
        entry.write_bytes((caller + header + body).encode())
        packet = json.loads(compile_pack(source, profile=profile))
        method = packet['units'][1]
        self.assertEqual([(d['name'], d['text']) for d in method['private'] if d['type'] == 'PrivateRef'],
                         [('Front', True), ('Back', True), ('Points', False), ('RowKey', False)])
        self.assertEqual([p['default'] for p in method['params']], [None] * 4)
        ops = method['ops']
        self.assertEqual([o['kind'] for o in ops], ['debug-format', 'debug-format-line', 'debug-format',
                         'for', 'if', 'break', 'end', *(['debug-format'] * 4), 'next', 'debug-format-line', 'return-text-method'])
        self.assertEqual((ops[2]['value'], ops[-2]['value'], ops[-1]['value']), ('', '', dict(type='Literal', text='')))
        build = Session().build(source, profile)
        story = build.draft(entry.name)
        self.assertIn('场景 TraceRow(Front, Back, Points, RowKey)', story)
        (draft / 'trace.story').write_text(story, encoding='utf-8')
        other = json.loads(compile_pack(draft, drafts=True, profile=profile))['units'][1]
        self.assertEqual([(o['kind'], o['value']) for o in ops], [(o['kind'], o['value']) for o in other['ops']])
        for bad in ('RowKey = 1', 'VARSET Points,1', 'VARSET Front', 'VARSET Points,1,0,3',
                    'ARRAYCOPY "Back","Front"', 'SPLIT "a",",",Front', 'ARRAYREMOVE Front,0,1',
                    'FOR RowKey,1,5\nNEXT', 'CALLF TraceRow(Front,Back,Points,RowKey)',
                    'DEBUGPRINTFORM %TraceRow(Front,Back,Points,RowKey)%', 'FLAG:1 = 1'):
            unit, = lower((header + bad).encode(), author=False, aliases={}, symbols=build.symbols)
            self.assertTrue(unit.issues, bad)
        for bad in ('Front:0', 'Front:0 = ""'):
            self.assertTrue(lower(story.replace('TraceRow(Front,', f'TraceRow({bad},').encode(),
                                  author=True, aliases={}, symbols=build.symbols)[1].issues)

    def test_ir47_local_array_bound(self):
        entry = self.root / 'edge.erb'
        profile = Profile.native_rules()
        script = b'@SYSTEM_TITLE\n#LOCALSIZE 2\nIF ISSKIP() ^^ 1\nRETURN SUMARRAY(LOCAL,0,2)\nENDIF\nRETURN 0'
        entry.write_bytes(script)
        ops = json.loads(compile_pack(self.root, profile=profile))['units'][0]['ops']
        self.assertEqual(ops[0]['value']['op'], '^^')
        self.assertEqual(ops[1]['value']['args'][-1], 2)
        entry.write_bytes(script.replace(b',0,2)', b',0,3)'))
        with self.assertRaisesRegex(ValueError, 'builtin-arguments'):
            compile_pack(self.root, profile=profile)

    def test_ir47_conditional_output_and_local_retries(self):
        profile = Profile.native_rules()
        src, draft = self.root / 'src', self.root / 'draft'
        src.mkdir()
        draft.mkdir()
        entry = src / 'gate.erb'
        raw = (b'@SYSTEM_TITLE\n;#; PRINTFORML  trace;{RAND:2}  \n;!; PRINTVL ;!;1, ;!;2\nCALL Menu\nQUIT\n'
               b'@Menu\n$Again\nTWAIT 10,0\nSIF ARG\nGOTO Done\nSIF LOCAL\nGOTO Again\n$Done\nRETURN 0\n'
               b'@Cycle\n$Retry\nREPEAT 2\nCONTINUE\nREND\n;!; SIF ARG\nGOTO Retry\nRETURN 0')
        entry.write_bytes(raw)
        units = json.loads(compile_pack(src, profile=profile))['units']
        start, menu, cycle = [u['ops'] for u in units]
        self.assertEqual([o['kind'] for o in start], ['debug-if', 'format', 'newline', 'debug-end',
                                                    'print-values-line', 'call', 'quit'])
        self.assertEqual(start[1]['value']['fragments'][::2], [' trace;', '  '])
        self.assertEqual(start[4]['value'], [1, 2])
        self.assertEqual([o['kind'] for o in menu], ['do', 'timed-wait', 'if', 'break', 'end', 'if',
                                                   'continue', 'end', 'break', 'loop', 'return'])
        self.assertEqual([o['value'] for o in cycle if o['kind'] == 'continue'], ['repeat', 'do'])
        (draft / 'gate.story').write_bytes(Session().build(src, profile).draft(entry.name).encode())
        restored = json.loads(compile_pack(draft, drafts=True, profile=profile))['units']
        for a, b in zip(units, restored, strict=True):
            self.assertEqual([(o['kind'], o['value']) for o in a['ops']], [(o['kind'], o['value']) for o in b['ops']])
        for bad in (b'SIF ARG\n;#; PRINTL trace\nWAIT', b'PRINTV 1;!;2', b'QUIT;1', b'TWAIT 1,2',
                    b'$Back\nREPEAT 2\nGOTO Back\nREND', b'$Back\nGOTO End\nGOTO Back\nIF ARG\n$End\nWAIT\nENDIF'):
            entry.write_bytes(b'@SYSTEM_TITLE\n' + bad + b'\nRETURN 0')
            with self.assertRaises(ValueError, msg=bad):
                compile_pack(src, profile=profile)

    def test_decimal_twin_rows_and_print_cell(self):
        from tools.n01.pack import _pack

        profile = Profile.native_rules()
        entry = self.root / 'rows.erb'
        tables = self.root / 'CSV'
        tables.mkdir()
        mapping = tables / '_Rename.csv'
        mapping.write_bytes(b'1,Dawn\n')
        (self.root / 'grid.erh').write_bytes(b'#DIM TideGrid,2,3\n#DIMS CHARADATA SAVEDATA Petal,3')
        raw = (b'@SYSTEM_TITLE\r\nSIF FLAG:1\r\n;[[Dawn]] note [[Dawn]]\r\n'
               b'TideGrid:[[Dawn]]:0 = TideGrid:[[Dawn]]:2\r\n'
               b'Petal:[[Dawn]]:1 = %Petal:[[Dawn]]:0%\r\n'
               b'PRINTFORML ; %Petal:[[Dawn]]:1% tail')
        entry.write_bytes(raw)
        build = Session().build(self.root, profile, native=True)
        ops = json.loads(_pack(build))['units'][0]['ops']
        self.assertEqual([op['kind'] for op in ops[1:]], ['store', 'end', 'text-store', 'format', 'newline'])
        self.assertEqual(ops[1]['value']['dest']['indices'], [1, 0])
        self.assertEqual(ops[1]['value']['value']['indices'], [1, 2])
        self.assertEqual(ops[3]['value']['value']['fragments'][0]['indices'], [1, 0])
        self.assertEqual(ops[4]['value']['fragments'], ['; ', ops[3]['value']['dest'], ' tail'])
        for op in ops:
            line, start, stop = op['at']
            self.assertEqual(raw[start:stop], raw.splitlines()[line - 1])
        self.assertNotIn('[[', build.draft(entry.name))
        for before, after in ((b'note [[Dawn]]', b'note [[Missing]]'), (b';[[Dawn]]', b';#;[[Dawn]]'),
                              (b'TideGrid:[[Dawn]]:2', b'TideGrid:[[Dawn]]:3'),
                              (b'Petal:[[Dawn]]:0', b'Petal:[[Dawn]]:3'),
                              (b'; %Petal:', b'; %TideGrid:'), (b'; %Petal:', b'; %UnknownGrid:'),
                              (b'; %Petal:', b'; [[Dawn]] %Petal:')):
            entry.write_bytes(raw.replace(before, after))
            with self.assertRaises(ValueError, msg=after):
                compile_pack(self.root, profile=profile)
        entry.write_bytes(raw)
        mapping.write_bytes(b'1,Dawn\n1,Dawn\n')
        with self.assertRaisesRegex(ValueError, 'rename'):
            compile_pack(self.root, profile=profile)

    def test_normal_case_fixed_cell_comparison(self):
        from tools.n01.pack import _pack

        profile = Profile.native_rules()
        entry = self.root / 'mark.erb'
        (self.root / 'grid.erh').write_bytes(b'#DIM TideGrid,2,3\n')
        raw = (b'@SYSTEM_TITLE\nSELECTCASE RAND:3\nCASE 2,TideGrid:1:2>=CFLAG:0:1,0\nRETURN 7\n'
               b'CASE EXP:0:0>=TideGrid:0:0\nRETURN 8\nCASEELSE\nRETURN 9\nENDSELECT')
        entry.write_bytes(raw)
        build = Session().build(self.root, profile, native=True)
        ops = json.loads(_pack(build))['units'][0]['ops']
        self.assertEqual([op['kind'] for op in ops],
                         ['select', 'case', 'return', 'case', 'return', 'default', 'return', 'end-select'])
        self.assertEqual(ops[1]['value'], [2, dict(type='Expr', op='>=', args=[
            dict(type='Slot', bank='TideGrid', indices=[1, 2]), dict(type='Slot', bank='CFLAG', indices=[0, 1])]), 0])
        self.assertIn('(TideGrid:1:2 >= CFLAG:0:1)', build.draft(entry.name))
        for before, after in ((b'RAND:3', b'ARGS'), (b'TideGrid:1:2', b'TideGrid:1:3'),
                              (b'CFLAG:0:1', b'CFLAG:ARG:1'), (b'CFLAG:0:1', b'UnknownGrid:0:1'),
                              (b'CFLAG:0:1', b'CSTR:0:1'), (b'EXP:0:0', b'EXP:2147483648:0')):
            entry.write_bytes(raw.replace(before, after))
            with self.assertRaises(ValueError, msg=after):
                compile_pack(self.root, profile=profile)

    def test_n0140_print_values_and_debug_cases(self):
        source, draft = self.root / 'source', self.root / 'draft'
        source.mkdir()
        draft.mkdir()
        profile = Profile.native_rules()
        entry = source / 'harbor.erb'
        probe = '\n@HarborProbe(ARG, ARG:1=2)\n#FUNCTION\nRETURNF ARG + ARG:1'
        script = ('@SYSTEM_TITLE\nSELECTCASE ARGS\nCASE "east"\n ;#; CALLF HarborProbe(1)\n'
                  "SIF ARG\nPRINTVW ' tide\\,;, ABL:1, ' / , ABL:PLAYER:2 * 3, 'end  \n"
                  'CASE "west"\n\t;#; CALLF HarborProbe(2)\nPRINTV CFLAG:0:2\n'
                  'PRINTVL "x,;\\t", HarborProbe(3, 4), "", ; tail\nENDSELECT')
        entry.write_bytes((script + probe).encode())
        ops = json.loads(compile_pack(source, profile=profile))['units'][0]['ops']
        guard = ['debug-if', 'call-method', 'debug-end']
        self.assertEqual([o['kind'] for o in ops], ['select', 'case', *guard, 'if', 'print-values-wait', 'end',
                         'case', *guard, 'print-values', 'print-values-line', 'end-select'])
        values = ops[6]['value']
        self.assertEqual([v['text'] for v in values[::2]], [' tide,;', ' / ', 'end  '])
        self.assertEqual((values[1]['indices'], values[3]['op']), (['TARGET', 1], '*'))
        self.assertEqual([v.get('text', v.get('args')) for v in ops[13]['value']], ['x,;\t', [3, 4], ''])
        story = Session().build(source, profile).draft(entry.name)
        (draft / 'harbor.story').write_text(story, encoding='utf-8')
        other = json.loads(compile_pack(draft, drafts=True, profile=profile))['units'][0]['ops']
        self.assertEqual([(o['kind'], o['value']) for o in ops], [(o['kind'], o['value']) for o in other])
        debug = ';#; CALLF HarborProbe(1)'
        for bad in ('PRINTV', 'PRINTV ,1', 'PRINTVL 1,,2', 'PRINTV 1,,', "PRINTV 'tail\\", 'PRINTV "open',
                    'PRINTV ' + '1,' * 257, 'PRINTV 1 ;#; ,2', 'SELECTCASE ARG\n' + debug + '\nENDSELECT',
                    'SELECTCASE ARG\nCASE 1\nSIF ARG\n' + debug + '\nWAIT\nENDSELECT',
                    'SELECTCASE ARG\nCASE 1\nIF ARG\n' + debug + '\nENDIF\nENDSELECT'):
            entry.write_bytes(('@SYSTEM_TITLE\n' + bad + probe).encode())
            with self.assertRaises(ValueError, msg=bad):
                compile_pack(source, profile=profile)

    def test_n0140_required_call_form(self):
        source, draft = self.root / 'source', self.root / 'draft'
        source.mkdir()
        draft.mkdir()
        profile = Profile.native_rules()
        entry = source / 'ferry.erb'
        call = '@SYSTEM_TITLE\nCALLFORM Ferry{ARG}, LOCAL, "x,y"\n'
        targets = '@Ferry1(ARG,ARGS)\nWAIT\n@Ferry2(ARG,ARGS)\nRETURN 1'
        entry.write_bytes((call + targets).encode())
        op, = json.loads(compile_pack(source, profile=profile))['units'][0]['ops']
        self.assertEqual((op['kind'], op['value']['type']), ('call-form-args', 'FormCall'))
        self.assertEqual(op['value']['args'], [dict(type='Slot', bank='LOCAL', indices=[0]),
                                              dict(type='Literal', text='x,y')])
        story = Session().build(source, profile).draft(entry.name)
        self.assertIn('插值调用 Ferry{ARG:0}', story)
        (draft / 'ferry.story').write_text(story, encoding='utf-8')
        other, = json.loads(compile_pack(draft, drafts=True, profile=profile))['units'][0]['ops']
        self.assertEqual((other['kind'], other['value']), (op['kind'], op['value']))
        for body, error in (('', 'unresolved-call'), ('@Ferry01(ARG,ARGS)\nWAIT', 'unresolved-call'),
                            ('@Ferry9223372036854775808(ARG,ARGS)\nWAIT', 'unresolved-call'),
                            (targets.replace('Ferry2(ARG,ARGS)', 'Ferry2(ARG)'), 'arity'),
                            (targets.replace('Ferry2(ARG,ARGS)', 'Ferry2(ARG,ARG:1)'), 'argument-type')):
            entry.write_bytes((call + body).encode())
            with self.assertRaisesRegex(ValueError, error):
                compile_pack(source, profile=profile)
        for bad in ('Ferry{ARG}', 'Ferry{ARG}()', 'Ferry%ARGS%,1', '{ARG},1', 'Ferry{ARG}{LOCAL},1'):
            entry.write_bytes(('@SYSTEM_TITLE\nCALLFORM ' + bad + '\n' + targets).encode())
            with self.assertRaises(ValueError, msg=bad):
                compile_pack(source, profile=profile)

    def test_n0139_bound_character_axes(self):
        source, draft = self.root / 'source', self.root / 'draft'
        source.mkdir()
        draft.mkdir()
        profile = Profile.native_rules()
        entry = source / 'delta.erb'
        methods = ('\n@TideAxis(ARG, ARG:1=4)\n#FUNCTION\nRETURNF ARG + ARG:1'
                   '\n@TideStep(ARG=2)\n#FUNCTION\nFLAG:1 += 1\nRETURNF ARG')
        body = ('#DIM Grid, 26, 201\nEXP:PLAYER:(TideAxis(TideStep()) + 1) += 1\nEXP:(TideStep()):3 -= TideStep()\n'
                'EXP:(TideStep()) += 2\nSTAIN:1 |= STAIN:ARG:2\nSTAIN:0:2 &= 7\nSTAIN:ARG:3 ^= 4\n'
                'CFLAG:ARG:1 += TideStep()\nEXP:ARG:0 += TideStep()\nCFLAG:ARG:1 += 1\n'
                'Grid:(LOCAL:1):(ARG:0) = 73\nFLAG:ARG |= 1\nLOCAL:1 |= TideStep()\nRETURN Grid:(LOCAL:1):(ARG:0)')
        entry.write_bytes(('@SYSTEM_TITLE\n' + body + methods).encode())
        ops = json.loads(compile_pack(source, profile=profile))['units'][0]['ops']
        self.assertEqual([o['kind'] for o in ops], ['character-update'] * 8 + ['store', 'store', 'character-update', 'character-update', 'return'])
        axis = ops[0]['value']['dest']['indices'][1]['value']['args'][0]
        step = dict(type='Method', name='tidestep', args=[2], target=2)
        self.assertEqual(axis, dict(type='Method', name='tideaxis', args=[step, 4], target=1))
        self.assertEqual(ops[1]['value']['dest']['indices'][0]['value'], step)
        self.assertEqual(ops[2]['value']['dest']['indices'][0], 'TARGET')
        self.assertEqual([o['value']['operator'] for o in ops[3:6]], ['|=', '&=', '^='])
        story = Session().build(source, profile).draft(entry.name)
        (draft / 'delta.story').write_text(story, encoding='utf-8')
        other = json.loads(compile_pack(draft, drafts=True, profile=profile))['units'][0]['ops']
        self.assertEqual([(o['kind'], o['value']) for o in ops], [(o['kind'], o['value']) for o in other])
        for bad in ('#DIM Grid, 2, 3\nRETURN Grid:1:3', '#DIM Grid, 2, 3\nRETURN Grid:(TideStep()):0',
                    '#DIM Grid, 1001, 1000', '#DIM Grid, 2, 3\nVARSET Grid',
                    'EXP:(TideStep()) = 1', 'EXP:(TideStep()) *= 1', 'TIMES EXP:(TideStep()), 1.0',
                    'EXP:(CFLAG:TARGET:(TideStep())):0 += 1', 'EXP:0:(TideStep(CFLAG:TARGET:(TideStep()))) += 1',
                    'EXP:(TideStep() + RAND:2) += 1', 'EXP:(TideStep(1,2)) += 1',
                    'FLAG:(TideStep()) |= 1', 'FLAG:ARG |= TideStep()',
                    'ABL:TARGET:1000000 |= 1', 'FLAG:(1000000) |= 1', 'RETURN SUMCARRAY(CFLAG:TARGET:1000000)',
                    'STAIN:(TideStep()) |= 1', 'CFLAG:ARG:ARGS += TideStep()', 'FLAG:ARG += TideStep()'):
            entry.write_bytes(('@SYSTEM_TITLE\n' + bad + methods).encode())
            with self.assertRaises(ValueError, msg=bad):
                compile_pack(source, profile=profile)

    def test_n0138_times_and_closed_for_exits(self):
        source, draft = self.root / 'source', self.root / 'draft'
        source.mkdir()
        draft.mkdir()
        profile = Profile.native_rules()
        entry = source / 'tide.erb'
        loop = 'FOR LOCAL, 0, 2\nSIF LOCAL\nCONTINUE\nNEXT\n'
        jump = 'IF ARG\nGOTO Shore\nENDIF\n'
        entry.write_bytes(('@SYSTEM_TITLE\nSELECTCASE CSVCALLNAME(7)\nCASE "bay"\n'
                           'SIF ARG\nGOTO Reef\nWAIT\n$Reef\nIF LOCAL\nTIMES FLAG:ARG, -0.2500\nENDIF\n'
                           + loop + 'ENDSELECT\n@Passage\nSELECTCASE ARG\nCASE 1\n'
                           + jump + loop + jump + '$Shore\nRETURN 1\nENDSELECT').encode())
        units = json.loads(compile_pack(source, profile=profile))['units']
        first, second = (u['ops'] for u in units)
        self.assertEqual(first[0]['value'], dict(type='Builtin', name='CSVCALLNAME', args=[7]))
        self.assertEqual(first[1]['value'], [dict(type='Literal', text='bay')])
        times, = (op['value'] for op in first if op['kind'] == 'times')
        self.assertEqual(times, [dict(type='Slot', bank='FLAG', indices=['ARG']), '-0.2500'])

        def flow(ops):
            return [(o['kind'], o['value']) for o in ops if o['kind'] in ('break', 'continue', 'loop')]

        self.assertEqual(flow(first), [('break', 'do'), ('loop', 0), ('continue', 'for')])
        self.assertEqual(flow(second), [('break', 'do'), ('continue', 'for'), ('break', 'do'), ('loop', 0)])
        story = Session().build(source, profile).draft(entry.name)
        self.assertIn('倍率写入 FLAG:ARG, -0.2500', story)
        (draft / 'tide.story').write_text(story, encoding='utf-8')
        other = json.loads(compile_pack(draft, drafts=True, profile=profile))['units']
        for a, b in zip(units, other, strict=True):
            self.assertEqual([(o['kind'], o['value']) for o in a['ops']], [(o['kind'], o['value']) for o in b['ops']])
        for bad in ('TIMES FLAG, 01.0', 'TIMES FLAG, 1e2', 'TIMES ARGS, 1.0', 'TIMES FLAG:(RAND:2), 1.0',
                    jump + loop.replace('NEXT', '$Shore\nNEXT'), loop.replace('NEXT', jump + 'NEXT') + '$Shore\nWAIT',
                    jump + loop + 'CASE 2\n$Shore\nWAIT', jump + 'REPEAT 2\nCONTINUE\nREND\n$Shore\nWAIT'):
            entry.write_bytes(('@SYSTEM_TITLE\nSELECTCASE ARG\nCASE 1\n' + bad + '\nENDSELECT').encode())
            with self.assertRaises(ValueError, msg=bad):
                compile_pack(source, profile=profile)

    def test_n0137_initialized_power_and_character_updates(self):
        source, draft = self.root / 'source', self.root / 'draft'
        source.mkdir()
        draft.mkdir()
        profile = Profile.native_rules()
        entry = source / 'scale.erb'
        script = ('@SYSTEM_TITLE\n#DIM Factors = 2, -3\n#DIM STATIC ScratchPad, 3 = 0\n'
                  'SELECTCASE ARG\nCASE ScaleStep()\nPOWER ScratchPad:1, Factors + 1, ScaleStep()\n'
                  'SOURCE:TARGET:1 += ScaleStep()\nBASE:ARG:2 -= ScaleStep()\nSOURCE:(0):(1) += ScaleStep()\nENDSELECT\n'
                  '@ScaleStep(ARG=-3,ARGS="north")\n#FUNCTION\nRETURNF ARG')
        entry.write_bytes(script.encode())
        unit = json.loads(compile_pack(source, profile=profile))['units'][0]
        self.assertEqual([(d['size'], d['initial']) for d in unit['private']], [(2, [2, -3]), (3, [0])])
        ops = unit['ops']
        self.assertEqual([op['kind'] for op in ops[1:5]], ['case', 'power', 'character-update', 'character-update'])
        self.assertEqual((ops[5]['kind'], ops[5]['value']['dest']['indices']), ('store', [0, 1]))
        method, = ops[1]['value']
        self.assertEqual((method['type'], method['target'], len(method['args'])), ('Method', 1, 2))
        dest, base, exponent = ops[2]['value']
        self.assertEqual((dest['indices'], base['op'], exponent), ([1], '+', method))
        story = Session().build(source, profile).draft(entry.name)
        (draft / 'scale.story').write_text(story, encoding='utf-8')
        other = json.loads(compile_pack(draft, drafts=True, profile=profile))['units'][0]
        self.assertEqual([(o['kind'], o['value']) for o in ops], [(o['kind'], o['value']) for o in other['ops']])
        self.assertEqual([d['initial'] for d in other['private']], [[2, -3], [0]])
        altered = story.replace('取值 scalestep((-3),', '取值 scalestep((-4),')
        (draft / 'scale.story').write_text(altered, encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'case-defaults'):
            compile_pack(draft, drafts=True, profile=profile)
        for old, bad in (('CASE ScaleStep()', 'CASE ScaleStep(1)'), ('#FUNCTION\nRETURNF ARG', '#FUNCTIONS\nRETURNF ARGS'),
                         ('Factors = 2, -3', 'Factors, 1 = 2, -3'), ('Factors = 2, -3', 'Factors = ARG'),
                         ('ScratchPad:1,', 'ScratchPad:3,'), ('Factors + 1', 'ARGS'),
                         ('SOURCE:TARGET:1', 'FLAG:ARG'), ('BASE:ARG:2', 'BASE:ARG:ARGS'),
                         ('BASE:ARG:2 -=', 'BASE:ARG:2 *='), ('@ScaleStep(ARG=-3,ARGS="north")',
                         '@ScaleStep(SeedCell)\n#DIM SeedCell = 1')):
            entry.write_bytes(script.replace(old, bad).encode())
            with self.assertRaises(ValueError, msg=bad):
                compile_pack(source, profile=profile)

    def test_n0136_live_range_and_same_arm_forward(self):
        from tools.n01.terms import calls

        source, draft = self.root / 'source', self.root / 'draft'
        source.mkdir()
        draft.mkdir()
        profile = Profile.native_rules()
        (source / 'band.erh').write_bytes(b'#DIM SAVEDATA BandLimit')
        entry = source / 'band.erb'
        entry.write_bytes(b'@SYSTEM_TITLE\nFOR LOCAL, 0, 1\nNEXT\nSELECTCASE ARG\n'
                          b'CASE BandStart() TO BandLimit - 1\nGOTO Found\nWAIT\n$Found\nRETURN 1\n'
                          b'CASEELSE\nRETURN 0\nENDSELECT\n@BandStart\n#FUNCTION\nRETURNF 2')
        ops = json.loads(compile_pack(source, profile=profile))['units'][0]['ops']
        interval, = ops[3]['value']
        self.assertEqual(interval['type'], 'Inclusive')
        self.assertEqual(interval['low'], dict(type='Method', name='bandstart', args=[], target=1))
        self.assertEqual(interval['high'], dict(type='Expr', op='-', args=[
            dict(type='Slot', bank='BandLimit', indices=[0]), 1]))
        self.assertEqual((ops[4]['kind'], ops[4]['value']), ('forward', 6))
        build = Session().build(source, profile)
        self.assertEqual([c.name for c in calls(build.files[entry.name][0].ops[3].value)], ['bandstart'])
        (draft / 'band.erh').write_text(build.shared_header(), encoding='utf-8')
        story = build.draft(entry.name)
        copy = draft / 'band.story'
        copy.write_text(story, encoding='utf-8')
        other = json.loads(compile_pack(draft, profile=profile, drafts=True))['units'][0]['ops']
        self.assertEqual([(o['kind'], o['value']) for o in ops], [(o['kind'], o['value']) for o in other])
        copy.write_text(story.replace('前跳 6', '前跳 8'), encoding='utf-8')
        with self.assertRaises(ValueError):  # forged destination in CASEELSE
            compile_pack(draft, profile=profile, drafts=True)
        for bad in ('SELECTCASE ARG\nCASE ARGS TO BandLimit\nWAIT\nENDSELECT',
                    'SELECTCASE ARG\nCASE 1 TO BandLimit TO 3\nWAIT\nENDSELECT',
                    'GOTO Tail\nFOR LOCAL, 0, 1\nNEXT\n$Tail\nWAIT',
                    'FOR LOCAL, 0, 1\nNEXT\nIF ARG\nGOTO Tail\nELSE\n$Tail\nWAIT\nENDIF',
                    'FOR LOCAL, 0, 1\nNEXT\nGOTO Tail\nIF ARG\n$Tail\nWAIT\nENDIF'):
            entry.write_bytes(('@SYSTEM_TITLE\n' + bad).encode())
            with self.assertRaises(ValueError, msg=bad):
                compile_pack(source, profile=profile)

    def test_tcvar_live_private_column(self):
        from tools.n01.pack import _pack

        profile = Profile.native_rules()
        entry = self.root / 'tide.erb'
        raw = (b'@SYSTEM_TITLE\nCALL TideMark,0\n@TideMark(ARG)\n#DIM TideRow,2\n#DIMS TideKey,2\n'
               b'TideRow = ARG\nTideKey = Ebb\nTCVAR:ARG:TideKey = 13\n'
               b'TideKey = Flood\nTCVAR:TideRow:TideKey = ARG:0 + 4\nRETURN 0')
        entry.write_bytes(raw)
        build = Session().build(self.root, profile, native=True)
        _, unit = json.loads(_pack(build))['units']
        stores = [op for op in unit['ops'] if op['kind'] == 'store' and op['value']['dest']['bank'] == 'TCVAR']
        self.assertEqual([op['at'][0] for op in stores], [8, 10])
        for op, actor in zip(stores, ('ARG', dict(type='Index', value=dict(type='Slot', bank='TIDEROW', indices=[0])))):
            line, start, end = op['at']
            self.assertEqual(raw[start:end], raw.splitlines()[line - 1])
            self.assertEqual(op['value']['dest']['indices'], [actor,
                dict(type='KeywordIndex', value=dict(type='Slot', bank='TideKey', indices=[0]))])
        self.assertIn('TCVAR:(TIDEROW:0):(TideKey:0)', build.draft(entry.name))
        for old, new in ((b'ARG:TideKey =', b'ARG:TideKey +='), (b'ARG:TideKey', b'TARGET:TideKey'),
                         (b'ARG:TideKey', b'ARG:tidekey'), (b'ARG:TideKey', b'ARG:(TideKey:2)'),
                         (b'TideRow:TideKey', b'TideKey:TideKey'), (b'TideRow:TideKey', b'(TideRow:2):TideKey'),
                         (b'RETURN 0', b'RETURN TCVAR:ARG:TideKey'),
                         (b'RETURN 0', b'RETURN 0\n@OuterBay\nTCVAR:ARG:TideKey = 1')):
            entry.write_bytes(raw.replace(old, new))
            with self.assertRaises(ValueError, msg=new):
                compile_pack(self.root, profile=profile)

    def test_n0135_debug_and_bound_try_forms(self):
        source, draft = self.root / 'source', self.root / 'draft'
        source.mkdir()
        draft.mkdir()
        profile = Profile.native_rules()
        (source / 'CSV').mkdir()
        (source / 'CSV/_Rename.csv').write_bytes(b'2,Dawn\n3,Noon')
        (source / 'limits.erh').write_bytes(b'#DIM CONST Frost = -3')
        entry = source / 'garden.erb'
        script = ('@SYSTEM_TITLE\nLOCAL = CURRENTREDRAW()\nREDRAW 1\n'
                  '[IF_DEBUG]\nIF GROUPMATCH(ARG,[[Dawn]],[[Noon]])\n'
                  'DEBUGPRINTFORML  \u3000 note;{Signal(2)}\nELSE\nDEBUGPRINTFORML plain\nENDIF\n[ENDIF]\n'
                  'TRYCALLFORM Petal{Signal(1)}(Signal(3), "east,west")\n'
                  'TRYCCALLFORM Petal{TARGET}, TARGET, "blue"\nCATCH\nREDRAW LOCAL\nENDCATCH\n'
                  'TRYCALLFORM Empty{ARG}\nTRYCALLFORM Missing{ARG}(RAND:4)\n'
                  '@Petal1(ARG,ARGS,ARG:1=3)\nRETURN ARG\n@Petal2(ARG,ARGS,ARG:1=5)\nRETURN ARG\n'
                  '@Signal(ARG,ARG:1=7)\n#FUNCTION\nRETURNF ARG\n'
                  '@Wind\nSELECTCASE ARG\nCASE [[Dawn]], Frost\nRETURN Frost\nENDSELECT\n'
                  'FLAG:ARGS = TALENT:TARGET:(ARGS)\nRETURN CFLAG:ARG:ARGS')
        entry.write_text(script, encoding='utf-8')
        packet = json.loads(compile_pack(source, profile=profile))
        self.assertEqual((packet['compiler'], packet['ir']), ('n01.77', 66))
        ops = packet['units'][0]['ops']
        self.assertEqual([op['kind'] for op in ops], ['store', 'redraw', 'debug-if', 'if', 'debug-format-line',
                         'else', 'debug-format-line', 'end', 'debug-end', 'try-form-args', 'try-catch-form-args',
                         'catch', 'redraw', 'end-catch', 'try-form', 'try-form-args'])
        self.assertEqual(ops[0]['value']['value'], dict(type='Builtin', name='CURRENTREDRAW', args=[]))
        self.assertIsNone(ops[2]['value'])
        self.assertIsNone(ops[8]['value'])
        self.assertEqual(ops[3]['value']['args'][1:], [2, 3])
        self.assertEqual(ops[4]['value']['fragments'][0], 'note;')
        self.assertEqual(ops[6]['value'], 'plain')
        value = ops[9]['value']
        self.assertEqual((value['type'], len(value['args'])), ('FormCall', 2))
        self.assertEqual(value['form']['fragments'][1]['args'], [1, 7])
        self.assertEqual(value['args'][0]['args'], [3, 7])
        self.assertEqual(value['args'][1]['text'], 'east,west')
        self.assertEqual(ops[-1]['value']['args'][0]['type'], 'Draw')
        self.assertEqual(packet['units'][-1]['ops'][1]['value'], [2, -3])
        self.assertEqual(packet['units'][-1]['ops'][2]['value'], dict(type='Expr', op='-', args=[3]))
        store, ret = packet['units'][-1]['ops'][-2:]
        for slot in (store['value']['dest'], store['value']['value'], ret['value']):
            self.assertEqual(slot['indices'][-1], dict(type='KeywordIndex', value=dict(type='Slot', bank='ARGS', indices=[0])))
        build = Session().build(source, profile)
        (draft / 'garden.story').write_text(build.draft(entry.name), encoding='utf-8')
        other = json.loads(compile_pack(draft, drafts=True, profile=profile))
        for a, b in zip(packet['units'], other['units'], strict=True):
            self.assertEqual([(o['kind'], o['value']) for o in a['ops']], [(o['kind'], o['value']) for o in b['ops']])
        self.assertTrue(Session().build(source).files[entry.name][0].issues)
        for bad in ('SIF 1\n[IF_DEBUG]\nWAIT\n[ENDIF]', '[IF_DEBUG]\nSIF 1\n[ENDIF]\nWAIT',
                    '[IF_DEBUG]\nIF 1\n[ENDIF]\nENDIF', '[IF_DEBUG]\n[ELSE]\n[ENDIF]',
                    '[IF_DEBUG]\n$Here\n[ENDIF]\nGOTO Here', '[IF_DEBUG]\n@Hidden\nWAIT\n[ENDIF]',
                    '[IF_DEBUG]\n[SKIPSTART]\nWAIT\n[SKIPEND]\n[ENDIF]', 'DEBUGPRINTFORML;lost',
                    'REDRAW;1', 'REDRAW "bad"', 'REDRAW CURRENTREDRAW(1)',
                    'RETURN TALENT:(ARGS):1', 'RETURN CFLAG:TARGET:(ARGS + ARGS)',
                    'TRYCALLFORM Leaf{ARG}(1,,2)', 'TRYCCALLFORM Leaf{ARG}(1)\nCATCH',
                    'SIF GROUPMATCH(ARG,[[Dawn]],[[Unknown]])\nWAIT'):
            entry.write_text('@SYSTEM_TITLE\n' + bad, encoding='utf-8')
            with self.assertRaises(ValueError, msg=bad):
                compile_pack(source, profile=profile)
        for target, code in (('@Petal2(ARG)\nWAIT', 'arity'), ('@Petal2(ARG,ARG:1)\nWAIT', 'argument-type'),
                             ('@Petal2(ARG,ARGS)\nUNKNOWN', 'callee'), ('@Petal2(ARG,ARGS)\nWAIT\n@petal2\nWAIT', 'dynamic-coverage')):
            entry.write_text('@SYSTEM_TITLE\nTRYCALLFORM Petal{ARG}(1, "ok")\n@Petal1(ARG,ARGS)\nWAIT\n'
                             + target, encoding='utf-8')
            unit = Session().build(source, profile).files[entry.name][0]
            self.assertIn(code, {issue.code for issue in unit.issues})

    def test_draft_header_retains_resolved_registration_order(self):
        from dataclasses import replace
        from tools.n01.batch import _resolve_const_vectors
        from tools.n01.symbols import Symbols

        profile = Profile.native_rules()
        source, draft = self.root / 'source', self.root / 'draft'
        source.mkdir()
        draft.mkdir()
        (source / 'mix.erh').write_bytes(
            b'#DIM SAVEDATA InkSeed = 5\n#DIM CONST InkWidths,2 = 4,-3\n'
            b'#DIMS CHARADATA SAVEDATA InkPage,InkWidths\n#DIM InkGrid,2,3\n'
            b'#DIM CONST InkMarks,2 = 6,0\n#DIMS CHARADATA SAVEDATA InkNote,InkCount\n'
            b'#DIM CHARADATA SAVEDATA InkTone,2\n#DIM CONST InkCount = 3\n')
        entry = source / 'mix.erb'
        entry.write_bytes(b'@SYSTEM_TITLE\nRETURN InkWidths:1')
        build = Session().build(source, profile, native=True)
        rows = list(build.symbols.shared.values())
        self.assertEqual([(d.name, d.line) for d in rows], [('InkSeed', 1), ('InkGrid', 4), ('InkTone', 7),
                                                            ('InkWidths', 2), ('InkMarks', 5), ('InkPage', 3), ('InkNote', 6)])
        text = build.shared_header()
        self.assertEqual(text, '#DIM SAVEDATA InkSeed = 5\n#DIM InkGrid, 2, 3\n#DIM CHARADATA SAVEDATA InkTone, 2\n'
                               '#DIM CONST InkWidths, 2 = 4, -3\n#DIM CONST InkMarks, 2 = 6, 0\n'
                               '#DIMS CHARADATA SAVEDATA InkPage, 4\n#DIMS CHARADATA SAVEDATA InkNote, 3\n')
        (draft / 'mix.erh').write_bytes(text.encode())
        (draft / 'mix.story').write_bytes(build.draft(entry.name).encode())
        copy = Session().build(draft, profile, drafts=True, native=True)
        expected = [replace(d, source=0, line=i) for i, d in enumerate(rows, 1)]
        self.assertFalse(copy.symbols.const_vectors or copy.symbols.saved_text_rows)
        self.assertEqual(list(copy.symbols.shared.values()), expected)
        self.assertEqual(copy.shared_header(), text)

        def read(header):
            scope = Symbols(native=True, macro_names=set())
            scope.header('mix.erh', header.encode(), strict=True)
            _resolve_const_vectors(scope, strict=True, draft_header=True)
            self.assertFalse(scope.const_vectors)
            return list(scope.shared.values())

        self.assertEqual(read(text), expected)
        for bad in (text.replace('InkMarks, 2', 'InkMarks, 3'), text.replace('6, 0', 'InkWidths, 0'),
                    text.replace('InkMarks', 'InkGrid')):
            with self.assertRaises(ValueError):
                read(bad)

    def test_character_saved_text_named_extent(self):
        from tools.n01.pack import _pack

        profile = Profile.native_rules()
        header = self.root / 'ink.erh'
        entry = self.root / 'ink.erb'
        declarations = (b'#DIMS CHARADATA SAVEDATA PageInk,LeafCount\n'
                        b'#DIMS SAVEDATA CHARADATA MarginInk,Widths\n'
                        b'#DIM CONST LeafCount = 3\n#DIM CONST Widths,2 = 4,1')
        raw = (b'@SYSTEM_TITLE\nPageInk:0:0 = first\nPageInk:1:1 = second\nPageInk:1:2 = last\n'
               b'MarginInk:1:3 = text\nPRINTFORML %MarginInk:1:3%\n'
               b'MarginInk:0:1 = blue\nPRINTFORML %MarginInk:0:1%')
        header.write_bytes(declarations)
        entry.write_bytes(raw)
        build = Session().build(self.root, profile, native=True)
        packet = json.loads(_pack(build))
        rows = [d for d in packet['shared'] if d['chara']]
        for d, (name, width, line) in zip(rows, [('PageInk', 3, 1), ('MarginInk', 4, 2)], strict=True):
            self.assertEqual(packet['sources'][d['source']]['path'], header.name)
            self.assertEqual(d, dict(name=name, kind='str', size=width, save=True, chara=True,
                                     second=None, source=d['source'], line=line))
        ops = packet['units'][0]['ops']
        self.assertEqual([o['kind'] for o in ops].count('text-store'), 5)
        for i in (3, 6):  # PRINTFORML emits format, newline.
            self.assertEqual(ops[i + 1]['value']['fragments'], [ops[i]['value']['dest']])
        for op in ops:
            line, begin, end = op['at']
            self.assertEqual(raw[begin:end].strip(), raw.splitlines()[line - 1])
        self.assertIn('#DIMS CHARADATA SAVEDATA MarginInk, 4\n', build.shared_header())
        self.assertIn('MarginInk:1:3', build.draft(entry.name))
        for replacement in (b'#DEFINE LeafCount 3', b'#DIM LeafCount = 3', b'#DIM CONST LeafCount = 0',
                            b'#DIM CONST LeafCount = 65537', b'#DIM CONST leafCount = 3',
                            b'#DIM CONST LeafCount = 3\n#DIM pageink'):
            header.write_bytes(declarations.replace(b'#DIM CONST LeafCount = 3', replacement))
            with self.assertRaises(ValueError, msg=replacement):
                compile_pack(self.root, profile=profile)
        header.write_bytes(declarations)
        for bad in (b'PageInk:2147483648:0 = bad', b'PRINTFORML %PageInk:0:3%', b'RETURN MarginInk:1:0'):
            entry.write_bytes(b'@SYSTEM_TITLE\n' + bad)
            with self.assertRaises(ValueError, msg=bad):
                compile_pack(self.root, profile=profile)

    def test_n0134_character_shared_and_exact_constant(self):
        source, draft = self.root / 'source', self.root / 'draft'
        source.mkdir()
        draft.mkdir()
        profile = Profile.native_rules()
        header = source / 'garden.erh'
        declarations = ('#DIMS CHARADATA SAVEDATA Petal, 3\n#DIM CHARADATA Dew, 2\n'
                        '#DIM Plain, 2\n#DIM CONST 星×海 = 7\n')
        header.write_text(declarations, encoding='utf-8')
        entry = source / 'garden.erb'
        entry.write_text('''@SYSTEM_TITLE
#DIM Owner
#DIM Leaf
#DIMS Note
Owner = ARG
Leaf = 1
Petal:Owner:Leaf = red;blue
Note = %Petal:Owner:Leaf%
SELECTCASE Petal:Owner:Leaf
CASE "red;blue", "sun"
PRINTFORML %Petal:Owner:Leaf%
ENDSELECT
Dew:Owner:Leaf = Choose(1)
Petal:ARG:2 += "!"
@Choose(ARG)
#FUNCTION
RETURNF 星×海 + ARG''', encoding='utf-8')
        packet = json.loads(compile_pack(source, profile=profile))
        self.assertEqual([(d['kind'], d['chara'], d['size'], d['save'], d['second']) for d in packet['shared']],
                         [('str', True, 3, True, None), ('int', True, 2, False, None), ('int', False, 2, False, None)])
        ops = packet['units'][0]['ops']
        dest = ops[2]['value']['dest']
        self.assertEqual((dest['type'], dest['bank']), ('Slot', 'Petal'))
        self.assertEqual([i['value']['bank'].upper() for i in dest['indices']], ['OWNER', 'LEAF'])
        self.assertEqual(ops[3]['value']['value']['fragments'], [dest])
        self.assertEqual(ops[4]['value'], dest)
        self.assertEqual(ops[6]['value']['fragments'], [dest])
        self.assertEqual(packet['units'][1]['ops'][0]['value']['args'][0], 7)
        build = Session().build(source, profile)
        self.assertEqual(build.shared_header(), declarations.partition('#DIM CONST')[0])
        (draft / header.name).write_text(build.shared_header(), encoding='utf-8')
        (draft / 'garden.story').write_text(build.draft(entry.name), encoding='utf-8')
        other = json.loads(compile_pack(draft, drafts=True, profile=profile))
        # The .story sorts after .erh, whereas .erb precedes it. Compare the
        # referenced header, not the snapshot-relative source number.
        def declarations_by_source(pack):
            return [d | {'source': pack['sources'][d['source']]['path']} for d in pack['shared']]

        self.assertEqual(declarations_by_source(other), declarations_by_source(packet))
        for a, b in zip(packet['units'], other['units'], strict=True):
            self.assertEqual([(v['kind'], v['value']) for v in a['ops']], [(v['kind'], v['value']) for v in b['ops']])
        self.assertTrue(Session().build(source).files[entry.name][0].issues)
        # With implicit targeting enabled, a single index is the column, not the owner.
        entry.write_bytes(b'@SYSTEM_TITLE\nRETURN Dew:0')
        read, = json.loads(compile_pack(source, profile=profile))['units'][0]['ops']
        self.assertEqual((read['kind'], read['value']), ('return', dict(type='Slot', bank='Dew', indices=[
            dict(type='Index', value=dict(type='Slot', bank='TARGET', indices=[0])), 0])))
        for bad in ('VARSET Dew', 'VARSET Petal, ""', 'ARRAYCOPY "Dew", "Plain"', 'SPLIT ARGS, ",", Petal',
                    'ARRAYREMOVE Dew, 0, 1', 'RETURN Dew', 'RETURN Dew:2', 'RETURN Dew:0:0:1', 'RETURN Dew:1:2',
                    'RETURN Petal:0:0', 'PRINTFORML %Petal:0%', 'PRINTFORML %petal:0:1%',
                    'Petal:(RAND:2):1 = bad', 'FOR LOCAL, 0, 2, Dew:0:0\nNEXT',
                    'RETURN 星×海岸', 'RETURN 星 × 海', 'RETURN 星×海(1)'):
            entry.write_text('@SYSTEM_TITLE\n' + bad, encoding='utf-8')
            with self.assertRaises(ValueError, msg=bad):
                compile_pack(source, profile=profile)
        entry.write_bytes(b'@SYSTEM_TITLE\nWAIT')
        for conflict in ('#DIM CHARADATA Dew, 2', '#DIM CHARADATA ARG, 2', '#DIMS CHARADATA GETFONT, 2',
                         '#DIM CHARADATA Other, 2, 2', '#DIM CONST 星×海 = 8'):
            header.write_text(declarations + conflict, encoding='utf-8')
            with self.assertRaises(ValueError, msg=conflict):
                compile_pack(source, profile=profile)

    def test_n0133_step_and_skip_display(self):
        source, draft = self.root / 'source', self.root / 'draft'
        source.mkdir()
        draft.mkdir()
        profile = Profile.native_rules()
        (source / 'limit.erh').write_bytes(b'#DIM CONST Stride = 2')
        entry = source / 'scene.erb'
        entry.write_bytes(b'@SYSTEM_TITLE\n#DIM DYNAMIC Delta\n#DIM DYNAMIC FirstCell\n#DIM DYNAMIC StopCell\n'
                          b'FirstCell = CHARANUM - 1\nStopCell = 0\nDelta = -1\nSKIPDISP ARG + 1\n'
                          b'FOR LOCAL, FirstCell, StopCell, Delta,\nDelta = 1\nCONTINUE\nNEXT\nSKIPDISP 0\n'
                          b'FOR LOCAL, 1, 4, (+Stride)\nNEXT\nFOR LOCAL, 5, 1, -(2)\nNEXT\n'
                          b'FOR LOCAL, 0, 4, ARG:1\nNEXT\nFOR LOCAL, 0, 4, LOCAL:2\nNEXT\n'
                          b'FOR LOCAL, 0, 2,\nNEXT')
        def operations(root, **kwargs):
            packet = json.loads(compile_pack(root, profile=profile, **kwargs))
            return [(op['kind'], op['value']) for op in packet['units'][0]['ops']]
        ops = operations(source)
        steps = [value['step'] for kind, value in ops if kind == 'for']
        self.assertEqual((steps[0]['type'], steps[0]['bank'].upper(), steps[0]['indices']), ('Slot', 'DELTA', [0]))
        self.assertEqual(steps[1:3], [2, -2])
        self.assertEqual([s['indices'] for s in steps[3:5]], [[1], [2]])
        self.assertEqual(steps[-1], 1)
        self.assertEqual([v for k, v in ops if k == 'skip-display'][0]['op'], '+')
        story = Session().build(source, profile).draft(entry.name)
        self.assertIn('跳过显示 0', story)
        (draft / 'scene.story').write_text(story, encoding='utf-8')
        self.assertEqual(operations(draft, drafts=True), ops)
        for step in ('0', '(+0)', '-0', 'ARGS', 'NO:0', 'CFLAG:0:1', 'FLAG:ARG', 'RAND:3', 'ARG + 1', '1,,'):
            entry.write_text('@SYSTEM_TITLE\nFOR LOCAL, 0, 4, ' + step + '\nNEXT', encoding='utf-8')
            with self.assertRaises(ValueError, msg=step):
                compile_pack(source, profile=profile)
        for cmd in ('SKIPDISP;1', 'SKIPDISP "x"', 'SKIPDISP'):
            entry.write_text('@SYSTEM_TITLE\n' + cmd, encoding='utf-8')
            with self.assertRaises(ValueError, msg=cmd):
                compile_pack(source, profile=profile)
        for cmd in ('SKIPDISP 1', 'FOR LOCAL, 1, 2, ARG\nNEXT', 'FOR LOCAL, 1, 2, (+1)\nNEXT'):
            entry.write_text('@SYSTEM_TITLE\n' + cmd, encoding='utf-8')
            self.assertTrue(Session().build(source).files[entry.name][0].issues)

    def test_n0132_review_semicolon(self):
        entry = self.root / 'scene.erb'
        profile = Profile.native_rules()
        for line in ('PRINTDATAW;FLAG:7\nDATA;Bloom\nENDDATA', 'PRINTDATA;FLAG:7\nDATA x\nENDDATA',
                     'PRINTDATAL;FLAG:7\nDATA x\nENDDATA', 'PRINTDATA\nDATA;Bloom\nENDDATA',
                     'PRINTDATA\nDATAFORM;{ARG}\nENDDATA', 'REUSELASTLINE;Bloom', 'PRINTFORMKW;Bloom'):
            entry.write_text('@SYSTEM_TITLE\n' + line, encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'print-separator'):
                compile_pack(self.root, profile=profile)
        entry.write_bytes(b'@SYSTEM_TITLE\nREUSELASTLINE ;Bloom')
        self.assertEqual(json.loads(compile_pack(self.root, profile=profile))['units'][0]['ops'][0]['value'], ';Bloom')

    def test_n0132_review_inactive(self):
        from dataclasses import replace
        from tools.n01.review import archive, input_id

        profile = Profile.native_rules()
        for key, value in (('a.erb', 1), ('b.erb', 2)):
            (self.root / key).write_bytes(f'@Petal(ARG)\n#FUNCTION\nRETURNF {value}'.encode())
        (self.root / 'entry.erb').write_bytes(b'@SYSTEM_TITLE\nRETURN Petal(0)')
        session = Session()
        baseline = session.build(self.root, profile)
        pin = input_id(baseline.manifest)
        self.assertNotIn('INACTIVE', archive(baseline, pin, profile)['queues'])
        for i, selected in enumerate(('a.erb', 'b.erb')):
            build = session.build(self.root, profile, method_source=selected)
            report = archive(build, pin, build.profile)
            self.assertEqual(report['queues']['INACTIVE'], [{'id': 1-i, 'reason': 'method-source', 'issues': []}])
            self.assertNotIn('INERT', report['queues'])
            self.assertEqual(report['inventory']['files']['INACTIVE'], 1)
            self.assertEqual(sum(report['inventory']['units'].values()), 2)
            with self.assertRaises(ValueError):
                build.draft(build.manifest[1-i].path)
            with self.assertRaises(ValueError):
                archive(replace(build, inactive=None), pin, build.profile)
            packet = json.loads(compile_pack(self.root, profile=profile, method_source=selected))
            self.assertEqual([s['digest'] for s in packet['sources']], [s.digest for s in baseline.manifest])
            self.assertEqual([u['source'] for u in packet['units']], [i, 2])

    def test_n0132_native_output_and_inert(self):
        source, draft = self.root / 'source', self.root / 'draft'
        source.mkdir()
        draft.mkdir()
        profile, session = Profile.native_rules(), Session()
        note = source / 'a.erb'
        note.write_bytes(b'; note')
        with self.assertRaisesRegex(ValueError, 'SYSTEM_TITLE'):
            compile_pack(source, profile=profile)
        suffixes = ('C', 'LC', 'CK', 'LCK', 'CD', 'LCD', 'K', 'KL', 'KW')
        outputs = ['PRINTFORM' + suffix + '  ;{ARG}' for suffix in suffixes]
        entry = source / 'scene.erb'
        entry.write_text('@SYSTEM_TITLE\n' + '\n'.join(outputs) + r"""
REUSELASTLINE  x;{ARG}
PRINTBUTTON "r,a", 5
PRINTBUTTONC "green", "code"
PRINTBUTTONLC "blue", Length()
PRINTDATAW LOCAL:(ARG + 1)
DATA %literal% {ARG};raw
DATALIST
DATAFORM {Length()}
DATAFORM dawn\ndusk
ENDLIST
ENDDATA
PRINTDATAL
DATALIST
DATAFORM one
ENDLIST
ENDDATA
PRINTDATA
DATA two
ENDDATA
@Length(ARG=4)
#FUNCTION
RETURNF ARG""", encoding='utf-8')
        build = session.build(source, profile)
        self.assertEqual(build.inert, {note.name: 'comments'})
        self.assertEqual(build.files[note.name], ())
        self.assertEqual(session.build(source, profile).reused, 2)
        with self.assertRaises(ValueError):
            build.draft(note.name)
        world = json.loads(compile_pack(source, profile=profile))
        self.assertEqual((world['compiler'], world['ir']), ('n01.77', 66))
        self.assertEqual((len(world['sources']), len(world['units']), world['units'][0]['source']), (2, 2, 1))
        ops = world['units'][0]['ops']
        self.assertEqual([o['kind'] for o in ops], ['format-' + s.lower() for s in suffixes] +
                         ['reuse-line', 'button', 'button-c', 'button-lc', 'data-groups-wait',
                          'data-groups-line', 'data-groups'])
        self.assertEqual(ops[0]['value']['fragments'][0], ' ;')
        self.assertEqual(ops[9]['value']['fragments'][0], ' x;')
        self.assertEqual(ops[12]['value']['value']['args'], [4])
        groups = ops[13]['value']
        self.assertEqual(groups['type'], 'DataGroups')
        self.assertEqual(groups['groups'][0], ['%literal% {ARG};raw'])
        self.assertEqual(groups['groups'][1][0]['fragments'][0]['args'], [4])
        self.assertEqual(groups['groups'][1][1], {'type': 'Format', 'fragments': ['dawn\ndusk']})
        self.assertEqual(groups['dest']['indices'][0]['type'], 'Index')
        (draft / 'scene.story').write_text(build.draft(entry.name), encoding='utf-8')
        other = json.loads(compile_pack(draft, drafts=True, profile=profile))['units'][0]['ops']
        self.assertEqual([(o['kind'], o['value']) for o in ops], [(o['kind'], o['value']) for o in other])
        note.write_bytes(b'@Live\nRETURN')
        self.assertFalse(session.build(source, profile).inert)
        for bad in ('PRINTBUTTON 1, 2', 'PRINTBUTTON "x"', 'PRINTDATAW\nDATALIST\nENDLIST\nENDDATA',
                    'PRINTDATA\nDATALIST\nDATA x\nENDDATA', 'PRINTDATAL ARGS\nDATA a\nENDDATA',
                    'PRINTDATA LOCAL:(RAND:3)\nDATA a\nENDDATA', 'SIF 1\nPRINTDATAW\nDATA a\nENDDATA',
                    '@Bad\n#FUNCTION\nPRINTFORMKW a\nRETURNF 0'):
            entry.write_text('@SYSTEM_TITLE\nWAIT\n' + bad, encoding='utf-8')
            with self.assertRaises(ValueError, msg=bad):
                compile_pack(source, profile=profile)

    def test_n0132_call_form_domain_is_per_site(self):
        source = self.root / 'scene.erb'
        source.write_text('@One\nCALLFORMF Stem{ARG ? 3 # 7}()\n'
                          '@Two\nCALLFORMF Stem{ARG}()\n@Three\nCALLFORMF Stem{ARG ? 1 # 2}()\n'
                          '@Stem3\n#FUNCTION\nRETURNF 1\n@Stem7\n#FUNCTION\nRETURNF 2\n@Stem9\nWAIT',
                          encoding='utf-8')
        units = Session().build(self.root, Profile.native_rules()).files[source.name]
        self.assertEqual(units[0].ops[0].kind, 'call-form-method')
        self.assertEqual(units[1].issues[0].code, 'dispatch')
        self.assertEqual(units[2].issues[0].code, 'unresolved-call')

    def test_selected_pack_receipt(self):
        from tools.n01.pack import compile_pack_with_receipt
        from tools.n01.review import input_id

        (self.root / 'entry.erb').write_bytes(b'@SYSTEM_TITLE\nRETURN Leaf(1)')
        choices = (('first.erb', 17), ('second.erb', 11))
        for path, number in choices:
            (self.root / path).write_bytes(f'@Leaf(ARG)\n#FUNCTION\nRETURNF {number}'.encode())

        profile = Profile.native_rules()
        results = []
        session = Session()
        for path, number in choices:
            builds = []

            def observe(*args, **kwargs):
                builds.append(session.build(*args, **kwargs))
                return builds[-1]

            with patch('tools.n01.pack.Session') as factory:
                factory.return_value.build.side_effect = observe
                data, receipt = compile_pack_with_receipt(self.root, method_source=path)
                factory.return_value.build.assert_called_once_with(self.root, profile, native=True, method_source=path)
            build, = builds
            self.assertEqual((receipt.input_id, receipt.variants), (input_id(build.manifest), build.profile.variants))
            self.assertEqual(data, compile_pack(self.root, profile=profile, method_source=path))
            packet = json.loads(data)
            self.assertEqual((receipt.compiler, receipt.ir), (packet['compiler'], packet['ir']))
            self.assertEqual(receipt.pack_sha256, sha256(data).hexdigest())
            leaf, = [unit for unit in packet['units'] if unit['name'] == 'Leaf']
            self.assertEqual(leaf['ops'][0]['value'], number)
            results.append((data, receipt))

        (left, first), (right, second) = results
        self.assertEqual(first.input_id, second.input_id)
        self.assertNotEqual(first.variants, second.variants)
        expected = dict(expected_input=first.input_id, expected_variants=first.variants)
        self.assertTrue(first.matches(left, **expected))
        self.assertFalse(first.matches(right, **expected))  # wrong bytes
        self.assertFalse(second.matches(right, **expected))  # intact pair, wrong selection
        self.assertFalse(first.matches(left, expected_input='0' * 64, expected_variants=first.variants))
        with self.assertRaises(ValueError):
            compile_pack(self.root, profile=profile)
        for invalid in (None, first.variants):
            with self.assertRaises(ValueError):
                compile_pack_with_receipt(self.root, method_source=invalid)

    def test_n0131_method_source_views(self):
        from tools.n01.batch import main as inventory
        from tools.n01.review import archive, input_id

        root = self.root / 'source'
        root.mkdir()
        choices = ('L.erb', 'R.erb')
        inputs = {'entry.erb': b'@SYSTEM_TITLE\nCALL West\nCALL East\nRETURN Score(1)',
                  'limits.erh': b'#DIM CONST Bonus = 4'}
        for name, local, number in zip(choices, ('West', 'East'), (3, 8)):
            inputs[name] = (f'@Score(ARG)\r\n#FUNCTION\r\nRETURNF ARG + {number}\r\n'
                            f'@Caption(ARG)\r\n#FUNCTIONS\r\nRETURNF "雨{number}"\r\n'
                            f'@{local}\r\nPRINTFORML %Caption(Bonus)%\r\nRETURN').encode('utf-8-sig')
        for name, raw in inputs.items():
            (root / name).write_bytes(raw)
        session, profile = Session(), Profile.native_rules()
        receipts, packets = set(), set()
        for selected in choices:
            with patch.object(Path, 'read_bytes', autospec=True, side_effect=Path.read_bytes) as reads:
                build = session.build(root, profile, method_source=selected)
            self.assertCountEqual([call.args[0].name for call in reads.call_args_list], inputs.keys())
            self.assertEqual(build.reused, 0)
            self.assertEqual(session.build(root, profile, method_source=selected).reused, 3)
            self.assertEqual({s.path: s.digest for s in build.manifest},
                             {p: sha256(v).hexdigest() for p, v in inputs.items()})
            report = archive(build, input_id(build.manifest), build.profile)
            receipts.add(report['profile']['variants'])
            self.assertEqual(len(report['queues']['GENERATED']), 3)
            self.assertEqual(len(build.files[selected]), 3)
            other = next(p for p in choices if p != selected)
            self.assertEqual(len(build.files[other]), 1)
            self.assertEqual(build.files[other][0].header.start, inputs[other].rindex(b'@'))
            draft = self.root / selected[0]
            draft.mkdir()
            for path in build.files:
                (draft / (path + '.story')).write_text(build.draft(path), encoding='utf-8')
            original = compile_pack(root, profile=profile, method_source=selected)
            packets.add(sha256(original).digest())
            rebound = compile_pack(draft, drafts=True, profile=profile)
            def semantic(packet):
                return [(u['name'], u['returns'], [(o['kind'], o['value']) for o in u['ops']])
                        for u in json.loads(packet)['units']]
            self.assertEqual(semantic(original), semantic(rebound))
        self.assertEqual((len(receipts), len(packets)), (2, 2))
        self.assertTrue(session.build(root, profile).files['entry.erb'][0].issues)
        for options in ({}, {'profile': profile, 'drafts': True}):
            with self.assertRaises(ValueError):
                compile_pack(root, method_source=choices[0], **options)
        output = self.root / 'bundle.json'
        for cli, args in ((inventory, []), (main, [str(output)])):
            for second in choices:
                argv = ['n01', str(root), *args, '--native-rules', '--method-source', choices[0],
                        '--method-source=' + second]
                log = io.StringIO()
                with patch('sys.argv', argv), contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
                    self.assertEqual(cli(), 2)
                self.assertFalse(output.exists())
                self.assertFalse(any(p in log.getvalue() for p in (*choices, str(root))))

    def test_n0131_variant_path_boundary(self):
        profile = Profile.native_rules()
        for path, unit, n in (('east.erb', 'East', 2), ('west.erb', 'West', 5)):
            (self.root / path).write_bytes(f'@Blossom(ARG)\n#FUNCTION\nRETURNF {n}\n@{unit}\nRETURN'.encode())
        extra = 'side\u3000note.erb'
        (self.root / extra).write_bytes(b'@SYSTEM_TITLE\nRETURN Blossom(1)')
        packet = json.loads(compile_pack(self.root, profile=profile, method_source='east.erb'))
        self.assertIn(extra, [s['path'] for s in packet['sources']])
        (self.root / 'side note.erb').write_bytes(b'@Unused\nWAIT')
        with self.assertRaisesRegex(ValueError, 'ambiguous source path'):
            compile_pack(self.root, profile=profile, method_source='west.erb')

    def test_n0130_branch_exits_and_closed_try(self):
        profile = Profile.native_rules()
        source, draft = self.root / 'source', self.root / 'draft'
        source.mkdir()
        draft.mkdir()
        entry = source / 'branches.erb'
        entry.write_bytes(b'@SYSTEM_TITLE\nIF RAND:2\nSELECTCASE ARG\nCASE 1\nGOTO Tail\n'
                          b'CASEELSE\nGOTO Tail\nENDSELECT\nCALL SkipMe\nELSE\nCALL Prefix\n'
                          b'$Tail\nSIF RAND:3\nTRYCALL SharedTail\nENDIF\nRETURN 0\n'
                          b'@Alternative\nSELECTCASE RAND:2\nCASE 0\nSIF ARG\nGOTO Done\n'
                          b'CASEELSE\n$Done\nWAIT\nENDSELECT\nRETURN 1\n'
                          b'@LocalExit\nIF ARG\nSIF LOCAL\nGOTO After\nCALL Prefix\n$After\n'
                          b'TRYJUMP SharedTail\nENDIF\n@Prefix\nRETURN\n@SharedTail\nRETURN\n@SkipMe\nRETURN')
        pack = json.loads(compile_pack(source, profile=profile))
        self.assertEqual((pack['compiler'], pack['ir']), ('n01.77', 66))
        ops, alternative, local = [u['ops'] for u in pack['units'][:3]]
        # Only the selected arm executes the suffix. No copied guard, prefix
        # or selector; both taken edges break before the source continuation.
        tail = ['if', 'trycall', 'end']
        self.assertEqual([o['kind'] for o in ops], ['do', 'if', 'select', 'case', *tail, 'break',
                         'default', *tail, 'break', 'end-select', 'call', 'else', 'call', *tail,
                         'end', 'loop', 'return'])
        self.assertEqual(ops[4:7], ops[9:12])
        self.assertEqual(ops[4:7], ops[17:20])
        self.assertEqual([ops[i]['at'][0] for i in (7, 12, 14, 16, 18, 21)], [5, 7, 9, 11, 14, 12])
        self.assertEqual((ops[7]['value'], ops[21]['value'], ops[5]['exact_target']), ('do', 0, 'SharedTail'))
        self.assertEqual([o['kind'] for o in alternative], ['do', 'select', 'case', 'if', 'wait',
                         'break', 'end', 'default', 'wait', 'end-select', 'loop', 'return'])
        self.assertEqual([o['kind'] for o in local], ['if', 'do', 'if', 'break', 'end', 'call',
                         'loop', 'tryjump', 'end'])
        (draft / 'branches.story').write_text(Session().build(source, profile).draft(entry.name), encoding='utf-8')
        rebound = json.loads(compile_pack(draft, profile=profile, drafts=True))
        for a, b in zip(pack['units'], rebound['units'], strict=True):
            self.assertEqual([(o['kind'], o['value']) for o in a['ops']],
                             [(o['kind'], o['value']) for o in b['ops']])
        for body in ('GOTO BranchTail\nIF ARG\nWAIT\nELSE\n$BranchTail\nWAIT\nENDIF',
                     'IF ARG\nGOTO BranchTail\nELSE\nIF LOCAL\n$BranchTail\nWAIT\nENDIF\nENDIF',
                     'IF ARG\nGOTO BranchTail\nELSE\n$BranchTail\nGOTO BranchTail\nENDIF',
                     'IF ARG\nGOTO BranchTail\nELSE\n$BranchTail\nREPEAT 2\nBREAK\nREND\nENDIF',
                     'TRYCALL Missing', 'TRYJUMP Wrong\n@wrong\nRETURN',
                     'TRYCALL ProbeValue\n@ProbeValue\n#FUNCTION\nRETURNF 1',
                     'IF ProbeValue()\nWAIT\nENDIF\n@ProbeValue\n#FUNCTION\nRETURNF 1\n@ProbeValue\n#FUNCTION\nRETURNF 2'):
            entry.write_text('@SYSTEM_TITLE\n' + body, encoding='utf-8')
            with self.assertRaises(ValueError, msg=body):
                compile_pack(source, profile=profile)

    def test_n0129_joined_and_nested_form(self):
        profile = Profile.native_rules()
        root = self.root / 'source'
        root.mkdir()
        entry = root / 'a.erb'
        raw = ('@SYSTEM_TITLE\r\n{\r\n  PRINTFORML   A; %JoinBits("b,);%", "x\r\n'
               '\r\n  y")% end\r\n}\r\n'
               r'PRINTFORMW %CALLNAME:TARGET%\。\e\%\s!' '\r\n'
               r'CALL Keep(@"[%JoinBits("left, ;", @"%JoinBits("a", "b")%")%]", 1) ; tail' '\r\n'
               '@Keep(ARGS, ARG)\nRETURN 0\n@JoinBits(ARGS, ARGS:1)\n#FUNCTIONS\nRETURNF ARGS + ARGS:1').encode()
        entry.write_bytes(raw)
        packet = json.loads(compile_pack(root, profile=profile))
        self.assertEqual((packet['compiler'], packet['ir']), ('n01.77', 66))
        ops = packet['units'][0]['ops']
        self.assertEqual([op['kind'] for op in ops], ['format', 'newline', 'format', 'newline', 'wait', 'call'])
        self.assertEqual(ops[0]['at'], [2, raw.index(b'{'), raw.index(b'}') + 1])
        left, call, right = ops[0]['value']['fragments']
        self.assertEqual((left, right), ('  A; ', ' end '))
        self.assertEqual([v['text'] for v in call['args']], ['b,);%', 'x    y'])
        self.assertEqual(ops[2]['value']['fragments'][-1], '。e% !')
        nested = ops[5]['value']['args'][0]['args'][0]['args'][1]
        self.assertEqual(nested['args'][0]['text'], 'left, ;')
        self.assertEqual(nested['args'][1]['args'][1]['text'], 'b')
        draft = self.root / 'draft'
        draft.mkdir()
        (draft / 'a.story').write_text(Session().build(root, profile).draft(entry.name), encoding='utf-8')
        new_ops = json.loads(compile_pack(draft, drafts=True, profile=profile))['units'][0]['ops']
        self.assertEqual([(o['kind'], o['value']) for o in ops], [(o['kind'], o['value']) for o in new_ops])
        for invalid in ('{\nPRINTFORML broken\n@Other\n}', 'PRINTFORMW trailing\\', 'CALL Keep(@"%ARGS", 1)'):
            entry.write_text('@SYSTEM_TITLE\n' + invalid + '\n@Keep(ARGS, ARG)\nRETURN 0', encoding='utf-8')
            with self.assertRaises(ValueError):
                compile_pack(root, profile=profile)

    def test_ir20_dynamic_methods_case_and_vectors(self):
        profile = Profile.native_rules()
        root, draft = self.root / 'source', self.root / 'draft'
        root.mkdir()
        draft.mkdir()
        (root / 'CSV').mkdir()
        mapping = root / 'CSV' / '_Rename.csv'
        mapping.write_bytes(b'2,Dawn\n')
        (root / 'vars.erh').write_bytes(b'#DIM Markers, 5\n#DIMS Notes, 5\n#DIM Matrix, 2, 3')
        main = root / 'a.erb'
        other = root / 'b.erb'
        main.write_bytes(b'''@SYSTEM_TITLE
VARSET Markers, -1
VARSET Notes, "wind"
ARRAYREMOVE Notes, Offset(), ARG
IF ABL:TARGET:[[Dawn]]
SELECTCASE LOCAL
CASE GETNUM(TALENT, KeyName()), 6,
CALLFORMF Breeze{LOCAL}(Offset(), @"%CALLNAME:(TARGET)%:%LOCALS%")
ENDSELECT
ENDIF
RETURN 0''')
        method = '@Breeze1(ARG, ARGS)\n#FUNCTION\nRETURNF'
        other.write_text(method + '\n@Offset\n#FUNCTION\nRETURNF\n@KeyName\n#FUNCTIONS\nRETURNF', encoding='utf-8')
        packet = json.loads(compile_pack(root, profile=profile))
        ops = packet['units'][0]['ops']
        self.assertEqual(ops[1]['value']['value']['text'], 'wind')
        self.assertEqual(ops[2]['value']['type'], 'RemoveArray')
        self.assertEqual(ops[3]['value']['indices'], ['TARGET', 2])
        self.assertEqual(ops[5]['value'][0]['type'], 'GetNum')
        self.assertEqual(ops[6]['kind'], 'call-form-method')
        self.assertEqual(ops[6]['value']['type'], 'FormMethod')
        self.assertEqual(ops[6]['value']['args'][1]['op'], '+')
        self.assertEqual(packet['units'][1]['ops'][0]['value'], 0)
        self.assertEqual(packet['units'][-1]['ops'][0]['value']['text'], '')
        session = Session()
        build = session.build(root, profile)
        for path in (main, other):
            (draft / path.with_suffix('.story').name).write_text(build.draft(path.name), encoding='utf-8')
        (draft / 'vars.erh').write_text(build.shared_header(), encoding='utf-8')
        self.assertEqual(ops[6]['value'], json.loads(compile_pack(draft, drafts=True, profile=profile))['units'][0]['ops'][6]['value'])
        mapping.write_bytes(b'1,Dawn\n2,Dawn')
        self.assertTrue(session.build(root, profile).files[main.name][0].issues)
        main.write_bytes(b'@SYSTEM_TITLE\nCALLFORMF Breeze{LOCAL}(1, "x")')
        for target in (method + '\n' + method, method.replace('Breeze1', 'breeze1'), '@Breeze1\nWAIT',
                       method.replace('ARGS', 'ARG:1'), method.replace('RETURNF', 'UNSUPPORTED'), '@Missing\nWAIT'):
            other.write_text(target, encoding='utf-8')
            self.assertTrue(session.build(root, profile).files[main.name][0].issues, target)
        other.write_text(method, encoding='utf-8')
        for bad in ('ARRAYREMOVE Matrix, 0, 1', 'VARSET Notes, 1', 'VARSET Matrix, 2',
                    'ARRAYREMOVE Notes, "a", 1', 'CALLFORMF Breeze1(1, "a")', 'SIF [[Missing]]\nWAIT',
                    'SELECTCASE ARG\nCASE 1,,\nWAIT\nENDSELECT'):
            main.write_text('@SYSTEM_TITLE\n' + bad, encoding='utf-8')
            with self.assertRaises(ValueError, msg=bad):
                compile_pack(root, profile=profile)

    def test_ir19_parameters_lookup_and_throw(self):
        profile = Profile.native_rules()
        root = self.root / 'source'
        root.mkdir()
        (root / 'vars.erh').write_bytes(b'#DIM CONST PRINT_Dawn = 6')
        entry = root / 'ir.erb'
        entry.write_bytes(b'''@SYSTEM_TITLE
CALL DrawSky(, "warm", , 3)
LOCAL = FINDELEMENT(TARGET, 1) + FINDCHARA(TALENT:2, 1, LOCAL)
LOCAL = CHKFONT("abc") + CSVEXP(TARGET, LOCAL) + LINEISEMPTY()
RETURN DayRank(, "sun")
@DrawSky(tone=-2, ARGS, noteText="sky", ARG)
#DIM tone
#DIMS DYNAMIC noteText
PRINTS Pick(, noteText)
RETURN GETPALAMLV(PALAM:0, 8)
@DayRank(owner, partName="cloud")
#FUNCTION
#DIM owner
#DIMS DYNAMIC partName
{
SIF EQUIP:owner:0
 || EQUIP:owner:1
}
THROW bad %partName%
RETURNF NOSAMES(PRINT_Dawn, GETNUM(TALENT, Pick(, partName)))
@Pick(ARG, tagText="day")
#FUNCTIONS
#DIMS tagText
SIF ARG
THROW
RETURNF EQUIPNAME:(ARG + 1) + tagText''')
        packet = json.loads(compile_pack(root, profile=profile))
        main, draw, rank, pick = packet['units']
        self.assertEqual(main['ops'][0]['value']['args'][2]['text'], 'sky')
        self.assertEqual(draw['params'][0]['default'], -2)
        self.assertEqual(rank['params'][1]['default']['text'], 'cloud')
        self.assertEqual(rank['ops'][0]['at'][0], 15)
        self.assertEqual(rank['ops'][1]['kind'], 'throw')
        self.assertEqual(pick['ops'][1]['value'], '')
        args = rank['ops'][-1]['value']['args']
        self.assertEqual((args[0], args[1]['type'], args[1]['bank']), (6, 'GetNum', 'TALENT'))
        self.assertEqual(args[1]['key']['args'][0], 0)
        build = Session().build(root, profile)
        draft = self.root / 'draft'
        draft.mkdir()
        (draft / 'ir.story').write_text(build.draft(entry.name), encoding='utf-8')
        other = json.loads(compile_pack(draft, drafts=True, profile=profile))
        for a, b in zip(packet['units'], other['units'], strict=True):
            self.assertEqual(a['params'], b['params'])
            self.assertEqual([(o['kind'], o['value']) for o in a['ops']], [(o['kind'], o['value']) for o in b['ops']])
        many = ', '.join(f'ARG:{n}' for n in range(18))
        entry.write_text(f'@SYSTEM_TITLE\nWAIT\n@Wide({many})\nTHROW', encoding='utf-8')
        wide = json.loads(compile_pack(root, profile=profile))['units'][1]
        self.assertEqual((len(wide['params']), wide['ops'][0]['kind']), (18, 'throw'))
        for bad in (f'WAIT\n@Wide({many}, extra)\n#DIM extra\nWAIT', 'WAIT\n@Wide(ARG:65536)\nWAIT',
                    'RETURN GETNUM(LOCAL, "sky")', 'RETURN GETNUM(TALENT, 1)', 'RETURN FINDCHARA(LOCAL, 1)',
                    'RETURN NOSAMES(1, "x")', 'RETURN CSVEXP(2)', 'EQUIPNAME:0 = x', '{\nSIF 1\n@Lost\n}\nWAIT',
                    'WAIT\n@Bad(sky)\n#DIMS sky = ""\nWAIT', 'WAIT\n@Bad(word=1)\n#DIMS word\nWAIT',
                    'WAIT\n@Bad(word)\n#DIM DYNAMIC word\nWAIT', 'WAIT\n@Bad(word, word:0)\n#DIM word\nWAIT',
                    'WAIT\n@Bad(ink)\n#DIMS INK\nWAIT', 'WAIT\n@PRINT_Dawn\nWAIT'):
            entry.write_text('@SYSTEM_TITLE\n' + bad, encoding='utf-8')
            with self.assertRaises(ValueError, msg=bad):
                compile_pack(root, profile=profile)

    def test_ir18_shared_shapes_and_typed_holes(self):
        profile = Profile.native_rules()
        root, draft = self.root / 'source', self.root / 'draft'
        root.mkdir()
        draft.mkdir()
        (root / 'CSV').mkdir()
        (root / 'CSV' / 'TCVAR.csv').write_text('4,雾（晨）', encoding='utf-8')
        header = root / 'vars.erh'
        header.write_bytes(b'#DIM GridOne, 2, 3\n#DIM GridTwo, 2, 3\n#DIM CONST BitMark = 1p62')
        entry = root / 'a.erb'
        entry.write_text('''@SYSTEM_TITLE
#LOCALSIZE 12
#LOCALSSIZE 6
GridOne:ARG:1 = BitMark
ARRAYCOPY "GridOne", "GridTwo"
VARSET GridOne
LOCAL = GridTwo:0:2 + TCVAR:ARG:雾（晨）
CALL Caption, "key", "value"
RETURN Make(, , Make(1, , 2))
@Caption, CaptionKey, ARGS
#DIMS CaptionKey
LOCALS = %GETFONT()%
SETFONT "plain"
PRINTS @"%CaptionKey%"
PRINTSL ARGS
PRINTSW GETFONT()
SETFONT LOCALS
EQUIP:ARG:CaptionKey = 1
RETURN EQUIP:ARG:CaptionKey
@Make(ARG=-3, ARGS="fallback", ARG:1=1)
#FUNCTION
RETURNF ARG''', encoding='utf-8')
        pack = json.loads(compile_pack(root, profile=profile))
        self.assertEqual([d['second'] for d in pack['shared']], [3, 3])
        main, caption, method = pack['units']
        self.assertEqual((main['localSize'], main['localsSize'], method['localSize']), (12, 6, None))
        self.assertEqual(main['ops'][0]['value']['value'], 1 << 62)
        self.assertEqual(main['ops'][3]['value']['value']['args'][1]['indices'], ['ARG', 4])
        args = main['ops'][-1]['value']['args']
        self.assertEqual((args[0]['op'], args[1]['text'], args[2]['args'][1]['text']), ('-', 'fallback', 'fallback'))
        self.assertEqual(caption['ops'][-1]['value']['indices'][1]['type'], 'KeywordIndex')
        self.assertEqual(caption['ops'][4]['kind'], 'print-string-wait')
        build = Session().build(root, profile)
        (draft / 'a.story').write_text(build.draft(entry.name), encoding='utf-8')
        (draft / 'vars.erh').write_text(build.shared_header(), encoding='utf-8')
        other = json.loads(compile_pack(draft, drafts=True, profile=profile))
        for a, b in zip(pack['units'], other['units'], strict=True):
            self.assertEqual([(o['kind'], o['value']) for o in a['ops']], [(o['kind'], o['value']) for o in b['ops']])
        for bad in ('GridOne:2:0 = 1', 'RETURN GridOne:1', 'RETURN MAX(,1)', '#LOCALSIZE 65537',
                    'WAIT\n@Show, box, ARGS\n#DIMS DYNAMIC box, 2\nWAIT',
                    'WAIT\n@Twin\n#LOCALSIZE 3\nWAIT\n@Twin\n#LOCALSIZE 4\nWAIT'):
            entry.write_text('@SYSTEM_TITLE\n' + bad, encoding='utf-8')
            with self.assertRaises(ValueError, msg=bad):
                compile_pack(root, profile=profile)
        entry.write_bytes(b'@SYSTEM_TITLE\nCALL Legacy, "x", 2\n@Legacy(ARGS, Pigment)\n#DIM Pigment\nRETURN Pigment')
        self.assertEqual(json.loads(compile_pack(root, profile=profile))['units'][1]['params'][1]['default'], 0)
        header.write_bytes(b'#DIM GridOne, 2, 3\n#DIM GridTwo, 3, 2')
        entry.write_bytes(b'@SYSTEM_TITLE\nARRAYCOPY "GridOne", "GridTwo"')
        with self.assertRaisesRegex(ValueError, 'copy-shape'):
            compile_pack(root, profile=profile)

    def test_ir17_arrays_random_and_data(self):
        profile = Profile.native_rules()
        source = self.root / 'erb'
        source.mkdir()
        (source / 'values.erh').write_bytes(b'#DIMS SharedWords, 4\n#DIM SharedScore, 3')
        sample = source / 'sample.erb'
        sample.write_text(r'''@SYSTEM_TITLE
#DIMS CONST Palette, 2 = "red", "blue"
#DIMS DYNAMIC Parts, 4
#DIM Owner
VARSET SharedWords
ARRAYCOPY "Parts", "SharedWords"
ARGS '= REPLACE(ARGS, "\\s+", " ") + "!"
SPLIT ARGS, " ", Parts
SPLIT ARGS, ",", SharedWords, LOCAL:2
SharedWords:(ARG:1 + 1) '= Parts:(RAND:RESULT)
SharedScore:LOCAL = CFLAG:Owner:0
CFLAG:Owner:0 = SharedScore:(ARG)
PRINTDATAL
DATAFORM %Palette:(ARG)% ; retained
DATAFORM {Size()}
DATAFORM %Palette:(RAND(2))%
ENDDATA
PRINTDATA
DATAFORM first
ENDDATA
ARGS '= @"item%ARGS%"
@Size(ARG=2)
#FUNCTION
RETURNF ARG''', encoding='utf-8')
        unit = json.loads(compile_pack(source, profile=profile))['units'][0]
        self.assertEqual([v['const'] for v in unit['private'][:2]], [True, False])
        ops = unit['ops']
        self.assertEqual([v['kind'] for v in ops[:2]], ['clear-array', 'copy-array'])
        self.assertEqual(ops[2]['value']['value']['args'][0]['args'][1]['text'], r'\s+')
        self.assertIsNone(ops[3]['value']['count'])
        self.assertEqual(ops[4]['value']['count']['indices'], [2])
        self.assertEqual(json.dumps(ops[5]).count('"RandomIndex"'), 1)
        self.assertEqual(json.dumps(ops[8]).count('"RandomIndex"'), 1)
        self.assertEqual(ops[6]['value']['value']['indices'][0]['type'], 'Index')
        self.assertEqual(ops[8]['value'][1]['fragments'][0]['args'], [2])
        self.assertEqual(ops[9]['kind'], 'print-data')
        build = Session().build(source, profile)
        copy = self.root / 'draft'
        copy.mkdir()
        (copy / 'sample.story').write_text(build.draft(sample.name), encoding='utf-8')
        (copy / 'values.erh').write_text(build.shared_header(), encoding='utf-8')
        other = json.loads(compile_pack(copy, drafts=True, profile=profile))['units'][0]
        self.assertEqual([(o['kind'], o['value']) for o in ops], [(o['kind'], o['value']) for o in other['ops']])
        for bad in ('Palette = bad', 'SPLIT ARGS, ",", Palette', 'ARRAYCOPY "ARGS", "Palette"',
                    'VARSET Palette', 'SharedScore:(RAND:3) = 1', 'RETURN RAND(0)',
                    'PRINTDATA\nENDDATA', 'PRINTDATA\nDATAFORM text', 'ARRAYCOPY "SharedScore", "ARGS"'):
            sample.write_text('@SYSTEM_TITLE\n#DIMS CONST Palette = "x"\n' + bad, encoding='utf-8')
            with self.assertRaises(ValueError, msg=bad):
                compile_pack(source, profile=profile)

    def test_ir16_adaptations_and_boundaries(self):
        p = Profile.native_rules()
        source = self.root / 'erb'
        source.mkdir()
        a = source / 'sample.erb'
        a.write_text('@SYSTEM_TITLE\nTRYCALLFORM Leaf{ARG}\nCALLF Paint(2)\nCALLF Note()\n'
                     '@Leaf1\n; reserved\n@Leaf1\nIF ARG\nGOTO 完成\nENDIF\nRETURN\n$完成\n'
                     'SETCOLOR Shade("x")\nSETBGCOLOR GETDEFCOLOR()\nSETCOLOR CFLAG:1:2\n'
                     '@Shade(ARGS)\n#FUNCTION\nSELECTCASE TOUPPER(ARGS)\nCASE "X", "Y"\n'
                     'RETURNF 0xA0B0C0\nENDSELECT\n@Paint(Pigment)\n#FUNCTION\n#DIM Pigment\n'
                     'VARSET LOCALS\nLOCAL = Pigment\n@Note\n#FUNCTIONS\n#DIMS DYNAMIC BufferText, 3\n'
                     '#DIMS Palette, 2 = "A", "B"\nVARSET ARGS\nBufferText:1 \'= CHARATU(Palette,0)\n'
                     'LOCAL = STRLENSU(BufferText:1)', encoding='utf-8')
        units = json.loads(compile_pack(source, profile=p))['units']
        entry, leaf, shade, paint, note = units
        self.assertEqual(leaf['placeholders'][0]['header'][0], 5)
        self.assertEqual(leaf['ops'][1]['value'], 4)
        self.assertEqual(leaf['ops'][4]['value']['target'], 2)
        self.assertEqual([u['value']['type'] for u in entry['ops'][1:]], ['Method', 'TextMethod'])
        self.assertEqual([u['ops'][-1]['value'] for u in (shade, paint)], [0, 0])
        self.assertEqual(note['private'][1]['initial'], ['A', 'B'])
        self.assertEqual(note['ops'][-1]['value']['text'], '')
        story = Session().build(source, p).draft(a.name)
        self.assertIn('占位', story)
        folder = self.root / 'draft'
        folder.mkdir()
        (folder / 'sample.story').write_text(story, encoding='utf-8')
        other = json.loads(compile_pack(folder, profile=p, drafts=True))['units']
        self.assertEqual(len(other[1]['placeholders']), 1)
        for x, y in zip(units, other, strict=True):
            self.assertEqual([(op['kind'], op['value']) for op in x['ops']],
                             [(op['kind'], op['value']) for op in y['ops']])
        a.write_bytes(b'@SYSTEM_TITLE\nCALL Leaf\n@Leaf\nSETCOLOR 3\n@Leaf\n; inert')
        reverse = json.loads(compile_pack(source, profile=p))['units']
        self.assertEqual((reverse[0]['ops'][0]['value']['target'], reverse[1]['placeholders'][0]['header'][0]), (1, 5))
        a.write_text('@SYSTEM_TITLE\nIF ARG\nGOTO 开\nELSEIF ARG:1\nGOTO 末\nENDIF\nRETURN\n'
                     '$开\nIF ARG:2\nWAIT\nENDIF\nRETURN\n$末\nSETCOLOR 1', encoding='utf-8')
        adapted = Session().build(source, p)
        self.assertIn('前跳 10', adapted.draft(a.name))
        self.assertEqual([op.kind for op in adapted.files[a.name][0].ops][:6],
                         ['if', 'elseif', 'forward', 'else', 'return', 'end'])
        for body in ('@A\nWAIT\n@A\nRETURN', '@A\nWAIT\n@A\n[SKIPSTART]\n[SKIPEND]',
                     '@A\nGOTO b\nIF 1\n$b\nWAIT\nENDIF', '@A\n#DIMS DYNAMIC NewText = "x"\nWAIT',
                     '@A\nGOTO b\nREPEAT 2\nREND\n$b\nWAIT', '@A\n#DIMS NewText\nNewText:1 = x'):
            a.write_text('@SYSTEM_TITLE\nWAIT\n' + body, encoding='utf-8')
            with self.assertRaises(ValueError, msg=body):
                compile_pack(source, profile=p)

    def test_ir15_text_conditions_and_origins(self):
        profile = Profile.native_rules()
        entry, extra = self.root / 'a.erb', self.root / 'b.erb'
        entry.write_bytes(b'@SYSTEM_TITLE\nTRYCALLFORM Leaf{ARG}\n'
                          b'PRINTFORML \\@ ARG ? %Caption(3)% # {RAND:2} \\@\n'
                          b'SETCOLOR GETCOLOR()\nSETBGCOLOR MAX(1,2)\n'
                          b'@Caption(ARGS)\n#FUNCTIONS\nRETURNF ARGS\n@Leaf1\nWAIT')
        extra.write_bytes(b'; second declaration\n@Leaf1\nWAIT')
        packet = json.loads(compile_pack(self.root, profile=profile))
        title, method, leaf = packet['units']
        self.assertEqual([u['returns'] for u in packet['units']], [None, 'str', None])
        self.assertEqual(method['ops'][0]['kind'], 'return-text-method')
        branch = title['ops'][1]['value']['fragments'][0]
        self.assertEqual(branch['type'], 'ConditionalText')
        call = branch['yes']['fragments'][0]
        self.assertEqual((call['type'], call['target'], call['args'][0]['name']), ('TextMethod', 1, 'TOSTR'))
        self.assertEqual(branch['no']['fragments'][0]['type'], 'Draw')
        origin, = leaf['origins']
        self.assertEqual((origin['source'], origin['header'][0], origin['ops'][0][0]), (1, 2, 3))
        build = Session().build(self.root, profile)
        copy = self.root / 'draft'
        copy.mkdir()
        for file in (entry, extra):
            (copy / (file.stem + '.story')).write_text(build.draft(file.name), encoding='utf-8')
        other = json.loads(compile_pack(copy, profile=profile, drafts=True))
        self.assertEqual(other['units'][0]['ops'][1]['value']['fragments'][0], branch)
        self.assertEqual(len(other['units'][2]['origins']), 1)
        extra.write_bytes(b'@Leaf1\n#DIM SecretSlot\nWAIT')
        with self.assertRaises(ValueError):
            compile_pack(self.root, profile=profile)
        session = Session()
        entry.write_bytes(b'@SYSTEM_TITLE\nPRINTFORM \\@1?ok#%Caption()%\\@')
        extra.write_bytes(b'@Caption\n#FUNCTIONS\nRETURNF "ok"')
        self.assertTrue(session.build(self.root, profile).files[entry.name][0].ops)
        extra.write_bytes(b'@Caption\n#FUNCTIONS\nRETURNF 1')
        self.assertEqual(session.build(self.root, profile).files[entry.name][0].issues[0].code, 'callee')
        extra.write_bytes(b'@Caption\n#FUNCTION\nRETURNF 1')
        self.assertFalse(session.build(self.root, profile).files[entry.name][0].ops)

    def test_output_fixed_percent_padding(self):
        from tools.n01.pack import _pack

        profile = Profile.native_rules()
        entry = self.root / 'berth.erb'
        raw = (b'@SYSTEM_TITLE\n#LOCALSIZE 2\n#LOCALSSIZE 2\n#DIMS SailName,2\n'
               b'PRINTFORML %LOCALS:1,4%|%SailName:1,8,RIGHT%|%TOSTR(LOCAL:1),3,LEFT%\n'
               b'PRINTFORM %TOSTR(7),0%:%ARGS,4096,RIGHT%\nRETURN 0')
        entry.write_bytes(raw)
        build = Session().build(self.root, profile, native=True)
        ops = json.loads(_pack(build))['units'][0]['ops']
        self.assertEqual([op['kind'] for op in ops], ['format', 'newline', 'format', 'return'])
        fields = []
        for op in (ops[0], ops[2]):
            line, begin, end = op['at']
            self.assertEqual(raw[begin:end], raw.splitlines()[line - 1])
            fields.extend(op['value']['fragments'][::2])
        self.assertEqual([(p['type'], p['width'], p['align']) for p in fields],
                         [('PaddedText', w, a) for w, a in ((4, None), (8, 'RIGHT'), (3, 'LEFT'),
                                                           (0, None), (4096, 'RIGHT'))])
        self.assertEqual([p['value'] for p in fields], [dict(type='Slot', bank='LOCALS', indices=[1]),
                         dict(type='Slot', bank='SailName', indices=[1]), dict(type='Builtin', name='TOSTR',
                         args=[dict(type='Slot', bank='LOCAL', indices=[1])]), dict(type='Builtin', name='TOSTR',
                         args=[7]), dict(type='Slot', bank='ARGS', indices=[0])])
        self.assertIn('%TOSTR(LOCAL:1),3,LEFT%', build.draft(entry.name))
        for before, after in ((b'LOCALS:1', b'LOCALS:2'), (b'SailName:1', b'SailName:2'),
                              (b'LOCAL:1', b'LOCAL:2'), (b'LOCAL:1', b'RAND:2'), (b'LOCAL:1', b'BerthRead()'),
                              (b'4096', b'4097'), (b'8,RIGHT', b'8,CENTER'), (b'PRINTFORML', b'LOCALS =')):
            entry.write_bytes(raw.replace(before, after) + b'\n@BerthRead\n#FUNCTION\nRETURNF 1')
            with self.assertRaises(ValueError, msg=after):
                compile_pack(self.root, profile=profile)

    def test_printlc_plain_left_padded_no_newline(self):
        profile = Profile.native_rules()
        entry = self.root / 'printlc.erb'
        raw = '@SYSTEM_TITLE\nPRINTLC 已使用 50%{RAND:2}\nRETURN 0'.encode()
        entry.write_bytes(raw)
        packet = json.loads(compile_pack(self.root, profile=profile))
        ops = packet['units'][0]['ops']
        self.assertEqual([op['kind'] for op in ops], ['format-lc', 'return'])
        self.assertEqual(ops[0]['value'], '已使用 50%{RAND:2}')
        self.assertIsInstance(ops[0]['value'], str)
        line, begin, end = ops[0]['at']
        self.assertEqual(raw[begin:end], raw.splitlines()[line - 1])
        for bad in (b'PRINTSINGLEFORMS 1', b'PRINTLCK 1'):
            entry.write_bytes(b'@SYSTEM_TITLE\n' + bad + b'\nRETURN 0')
            with self.assertRaises(ValueError, msg=bad):
                compile_pack(self.root, profile=profile)

    def test_ir45_padded_name_tables(self):
        profile = Profile.native_rules()
        entry = self.root / 'tables.erb'
        raw = (b'@SYSTEM_TITLE\nPRINTFORML %TALENTNAME:LOCAL,6,RIGHT%:%ABLNAME:2,8,LEFT%:'
               b'%CALLNAME:LOCAL,10,RIGHT%:%CALLNAME:MASTER,12,LEFT%\nRETURN 0')
        entry.write_bytes(raw)
        packet = json.loads(compile_pack(self.root, profile=profile))
        parts = packet['units'][0]['ops'][0]['value']['fragments']
        self.assertEqual([(p['type'], p['value']['bank'], p['value']['indices'], p['width'], p['align'])
                          for p in parts if isinstance(p, dict)],
                         [('PaddedText', 'TALENTNAME', ['LOCAL'], 6, 'RIGHT'),
                          ('PaddedText', 'ABLNAME', [2], 8, 'LEFT'),
                          ('PaddedText', 'CALLNAME', ['LOCAL'], 10, 'RIGHT'),
                          ('PaddedText', 'CALLNAME', ['MASTER'], 12, 'LEFT')])
        for bad in (b'LOCAL,4097', b'(LOCAL + 1),6', b'CALLNAME:LOCAL,4097',
                    b'CALLNAME:(LOCAL + 1),6,LEFT', b'CALLNAME:LOCAL,LOCAL,LEFT',
                    b'CALLNAME:LOCAL,6,CENTER'):
            entry.write_bytes(raw.replace(b'CALLNAME:LOCAL,10,RIGHT', bad)
                              if bad.startswith(b'CALLNAME') else raw.replace(b'LOCAL,6', bad))
            with self.assertRaises(ValueError, msg=bad):
                compile_pack(self.root, profile=profile)

    def test_ir44_display_reads_and_shadows(self):
        from tools.n01.symbols import PackageNames, builtin_conflicts

        reads = b'#LOCALSIZE MAX(1,2)\n;#; PRINTFORM %GETFONT()%'
        self.assertFalse(builtin_conflicts(reads, PackageNames(), erb=True))
        for shadow in (b'@GETFONT', b'#DIMS GETFONT', b';#; PRINTFORM @GETFONT'):
            self.assertIn('GETFONT', builtin_conflicts(reads + b'\n' + shadow, PackageNames(), erb=True))

        entry = self.root / 'display.erb'
        raw = b'@SYSTEM_TITLE\nGETFONT\nGETSTYLE\nGETDEFCOLOR\nRETURN 0'
        entry.write_bytes(raw)
        profile = Profile.native_rules()
        ops = json.loads(compile_pack(self.root, profile=profile))['units'][0]['ops']
        self.assertEqual([(op['kind'], op['value']['dest'], op['value']['value']['name']) for op in ops[:-1]], [
            ('string-store', dict(type='Slot', bank='RESULTS', indices=[0]), 'GETFONT'),
            ('store', dict(type='Slot', bank='RESULT', indices=[0]), 'GETSTYLE'),
            ('store', dict(type='Slot', bank='RESULT', indices=[0]), 'GETDEFCOLOR')])
        for bad in (raw.replace(b'GETFONT', b'GETFONT 1'), raw + b'\n@GETSTYLE\nRETURN 0'):
            entry.write_bytes(bad)
            with self.assertRaises(ValueError):
                compile_pack(self.root, profile=profile)

    def test_ir43_native_call_and_live_operands(self):
        profile = Profile.native_rules()
        src, draft = self.root / 'src', self.root / 'draft'
        src.mkdir()
        draft.mkdir()
        entry = src / 'bell.erb'
        raw = ('@SYSTEM_TITLE\nCALL Bell(0b10,0x1F)\nRETURN Ring(1)\n'
               '@Bell(ARG,ARGS)\nREPEAT ARG:0\nPRINTFORML %ITEMNAME:ARG,6,RIGHT%:%GETCONFIGS("FONT NAME")%\nREND\n'
               'LOCAL = CSVTALENT(9, GETNUM(TALENT,"Clear"))\nLOCAL:1 = TALENT:ARG:GETNUM(TALENT,"Clear")\n'
               'RETURN GETCONFIG("FONT SIZE"), MESSKIP()\n@Ring(PLAYER)\n#FUNCTION\n'
               'RETURNF RAND(MIN(PLAYER, PLAYER - ARG), MAX(PLAYER, PLAYER + ARG) + 1)')
        entry.write_bytes(raw.encode())
        story = Session().build(src, profile).draft(entry.name)
        (draft / 'bell.story').write_bytes(story.encode())

        def ops(root):
            packet = json.loads(compile_pack(root, drafts=root == draft, profile=profile))
            return [[(op['kind'], op['value']) for op in u['ops']] for u in packet['units']]

        wire = ops(src)
        self.assertEqual(wire, ops(draft))
        self.assertEqual(wire[0][0][1]['args'], [2, dict(type='Builtin', name='TOSTR', args=[31])])
        self.assertEqual(wire[1][0][1]['limit'], dict(type='Slot', bank='ARG', indices=[0]))
        for before, after in (('CALL Bell(0b10,0x1F)', 'TRYCALL Bell(2,31)'), ('0x1F', '0x8000000000000000'),
                              ('REPEAT ARG:0', 'REPEAT ARG:LOCAL'), ('"FONT NAME"', 'ARGS'),
                              ('6,RIGHT', '4097,RIGHT'), ('Ring(1)', 'Ring()')):
            entry.write_bytes(raw.replace(before, after).encode())
            with self.subTest(after=after), self.assertRaises(ValueError):
                compile_pack(src, profile=profile)

    def test_native_method_string_conversion(self):
        profile = Profile.native_rules()
        session = Session()
        entry, methods = self.root / 'a.erb', self.root / 'b.erb'
        entry.write_bytes(b'@SYSTEM_TITLE\nTRYCALLFORM Leaf{ARG}\nRETURN ReadTag(ReadTag(RAND:8), 5)')
        raw = b'@ReadTag(ARGS, ARG)\n#FUNCTION\nRETURNF ARG\n'
        methods.write_bytes(raw + b'[SKIPSTART]\n@Leaf1\nBAD\n@Leaf1\nBAD\n[SKIPEND]')
        first = session.build(self.root, profile)
        draft = first.draft(entry.name)
        self.assertIn('readtag(TOSTR(readtag(TOSTR(RAND:8), 0)), 5)', draft)
        wire = json.loads(compile_pack(self.root, profile=profile))['units'][0]['ops'][1]['value']
        outer, inner = wire['args'][0], wire['args'][0]['args'][0]
        self.assertEqual((wire['type'], outer['name'], inner['type']), ('Method', 'TOSTR', 'Method'))
        self.assertEqual(inner['args'][0]['name'], 'TOSTR')
        self.assertEqual(json.dumps(wire).count('"Draw"'), 1)
        methods.write_bytes(raw + b'@ToStr\nWAIT')
        self.assertEqual(session.build(self.root, profile).files[entry.name][0].issues[0].code, 'argument-type')
        methods.write_bytes(raw + b'[SKIPSTART]\n@Leaf1\n[IF_DEBUG]\n[ENDIF]\n[SKIPEND]')
        self.assertEqual(session.build(self.root, profile).files[entry.name][0].issues[0].code, 'dynamic-coverage')
        methods.write_bytes(raw + b'@Leaf1\nWAIT\n@Leaf1\nWAIT')
        packet = json.loads(compile_pack(self.root, profile=profile))
        self.assertEqual(len(packet['units']), 3)
        self.assertEqual(packet['units'][2]['origins'][0]['header'][0], 6)
        methods.write_bytes(raw + b'@Leaf1\nWAIT\n@Leaf1\nRETURN 1')
        with self.assertRaises(ValueError):
            compile_pack(self.root, profile=profile)

    def test_native_method_tail_defaults(self):
        profile = Profile.native_rules()
        session = Session()
        entry, methods = self.root / 'a.erb', self.root / 'b.erb'
        entry.write_bytes(b'@SYSTEM_TITLE\nPRINTFORM {Outer(Inner())}\nRETURN Inner("given")')
        declarations = b'@Inner(ARGS, ARG=4)\n#FUNCTION\nRETURNF ARG\n@Outer(ARG, ARG:1=-2)\n#FUNCTION\nRETURNF ARG'
        methods.write_bytes(declarations)
        first = session.build(self.root, profile)
        draft = first.draft(entry.name)
        self.assertIn('outer(inner("", 4), (-2))', draft)
        wire = json.loads(compile_pack(self.root, profile=profile))['units'][0]['ops']
        outer = wire[0]['value']['fragments'][0]
        inner = outer['args'][0]
        self.assertEqual((outer['type'], inner['type']), ('Method', 'Method'))
        self.assertEqual(inner['args'], [dict(type='Literal', text=''), 4])
        self.assertEqual(wire[1]['value']['args'], [dict(type='Literal', text='given'), 4])
        methods.write_bytes(declarations.replace(b'ARG=4', b'ARG=7'))
        changed = session.build(self.root, profile)
        self.assertEqual(changed.reused, 1)
        self.assertIn('inner("", 7)', changed.draft(entry.name))
        self.assertEqual(first.draft(entry.name), draft)
        for call, code in ((b'Outer("x")', 'argument-type'), (b'Inner("x",2,3)', 'arity')):
            entry.write_bytes(b'@SYSTEM_TITLE\nRETURN ' + call)
            self.assertEqual(session.build(self.root, profile).files[entry.name][0].issues[0].code, code)

    def test_ir14_shared_choice_catch_and_draft(self):
        profile = Profile.native_rules()
        header = self.root / '0.erh'
        header.write_bytes(b'; declared once\n#DIM LastScore\n#DIMS SAVEDATA LastWord, 2')
        source = self.root / 'one.erb'
        source.write_bytes(b'@SYSTEM_TITLE\nLastScore = ARG == 0 ? 5 # 7 / ARG\n'
                           b'LastWord:1 = yes;{LastScore}\nTRYCCALLFORM Item{LastScore}\n'
                           b'IF GROUPMATCH(LastScore,5,7)\nLastWord:1 += "!"\nENDIF\n'
                           b'CATCH\nRESULTS \'= LastWord:1\nENDCATCH\n'
                           b'@Item5\nCSTR:(ARG:1):0 = %LastWord:1%\nCSTR:TARGET:0 += LOCALS\n'
                           b'RETURN STRCOUNT(LastWord:1,"!")')
        packet = json.loads(compile_pack(self.root, profile=profile))
        self.assertEqual(packet['shared'], [dict(name='LastScore', kind='int', size=1, second=None, chara=False, save=False, source=0, line=2),
                                            dict(name='LastWord', kind='str', size=2, second=None, chara=False, save=True, source=0, line=3)])
        ops = packet['units'][0]['ops']
        self.assertEqual(ops[0]['value']['value']['type'], 'Choice')
        self.assertEqual(ops[1]['value']['dest'], dict(type='Slot', bank='LastWord', indices=[1]))
        self.assertEqual([o['kind'] for o in ops[2:]], ['try-catch-form', 'if', 'append-text', 'end',
                                                        'catch', 'string-store', 'end-catch'])
        self.assertEqual(packet['units'][1]['ops'][0]['value']['dest']['indices'][0]['type'], 'Index')
        build = Session().build(self.root, profile)
        copy = self.root / 'draft'
        copy.mkdir()
        (copy / '0.erh').write_text(build.shared_header(), encoding='utf-8')
        (copy / 'one.story').write_text(build.draft(source.name), encoding='utf-8')
        other = json.loads(compile_pack(copy, profile=profile, drafts=True))
        self.assertTrue(other['shared'][1]['save'])
        for pair in zip(packet['units'], other['units'], strict=True):
            left, right = ([(op['kind'], op['value']) for op in u['ops']] for u in pair)
            self.assertEqual(left, right)

    def test_native_text_stores_and_builtins(self):
        profile = Profile.native_rules()
        source = self.root / 'forms.erb'
        source.write_text(
            '@SYSTEM_TITLE\nRESULTS =  \\sraw; %TOSTR(Probe(2))%\\t  \nLOCALS =\n'
            'ARGS \'= "literal;{1}" ; comment\nSTR \'= REPLACE(ARGS,"a","b")\n'
            'SAVESTR \'= SUBSTRING(STR,1,2)\nTSTR \'= SUBSTRINGU(SAVESTR,0)\n'
            'GLOBALS = %ARGS%\nCSTR:1 \'= GLOBALS\n'
            'RETURN MAX(MIN(3,4),LIMIT(ABS(-2),0,9),GETBIT(3,1),INRANGE(2,1,4),'
            'FINDELEMENT(FLAG,7),STRLENS(ARGS),STRFIND(ARGS,"l"),TOINT("2"),ISNUMERIC(ARGS))\n'
            '@Probe(ARG)\n#FUNCTION\nRETURNF ARG', encoding='utf-8')
        with self.assertRaises(ValueError):
            compile_pack(self.root)
        ops = json.loads(compile_pack(self.root, profile=profile))['units'][0]['ops']
        self.assertEqual((ops[0]['kind'], ops[0]['value']['type']), ('text-store', 'TextStore'))
        fragments = ops[0]['value']['value']['fragments']
        self.assertEqual(fragments[0], 'raw; ')
        self.assertEqual(fragments[1]['args'][0]['target'], 1)
        self.assertEqual(ops[1]['value']['value'], '')
        self.assertEqual(ops[2]['value']['value'], dict(type='Literal', text='literal;{1}'))
        self.assertEqual(ops[3]['kind'], 'string-store')
        self.assertEqual(ops[7]['value']['dest']['indices'], ['TARGET', 1])
        self.assertEqual(ops[8]['value']['type'], 'Builtin')
        copy = self.root / 'copy'
        copy.mkdir()
        (copy / 'forms.story').write_text(Session().build(self.root, profile).draft(source.name), encoding='utf-8')
        other = json.loads(compile_pack(copy, drafts=True, profile=profile))['units'][0]['ops']
        self.assertEqual([(o['kind'], o['value']) for o in ops], [(o['kind'], o['value']) for o in other])

    def test_native_rules_package_and_draft(self):
        profile = Profile.native_rules()
        source = self.root / 'scene.erb'
        source.write_bytes(b'@SYSTEM_TITLE\nTRYCALLFORM Scene{Judge(TALENT:4)}\n'
                           b'TRYCALLFORM Absent%RESULTS%\nPRINTFORML %CSVCSTR(7, 2)%\n'
                           b'@Judge(ARG)\n#FUNCTION\nIF ARG\nRETURNF RAND:5\n'
                           b'ELSEIF FLAG:2\nRETURNF 1\nELSE\nRETURNF 0\nENDIF\n'
                           b'@Scene1(ARG)\nRETURN ARG')
        with self.assertRaises(ValueError):
            compile_pack(self.root)
        packet = json.loads(compile_pack(self.root, profile=profile))
        entry, method, _ = packet['units']
        op = entry['ops'][0]
        self.assertEqual((op['kind'], op['exact_target']), ('try-form', None))
        term = op['value']['fragments'][1]
        self.assertEqual((term['type'], term['target'], term['args'][0]['indices']), ('Method', 1, ['TARGET', 4]))
        self.assertEqual(entry['ops'][2]['value']['fragments'], [dict(type='CsvText', number=7, index=2)])
        self.assertEqual(method['ops'][1]['value'], dict(type='Draw', bound=5, modulo=None))
        self.assertEqual([op['kind'] for op in method['ops'][-2:]], ['end', 'return-method'])
        self.assertEqual(method['ops'][-1]['value'], 0)
        draft = Session().build(self.root, profile).draft(source.name)
        copy = self.root / 'copy'
        copy.mkdir()
        (copy / 'scene.story').write_bytes(draft.encode())
        other = json.loads(compile_pack(copy, drafts=True, profile=profile))
        for a, b in zip(packet['units'], other['units'], strict=True):
            self.assertEqual([(x['kind'], x['value']) for x in a['ops']], [(x['kind'], x['value']) for x in b['ops']])

    def test_mixed_style_plain_wire_roundtrip(self):
        source = self.root / 'mix.erb'
        source.write_bytes(('@SYSTEM_TITLE\nCALL panel("x",7)\nCALL panel\nRETURN 0\n'
                            '@panel(ARGS, Ink, Face)\n#DIM Face\n#DIM STATIC Ink, 1\n'
                            'Ink = GETCOLOR()\nFONTSTYLE Face\nSETCOLOR Ink\n'
                            'PRINTPLAINFORM [42]%ARGS%{GETSTYLE()}%"中",3,LEFT%\nRETURN 0').encode())
        packet = json.loads(compile_pack(self.root))
        first, panel = packet['units']
        self.assertEqual([p['dest']['bank'] for p in panel['params']], ['ARGS', 'Ink', 'Face'])
        self.assertEqual([p['default'] for p in panel['params']], [dict(type='Literal', text=''), 0, 0])
        self.assertEqual(first['ops'][1]['value']['args'], [])
        save, style, ink, plain, ret = panel['ops']
        self.assertEqual(save['value']['value'], dict(type='StyleRead', name='GETCOLOR'))
        self.assertEqual(style['value'], dict(type='Slot', bank='Face', indices=[0]))
        self.assertEqual(ink['value'], dict(type='Slot', bank='Ink', indices=[0]))
        self.assertEqual((plain['kind'], ret['kind']), ('plain-format', 'return'))
        self.assertEqual(plain['value']['fragments'][-2:], [dict(type='StyleRead', name='GETSTYLE'),
                         dict(type='PaddedLiteral', text='中', width=3, align='LEFT')])
        copy = self.root / 'copy'
        copy.mkdir()
        (copy / 'mix.story').write_bytes(Session().build(self.root).draft(source.name).encode())
        restored = json.loads(compile_pack(copy, drafts=True))
        for a, b in zip(packet['units'], restored['units'], strict=True):
            self.assertEqual(a['params'], b['params'])
            self.assertEqual([(x['kind'], x['value']) for x in a['ops']], [(x['kind'], x['value']) for x in b['ops']])

    def test_source_map_and_bound_nested_call(self):
        (self.root / '0.erh').write_bytes(b'#DEFINE LIMIT_VALUE 7')
        raw = (b'\xef\xbb\xbf; keep this comment out of the pack\r\n@SYSTEM_TITLE\r\n'
               b'CALLFORM Show{2}, Score(LIMIT_VALUE) + 1\r\nRETURN 0')
        source = self.root / 'a.erb'
        source.write_bytes(raw)
        (self.root / 'b.erb').write_bytes(b'@Show2(fuel)\n#DIM fuel\nRETURN fuel\n'
                                         b'@Score(ARG)\n#FUNCTION\nRETURNF ARG')
        with self.assertRaises(ValueError):  # no method policy in the default CLI profile
            compile_pack(self.root)
        profile = Profile(config='original-fixture', verified_methods=('Score',))
        data = compile_pack(self.root, profile=profile)
        self.assertEqual(source.read_bytes(), raw)
        self.assertNotIn(b'keep this comment', data)
        self.assertNotIn(b'CALLFORM', data)
        pack = json.loads(data)
        self.assertEqual((pack['format'], pack['compiler'], pack['ir']), ('n01-native-1', 'n01.77', 66))
        self.assertEqual(pack['sources'][1], dict(path='a.erb', digest=sha256(raw).hexdigest(), encoding='utf-8-sig'))
        title, scene, method = pack['units']
        self.assertEqual([u['source'] for u in pack['units']], [1, 2, 2])
        self.assertEqual([scene['name'], method['name']], ['Show2', 'Score'])
        self.assertEqual(method['method'][0], 5)
        self.assertEqual(scene['private'][0]['type'], 'Private')
        self.assertEqual(scene['params'][0]['dest'], dict(type='Slot', bank='fuel', indices=[0]))
        op = title['ops'][0]
        self.assertEqual(raw[slice(*op['at'][1:])], raw.splitlines()[2])
        self.assertEqual(op['exact_target'], 'Show2')
        call = op['value']
        self.assertEqual((call['type'], call['name'], call['target']), ('Call', 'show2', 1))
        self.assertEqual(call['args'][0]['args'][0], dict(type='Method', name='score', args=[7], target=2))

    def test_round_trip_and_static_slots(self):
        source = self.root / 'a.erb'
        source.write_bytes('@SYSTEM_TITLE\nSAVEDATA 9, "雨, ;后" ; note\nLOADDATA 0\nRETURN 9223372036854775807'.encode())
        draft = Session().build(self.root).draft('a.erb')
        self.assertIn('场景 SYSTEM_TITLE\n存档 9, "雨, ;后"\n读档 0', draft)
        folder = self.root / 'drafts'
        folder.mkdir()
        original = json.loads(compile_pack(self.root))
        (folder / 'a.story').write_bytes(draft.encode())
        restored = json.loads(compile_pack(folder, drafts=True))
        for packet in (original, restored):
            self.assertEqual([(op['kind'], op['value']) for op in packet['units'][0]['ops']],
                             [('save', [9, '雨, ;后']), ('load', 0), ('return', 2**63 - 1)])
        with patch('tools.n01.batch.bind') as bind:
            for mode in (True, False):
                with self.assertRaisesRegex(ValueError, 'source mode'):
                    compile_pack(self.root, drafts=mode)
            bind.assert_not_called()

    def test_csv_layout_rejected_before_output(self):
        output = self.root / 'out.json'
        (self.root / 'a.erb').write_bytes(b'@SYSTEM_TITLE\nRETURN 0')
        for name in ('FLAG.CSV', 'data/FLAG.CSV', 'CSV/sub/FLAG.CSV'):
            table = self.root / name
            table.parent.mkdir(parents=True, exist_ok=True)
            table.write_bytes(b'7,GardenSeed\n')
            with self.subTest(name=name), patch('sys.argv', ['pack', str(self.root), str(output)]), \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main(), 2)
                self.assertIn(f'{name}:1: expected CSV/', err.getvalue())
                self.assertFalse(output.exists())
            table.unlink()
        (self.root / 'CSV/flag.csv').write_bytes(b'7,GardenSeed\n')
        self.assertTrue(compile_pack(self.root))

    def test_native_wire_boundaries_before_publication(self):
        source, output = self.root / 'limits.erb', self.root / 'out.json'
        total = ' + '.join(['1'] * 30)
        bits = 'INVERTBIT FLAG:7' + ', 1' * 64
        cases = 'SELECTCASE 2\nCASE 0, 2 TO 2\nRETURN 1\nENDSELECT'
        # The same expression reaches depth 63 in RETURN and 64 under Store.
        source.write_bytes((f'@SYSTEM_TITLE\nCALL 雨棚\n{bits}\nFLAG:7 = {total}\n{cases}\n'
                            f'RETURN {total}\n@雨棚\nRETURN 0').encode())
        ops = json.loads(compile_pack(self.root))['units'][0]['ops']
        self.assertEqual(ops[0]['value']['name'], '雨棚')
        self.assertEqual(ops[1]['value']['bits'], [1] * 64)
        for body, line, message in (
                ('RETURN ' + total + ' + 1', 2, 'JSON depth'),
                ('CALL Straße\n@Straße\nRETURN 0', 2, 'incompatible native call spelling'),
                (cases.replace('2 TO 2', '2 TO 1'), 3, 'reversed CASE'),
                (bits + ', 1', 2, 'expected 1 to 64')):
            source.write_bytes(('@SYSTEM_TITLE\n' + body).encode())
            with self.subTest(message=message), patch('sys.argv', ['pack', str(self.root), str(output)]), \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main(), 2)
                self.assertIn(f'limits.erb:{line}: {message}', err.getvalue())
                self.assertFalse(output.exists())

    def test_fail_closed_and_no_clobber(self):
        source = self.root / 'unit.erb'
        output = self.root / 'out.json'
        source.write_bytes(b'@Helper\nRETURN 1')
        self.assertTrue(Session().build(self.root).draft(source.name))
        with self.assertRaisesRegex(ValueError, 'SYSTEM_TITLE'):
            compile_pack(self.root)
        for body in ('@system_title\nRETURN 0', 'CALL missing', 'CALLFORM %ARGS%', 'RETURN RAND:7',
                     'LOADDATA ARG', 'LOADDATA -1', 'LOADDATA 10', 'LOADDATA 0, 1',
                     'SAVEDATA 0, ARGS', 'SAVEDATA 1+1, "x"', 'SAVEDATA 0, "x", 2'):
            source.write_bytes(('@SYSTEM_TITLE\n' + body).encode())
            with self.subTest(body=body), self.assertRaisesRegex(ValueError, 'unit.erb:'):
                compile_pack(self.root)
        source.write_bytes(b'@SYSTEM_TITLE(ARG)\nRETURN 0')
        with self.assertRaisesRegex(ValueError, 'unit.erb:1:'):
            compile_pack(self.root)
        source.write_bytes(b'@SYSTEM_TITLE\nRETURN 0')
        header = self.root / 'a.erh'
        with patch('sys.argv', ['pack', str(self.root), str(output)]), contextlib.redirect_stderr(io.StringIO()) as err:
            header.write_bytes(b'; example\n#DIM unsupported')
            self.assertNotEqual(main(), 0)
            self.assertIn('a.erh:2:', err.getvalue())
            self.assertFalse(output.exists())
            header.write_bytes(b'; example')
            self.assertEqual(main(), 0)
            previous = output.read_bytes()
            source.write_bytes(b'@SYSTEM_TITLE\nRETURN 1')
            self.assertNotEqual(main(), 0)
            self.assertEqual(output.read_bytes(), previous)
