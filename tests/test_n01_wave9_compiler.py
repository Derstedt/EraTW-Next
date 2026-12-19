"""Wave-9 compiler checks for host-backed static local labels and GOTOs."""
import unittest

from tools.n01.compiler import lower
from tools.n01.symbols import BUILTINS, Symbols


def compile_unit(text: str, *, author=False, engine_ordered=True, **symbols_kwargs):
    options = dict(native=True, macro_names=set(), builtins=BUILTINS,
                   compati_rand=False, system_no_target=False)
    options.update(symbols_kwargs)
    symbols = Symbols(**options)
    if engine_ordered:
        symbols.engine_ordered = True
    unit, = lower(text.encode('utf-8'), author=author, aliases={}, symbols=symbols)[:1]
    return unit


class Wave9CompilerTests(unittest.TestCase):
    def test_native_goto_out_of_loop_uses_host_points_and_edges(self):
        unit = compile_unit(
            '@Work\n'
            'REPEAT 2\n'
            'GOTO OUT\n'
            'REND\n'
            '$OUT\n'
            'RETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        kinds = [op.kind for op in unit.ops]
        self.assertIn('local-point', kinds)
        self.assertIn('local-edge', kinds)
        edge = next(op for op in unit.ops if op.kind == 'local-edge')
        self.assertEqual(edge.value, 'OUT')

    def test_native_goto_across_if_and_select_keeps_original_target(self):
        unit = compile_unit(
            '@Work(ARG)\n'
            'IF ARG\n'
            'GOTO L1\n'
            'ENDIF\n'
            'SELECTCASE ARG\n'
            'CASE 1\n'
            'GOTO L2\n'
            'ENDSELECT\n'
            '$L1\n'
            'WAIT\n'
            '$L2\n'
            'RETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        edges = [(op.kind, op.value) for op in unit.ops if op.kind in ('local-edge', 'local-point')]
        if edges:
            self.assertIn(('local-edge', 'L1'), edges)
            self.assertIn(('local-edge', 'L2'), edges)
            self.assertIn(('local-point', 'L1'), edges)
            self.assertIn(('local-point', 'L2'), edges)
        else:
            self.assertTrue(any(op.kind == 'forward' for op in unit.ops))

    def test_author_native_words_emit_native_local_ir(self):
        unit = compile_unit(
            '场景 Work\n'
            '原生转往 DONE\n'
            '等候\n'
            '原生定点 DONE\n'
            '返回 0\n',
            author=True)
        self.assertFalse(unit.issues, unit.issues)
        self.assertEqual([(op.kind, op.value) for op in unit.ops[:3]],
                         [('local-edge', 'DONE'), ('wait', None), ('local-point', 'DONE')])

    def test_engine_order_gate_keeps_old_rejection(self):
        unit = compile_unit(
            '@Work\n'
            'REPEAT 2\n'
            'GOTO OUT\n'
            'REND\n'
            '$OUT\n'
            'RETURN\n',
            engine_ordered=False)
        self.assertEqual({issue.code for issue in unit.issues}, {'unsupported-transfer'})

    def test_existing_retry_shape_is_not_rewritten(self):
        unit = compile_unit(
            '@Menu(ARG)\n'
            '$Again\n'
            'TWAIT 10,0\n'
            'SIF ARG\n'
            'GOTO Done\n'
            'SIF LOCAL\n'
            'GOTO Again\n'
            '$Done\n'
            'RETURN 0\n')
        self.assertFalse(unit.issues, unit.issues)
        self.assertFalse(any(op.kind in ('local-point', 'local-edge') for op in unit.ops))

    def test_missing_duplicate_and_cross_function_targets_are_rejected(self):
        missing = compile_unit('@Work\nGOTO MISSING\nRETURN\n')
        self.assertEqual({issue.code for issue in missing.issues}, {'unsupported-transfer'})

        duplicate = compile_unit('@Work\n$Dup\nWAIT\n$dup\nRETURN\n')
        self.assertEqual({issue.code for issue in duplicate.issues}, {'unsupported-transfer'})

        cross = compile_unit('@First\nGOTO SECOND\n@Second\nRETURN\n')
        self.assertEqual({issue.code for issue in cross.issues}, {'unsupported-transfer'})

    def test_ref_escape_is_rejected(self):
        unit = compile_unit(
            '@Ref(ARG)\n'
            '#DIM REF ARG\n'
            'GOTO DONE\n'
            '$DONE\n'
            'RETURN\n')
        self.assertTrue(unit.issues)
        self.assertIn('unsupported-transfer', {issue.code for issue in unit.issues})


if __name__ == '__main__':
    unittest.main()
