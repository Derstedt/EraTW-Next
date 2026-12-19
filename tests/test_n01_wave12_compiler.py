"""Wave-12 compiler checks for ordered local labels, debug blocks and native commands."""
import unittest

from tools.n01.compiler import lower
from tools.n01.symbols import BUILTINS, Symbols


def compile_unit(text: str, *, author=False, engine_ordered=True,
                 methods=()):
    symbols = Symbols(native=True, macro_names=set(), builtins=BUILTINS,
                      compati_rand=False, system_no_target=False,
                      methods=methods)
    symbols.headers_known = True
    symbols.engine_ordered = engine_ordered
    unit, = lower(text.encode('utf-8'), author=author, aliases={},
                  symbols=symbols)[:1]
    return unit


class Wave12CompilerTests(unittest.TestCase):
    def test_ordered_local_labels_allow_adjacent_end_and_unreferenced(self):
        unit = compile_unit(
            '@Work\n'
            'GOTO DONE\n'
            '$SKIP1\n'
            '$SKIP2\n'
            '$DONE\n'
            'WAIT\n'
            '$TAIL\n')
        self.assertFalse(unit.issues, unit.issues)
        points = [op.value for op in unit.ops if op.kind == 'local-point']
        self.assertEqual(points, ['SKIP1', 'SKIP2', 'DONE', 'TAIL'])
        self.assertEqual(unit.ops[-1].kind, 'local-point')
        edge = next(op for op in unit.ops if op.kind == 'local-edge')
        self.assertEqual(edge.value, 'DONE')

        only = compile_unit('@Only\n$MARK\nWAIT\n')
        self.assertFalse(only.issues, only.issues)
        self.assertIn(('local-anchor', 'MARK'),
                      [(op.kind, op.value) for op in only.ops])
        self.assertFalse(any(op.kind == 'local-edge' for op in only.ops))

    def test_ordered_debug_blocks_and_debug_output_coexist_with_locals(self):
        unit = compile_unit(
            '@Work\n'
            'GOTO DONE\n'
            'FOR COUNT, 0, 1\n'
            '[IF_DEBUG]\n'
            'PRINTL probe\n'
            '[ENDIF]\n'
            'NEXT\n'
            '$DONE\n'
            'DEBUGPRINTFORML tail\n'
            'WAIT\n')
        self.assertFalse(unit.issues, unit.issues)
        kinds = [op.kind for op in unit.ops]
        self.assertIn('debug-if', kinds)
        self.assertIn('debug-end', kinds)
        self.assertIn('debug-format-line', kinds)
        self.assertIn('local-edge', kinds)
        self.assertIn('local-point', kinds)

    def test_ordered_debug_block_inside_if_arm_and_legacy_rejection(self):
        source = ('@Work\n'
                  'IF ARG\n'
                  '[IF_DEBUG]\n'
                  'PRINTL probe\n'
                  '[ENDIF]\n'
                  'ENDIF\n'
                  'WAIT\n')
        ordered = compile_unit(source)
        self.assertFalse(ordered.issues, ordered.issues)
        legacy = compile_unit(source, engine_ordered=False)
        self.assertIn('debug-boundary', {issue.code for issue in legacy.issues})

    def test_ordered_macro_if_skips_undefined_block_strictly(self):
        unit = compile_unit(
            '@Work\n'
            '[IF DEBUG]\n'
            '$HIDDEN\n'
            'GOTO HIDDEN\n'
            '[ENDIF]\n'
            'GOTO DONE\n'
            '$DONE\n'
            'WAIT\n')
        self.assertFalse(unit.issues, unit.issues)
        self.assertNotIn('HIDDEN', [str(op.value) for op in unit.ops])
        self.assertTrue(any(op.kind == 'wait' for op in unit.ops))
        for bad in ('@Work\n[IF DEBUG]\nWAIT\n',
                    '@Work\n[IF DEBUG]\n[ELSE]\nWAIT\n[ENDIF]\nWAIT\n'):
            failed = compile_unit(bad)
            self.assertTrue(failed.issues, bad)

    def test_existing_missing_duplicate_ref_and_debug_label_stay_rejected(self):
        cases = (
            '@Work\nGOTO MISSING\nWAIT\n',
            '@Work\n$Dup\nWAIT\n$dup\nWAIT\n',
            '@Ref(ARG)\n#DIM REF ARG\nGOTO DONE\n$DONE\nWAIT\n',
            '@Work\n[IF_DEBUG]\n$Here\n[ENDIF]\nGOTO Here\nWAIT\n',
        )
        for source in cases:
            unit = compile_unit(source)
            self.assertIn('unsupported-transfer',
                          {issue.code for issue in unit.issues}, source)

    def test_native_wait_any_key_alignment_and_dump_rand(self):
        unit = compile_unit(
            '@Work\n'
            'WAITANYKEY\n'
            'ALIGNMENT CENTER\n'
            'DUMPRAND\n'
            'WAIT\n')
        self.assertFalse(unit.issues, unit.issues)
        ops = [(op.kind, op.value) for op in unit.ops]
        self.assertEqual(ops, [('wait-any-key', None), ('alignment', 'CENTER'),
                               ('dump-rand', None), ('wait', None)])
        for bad in ('WAITANYKEY 1', 'ALIGNMENT MIDDLE', 'ALIGNMENT left',
                    'DUMPRAND 1'):
            failed = compile_unit('@Work\n' + bad + '\nWAIT\n')
            self.assertTrue(failed.issues, bad)
        method = compile_unit('@Work\n#FUNCTION\nWAITANYKEY\nRETURNF 0\n',
                              methods=('work',))
        self.assertIn('unsafe-method', {issue.code for issue in method.issues})


if __name__ == '__main__':
    unittest.main()
