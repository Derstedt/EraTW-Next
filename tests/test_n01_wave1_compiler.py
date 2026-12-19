"""Wave-1 DS-1 compiler checks for native instruction and binding shapes."""
import json
from pathlib import Path
import tempfile
import unittest

from tools.n01.batch import Build, Profile, Session
from tools.n01.compiler import lower
from tools.n01.pack import compile_pack
from tools.n01.symbols import BUILTINS, Shared, Symbols
from tools.n01.terms import Builtin, DataGroups, Draw, Invalid, RandomRange, Slot, expression


def compile_unit(text: str, **symbols_kwargs):
    options = dict(native=True, macro_names=set(), builtins=BUILTINS, compati_rand=False)
    options.update(symbols_kwargs)
    symbols = Symbols(**options)
    unit, = lower(text.encode('utf-8'), author=False, aliases={}, symbols=symbols)
    return unit


class Wave1CompilerTests(unittest.TestCase):
    def test_instruction_shapes_and_timed_wait_slot(self):
        unit = compile_unit('@Work\n#DIM WORKVAL\nWORKVAL = 100\nTWAIT WORKVAL, 0\n'
                            'HTML_PRINT "x"\nHTML_PRINT @"x{WORKVAL}"\nSPRITECREATE "img", 0\n'
                            'SPRITEDISPOSE "img"\nGDRAWSPRITE 0, "img", 1, 2, 3, 4\n'
                            'LIMIT 5, 0, 10\nRETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        kinds = [op.kind for op in unit.ops]
        for kind in ('timed-wait', 'html-print', 'sprite-create', 'sprite-dispose', 'gdraw-sprite', 'limit'):
            self.assertIn(kind, kinds)
        wait = next(op.value for op in unit.ops if op.kind == 'timed-wait')
        self.assertEqual(wait, (Slot('WORKVAL', (0,)), 0))
        self.assertEqual(kinds.count('html-print'), 2)
        # Percent interpolation requires a string; WORKVAL is an integer.
        wrong = compile_unit('@Work\n#DIM WORKVAL\nHTML_PRINT @"x%WORKVAL%"\nRETURN\n')
        self.assertEqual(wrong.issues[0].code, 'symbol')
        self.assertFalse(wrong.ops)
        sorted_unit = compile_unit('@Work\n#DIMS WORDS, 4\nARRAYSORT WORDS, BACK, 0, 2\nRETURN\n')
        self.assertFalse(sorted_unit.issues, sorted_unit.issues)
        sort, = (op for op in sorted_unit.ops if op.kind == 'array-sort')
        self.assertEqual(sort.value[0], Slot('WORDS', (0,)))
        self.assertEqual(sort.value[1:], ('BACK', 0, 2))
        branch = compile_unit('@Work\n#DIM WORKVAL\nIF WORKVAL\nWORKVAL = 1\nELSE\nWORKVAL = 2\nENDIF\nRETURN\n')
        self.assertFalse(branch.issues, branch.issues)
        else_op, = (op for op in branch.ops if op.kind == 'else')
        self.assertIsNone(else_op.value)
        self.assertIsNotNone(else_op.at)
        function = compile_unit('@Work(PARAM_A, PARAM_B = -1)\n#FUNCTION\n#DIM DYNAMIC PARAM_A\n'
                                '#DIM DYNAMIC PARAM_B\nRETURNF PARAM_A + PARAM_B\n',
                                methods=frozenset({'work'}))
        self.assertFalse(function.issues, function.issues)
        self.assertEqual([p.dest for p in function.params], [Slot('PARAM_A', (0,)), Slot('PARAM_B', (0,))])
        self.assertEqual([p.default for p in function.params], [0, -1])
        ordinary = compile_unit('@Work(TEXT_PARAM, COUNT_PARAM, FLAG_A = 0, FLAG_B = -1)\n'
                                '#DIMS TEXT_PARAM\n#DIM COUNT_PARAM\n#DIM DYNAMIC FLAG_A\n'
                                '#DIM DYNAMIC FLAG_B\nFLAG_A += COUNT_PARAM\nRETURN\n')
        self.assertFalse(ordinary.issues, ordinary.issues)
        self.assertEqual([p.dest.bank for p in ordinary.params],
                         ['TEXT_PARAM', 'COUNT_PARAM', 'FLAG_A', 'FLAG_B'])
        self.assertEqual(ordinary.params[2].default, 0)
        self.assertEqual(ordinary.params[3].default, -1)

    def test_shared_expression_builtins_and_random_literal_range(self):
        unit = compile_unit('@Work\n#DIM WORKVAL\nWORKVAL = GETTIME()\nWORKVAL = GETKEY(1)\n'
                            'WORKVAL = ENCODETOUNI("a")\nWORKVAL = MAXARRAY(TCVAR:30:0, 385, 388)\n'
                            'WORKVAL = RAND(4, 8)\nRETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        self.assertTrue(any(isinstance(getattr(op.value, 'value', None), RandomRange) for op in unit.ops))
        self.assertIn('GETTIME', repr(unit.ops))
        self.assertIn('MAXARRAY', repr(unit.ops))
        symbols = Symbols(native=True, macro_names=set(), builtins=BUILTINS, compati_rand=False)
        self.assertEqual(expression('GETTIME()', symbols), Builtin('GETTIME', ()))
        self.assertEqual(expression('ENCODETOUNI(ARGS:0)', symbols),
                         Builtin('ENCODETOUNI', (Slot('ARGS', (0,)),)))
        self.assertEqual(expression('RAND(4, 8)', symbols), RandomRange(4, 8))

    def test_multi_string_assignment_lists(self):
        unit = compile_unit('@Work\n#DIMS NAMES, 4\n'
                            'NAMES \'= "a", "b", "c"\nLOCALS \'= "p", "q"\nRETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        stores = [op.value for op in unit.ops if op.kind == 'string-store']
        self.assertEqual(len(stores), 5)
        self.assertEqual([cell.value.text for cell in stores], ['a', 'b', 'c', 'p', 'q'])
        self.assertTrue(all(store.dest.bank in ('NAMES', 'LOCALS') for store in stores))
        dynamic = compile_unit('@Work\n#DIMS NAMES, 4\n#DIM POS\nNAMES:POS \'= "a", "b"\nRETURN\n')
        self.assertTrue(dynamic.issues)
        joined = compile_unit('@Work\n{\n#DIMS WORDS =\n"a",\n"b"\n}\nLOCALS = WORDS:0\nRETURN\n')
        self.assertFalse(joined.issues, joined.issues)
        self.assertEqual(joined.private[0].initial, ('a', 'b'))
        trailing = compile_unit('@Work\n#DIM ITEMS, 3\nVARSET ITEMS,\nRETURN\n')
        self.assertFalse(trailing.issues, trailing.issues)
        self.assertEqual(trailing.ops[0].kind, 'clear-array')
        guarded = compile_unit('@Work\n#DIMS NAMES, 4\n#DIM POS\nIF POS <= 2\n'
                               'NAMES:POS \'= "a", "b"\nENDIF\nRETURN\n')
        self.assertFalse(guarded.issues, guarded.issues)
        listed, = (op for op in guarded.ops if op.kind == 'text-list-store')
        self.assertEqual(listed.value[0].bank, 'NAMES')
        self.assertEqual([type(i).__name__ for i in listed.value[0].indices], ['Index'])
        self.assertEqual(listed.value[1], ('a', 'b'))
        tight = compile_unit('@Work\n#DIMS NAMES, 4\n#DIM POS\nIF POS <= 3\n'
                             'NAMES:POS \'= "a", "b"\nENDIF\nRETURN\n')
        self.assertTrue(tight.issues)
        mid = compile_unit('@Work\n#DIMS NAMES, 4\n#DIM POS\nIF POS <= 2\nPOS = 0\n'
                           'NAMES:POS \'= "a", "b"\nENDIF\nRETURN\n')
        self.assertTrue(mid.issues)
        multi = compile_unit('@Work\n{\n#DIMS WORDS2, 4 = "a",\n"b"\n}\nRETURN\n')
        self.assertFalse(multi.issues, multi.issues)
        self.assertEqual(multi.private[0].initial, ('a', 'b'))

    def test_string_data_groups(self):
        unit = compile_unit('@Work\nSTRDATA LOCALS\nDATAFORM "a"\nDATA b\nDATALIST\n'
                            'DATAFORM "c"\nDATAFORM "d"\nENDLIST\nENDDATA\nRETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        op, = (op for op in unit.ops if op.kind == 'string-data-groups')
        self.assertIsInstance(op.value, DataGroups)
        self.assertEqual(op.value.dest, Slot('LOCALS', (0,)))
        self.assertTrue(op.value.groups)

    def test_callform_without_arguments_and_debug_for_block(self):
        unit = compile_unit('@Work\n#DIM POS\nFOR POS, 0, 2\n[IF_DEBUG]\n'
                            'SIF POS\nCONTINUE\n[ENDIF]\nCALLFORM COM{LOCAL}\nNEXT\nRETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        kinds = [op.kind for op in unit.ops]
        self.assertIn('debug-if', kinds)
        self.assertIn('debug-end', kinds)
        self.assertIn('continue', kinds)
        self.assertIn('call-form', kinds)
        joined = compile_unit('@Work\n#DIM POS\n{\nIF POS &&\n1\n}\nPOS = 1\nENDIF\nRETURN\n')
        self.assertFalse(joined.issues, joined.issues)
        scope = Symbols(native=True, macro_names=set(), builtins=BUILTINS, compati_rand=False)
        original, = lower('场景 Work\n原名尝试调用 Target()\n返回 0\n'.encode(),
                          author=True, aliases={}, symbols=scope)
        self.assertFalse(original.issues, original.issues)
        op = next(op for op in original.ops if op.kind == 'try-original-name')
        self.assertEqual((op.kind, op.exact_target, op.value.name, op.value.args),
                         ('try-original-name', 'Target', 'target', ()))

    def test_unused_anchor_inside_if_arm_with_select(self):
        unit = compile_unit('@Work\n#DIM POS\nPOS = 1\nIF POS\nIF POS\n$UNUSED\nENDIF\nENDIF\n'
                            'SELECTCASE POS\nCASE 1\nRETURN\nENDSELECT\nRETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        self.assertEqual([op.kind for op in unit.ops].count('local-anchor'), 1)
        retry = compile_unit('@Work\n#DIM POS\nIF POS\n$AGAIN\nPOS = 1\nIF POS\nPOS = 2\n'
                             'ELSE\nPOS = 3\nGOTO AGAIN\nENDIF\nENDIF\nRETURN\n')
        self.assertFalse(retry.issues, retry.issues)
        # Keep the established structured DO for a single reducible retry.
        self.assertIn('do', [op.kind for op in retry.ops])
        # Two nested targets with an exhaustive tail use _ancestor_retry.
        pair = ('@Work\n$FIRST_TRY\nLOCAL = 1\n$SECOND_TRY\nLOCAL = 2\n'
                'SIF ARG\nGOTO FIRST_TRY\nSIF ARG:1\nGOTO SECOND_TRY\n')
        nested = compile_unit(pair + 'RETURN\n')
        self.assertFalse(nested.issues, nested.issues)
        self.assertEqual(sum(op.kind == 'do' for op in nested.ops), 2)
        # Three interleaved ranges cannot share an innermost DO or use that two-target proof.
        retry = compile_unit(pair.replace('LOCAL = 2\n', 'LOCAL = 2\n$THIRD_TRY\nLOCAL = 3\n')
                             + 'SIF ARG:2\nGOTO THIRD_TRY\nRETURN\n')
        self.assertFalse(retry.issues, retry.issues)
        scope = Symbols(native=True, macro_names=set(), builtins=BUILTINS, compati_rand=False)
        draft = Build((), Profile.native_rules(), {'work.erb': (retry,)}, 0, scope).draft('work.erb')
        self.assertIn('重试转往 FIRST_TRY', draft)
        self.assertIn('local-retry-point', [op.kind for op in retry.ops])
        self.assertIn('local-retry-edge', [op.kind for op in retry.ops])
        crossing = compile_unit('@Work\n#DIM POS\nIF POS\n$AGAIN\nELSE\nGOTO AGAIN\nENDIF\nRETURN\n')
        self.assertTrue(crossing.issues)
        looped = compile_unit('@Work\n#DIM POS\nFOR POS, 0, 2\nSIF POS\nGOTO SKIP\n$SKIP\nNEXT\n'
                              '$LOOP\nSELECTCASE POS\nCASE 1\nFOR POS, 0, 2\nPOS = 1\nNEXT\n'
                              'CASEELSE\nGOTO LOOP\nENDSELECT\nRETURN\n')
        self.assertFalse(looped.issues, looped.issues)
        # SKIP exits its one-shot DO inside FOR; only CASEELSE retries the SELECT.
        self.assertEqual([op.kind for op in looped.ops], [
            'for', 'do', 'if', 'break', 'end', 'loop', 'next',
            'do', 'select', 'case', 'for', 'store', 'next', 'default', 'continue',
            'end-select', 'break', 'loop', 'return'])
        self.assertEqual([(op.kind, op.value) for op in looped.ops
                          if op.kind in ('break', 'continue', 'loop')],
                         [('break', 'do'), ('loop', 0), ('continue', 'do'),
                          ('break', 'do'), ('loop', 1)])

    def test_event_later_ablup(self):
        unit = compile_unit('@EVENTEND\n#LATER\n#DIM LATEVAL\nLATEVAL = 1\nRETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        first = unit.ops[0]
        self.assertEqual((first.kind, first.value, first.at.line), ('event-later', None, 2))
        self.assertEqual(unit.private[0].name, 'LATEVAL')
        for bad in ('@Work\n#LATER\nRETURN\n', '@EVENTEND\n#LATER 1\nRETURN\n',
                    '@EVENTEND\n#LATER\n#LATER\nRETURN\n'):
            rejected = compile_unit(bad)
            self.assertTrue(rejected.issues, bad)
        scope = Symbols(native=True, macro_names=set(), builtins=BUILTINS, compati_rand=False)
        authored, = lower('场景 EVENTEND\n延后事件\n返回 0\n'.encode(),
                          author=True, aliases={}, symbols=scope)
        self.assertFalse(authored.issues, authored.issues)
        self.assertEqual(authored.ops[0].kind, 'event-later')
        shared = {'YOGORE': Shared('YOGORE', 'int', 2000, True, 0, 1)}
        updated = compile_unit('@Work\nYOGORE:LOCAL += RAND:50\nRETURN\n', shared=shared)
        self.assertFalse(updated.issues, updated.issues)
        store, = (op.value for op in updated.ops if op.kind == 'store')
        self.assertEqual(store.dest.bank, 'YOGORE')
        self.assertEqual(len(store.dest.indices), 1)
        self.assertEqual(store.dest.indices[0].value.bank, 'LOCAL')
        self.assertEqual(store.operator, '+=')
        self.assertIsInstance(store.value, Draw)
        self.assertEqual(store.value.bound, 50)
        unknown = compile_unit('@Work\nUNKNOWN:LOCAL += RAND:50\nRETURN\n', shared=shared)
        self.assertTrue(unknown.issues)
        begin = compile_unit('@Work\nBEGIN ABLUP\nRETURN\n')
        self.assertFalse(begin.issues, begin.issues)
        self.assertEqual(begin.ops[0].value, 'ABLUP')

    def test_rejections_stay_closed(self):
        symbols = Symbols(native=True, macro_names=set(), builtins=BUILTINS, compati_rand=False)
        for bad in ('GETTIME(1)', 'GETKEY()', 'ENCODETOUNI(1)', 'RAND(8, 4)', 'RAND(5, ARGS:0)'):
            with self.assertRaises(Invalid, msg=bad):
                expression(bad, symbols)
        for body in ('TWAIT 1 + 1, 0', 'HTML_PRINT 1', 'HTML_PRINT "a", 1',
                     'SPRITEDISPOSE "a", "b"',
                     'SPRITECREATE "a", "b"', 'LOCALS:100 \'= "a", "b"'):
            unit = compile_unit('@Work\n' + body + '\nRETURN\n')
            self.assertTrue(unit.issues, body)

    def test_pack_keeps_wire_version_and_new_shapes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'entry.erb').write_text(
                '@SYSTEM_TITLE\nLOCAL = 10\nTWAIT LOCAL, 0\nHTML_PRINT "x"\n'
                'SPRITEDISPOSE "s"\nLIMIT 1, 0, 2\nLOCAL = GETTIME()\nLOCAL = RAND(2, 5)\n'
                'STRDATA LOCALS\nDATAFORM "a"\nENDDATA\nRETURN\n', encoding='utf-8')
            proc = '@PaintOne(PARAM_CELL)\n#DIM PARAM_CELL\nRETURN PARAM_CELL\n'
            (root / 'one.erb').write_text(proc, encoding='utf-8')
            (root / 'two.erb').write_text('\n' + proc, encoding='utf-8')
            dup = '@DupProc(PARAM_CELL)\n#DIM PARAM_CELL\n#DIM DYNAMIC EXTRA\nRETURN PARAM_CELL\n'
            (root / 'dupa.erb').write_text(dup, encoding='utf-8')
            (root / 'dupb.erb').write_text('\n' + dup, encoding='utf-8')
            static = ('@JointStatic(ARGS, LEFT, RIGHT)\n#DIM LEFT\n#DIM RIGHT\n#DIM TMPCELL\n'
                      'LOCAL = GETCOLOR()\nTMPCELL = MAX(LEFT + RIGHT, 1)\n'
                      'PRINTFORML ok\n')
            (root / 'statica.erb').write_text(static, encoding='utf-8')
            (root / 'staticb.erb').write_text('\n' + static, encoding='utf-8')
            method = ('@JointMethod\n#FUNCTION\n#LOCALSIZE 8\n#DIM TABLE,3 = 1,2,3\n'
                      '#DIM FIRST\n#DIM SECOND\nVARSET LOCAL, 0\nFIRST = TABLE:0 + 1\n'
                      'SECOND = TABLE:1\nRETURNF FIRST + SECOND\n')
            (root / 'methoda.erb').write_text(method, encoding='utf-8')
            (root / 'methodb.erb').write_text('\n' + method, encoding='utf-8')
            (root / 'lookup.erb').write_bytes(b'@Route\nTRYCALLFORM Target_9\nRETURN\n@TARGET_9\nRETURN\n')
            compiled = Session().build(root, Profile.native_rules())
            self.assertIn('原名尝试调用 Target_9()', compiled.draft('lookup.erb'))
            draft = compiled.draft('entry.erb')
            self.assertIn('限时等候 LOCAL:0, 0', draft)
            self.assertIn('随机写串 LOCALS:0', draft)
            packet = json.loads(compile_pack(root, profile=Profile.native_rules()))
        entry, = (u for u in packet['units'] if u['name'] == 'PaintOne')
        origin, = entry['origins']
        self.assertEqual(origin['private'][0][0], 3)
        self.assertNotEqual(entry['source'], origin['source'])
        dup_entry, = (u for u in packet['units'] if u['name'] == 'DupProc')
        dup_origin, = dup_entry['origins']
        self.assertEqual([span[0] for span in dup_origin['private']], [3, 4])
        static_entry, = (u for u in packet['units'] if u['name'] == 'JointStatic')
        static_origin, = static_entry['origins']
        self.assertEqual([span[0] for span in static_origin['private']], [3, 4, 5])
        method_entry, = (u for u in packet['units'] if u['name'] == 'JointMethod')
        method_origin, = method_entry['origins']
        self.assertEqual([span[0] for span in method_origin['private']], [5, 6, 7])
        self.assertEqual((packet['format'], packet['compiler'], packet['ir']), ('n01-native-1', 'n01.77', 66))
        kinds = [op['kind'] for unit in packet['units'] for op in unit['ops']]
        for kind in ('timed-wait', 'html-print', 'sprite-dispose', 'limit', 'string-data-groups'):
            self.assertIn(kind, kinds)


if __name__ == '__main__':
    unittest.main()
