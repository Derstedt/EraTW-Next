"""Wave-13 compiler checks for ordered matrices, live image sizes and seven-argument sprite draws."""
import unittest

from tools.n01.compiler import lower
from tools.n01.symbols import BUILTINS, Shared, Symbols
from tools.n01.terms import Slot


def compile_unit(text: str, *, author=False, engine_ordered=True, shared=None,
                 methods=()):
    symbols = Symbols(native=True, macro_names=set(), builtins=BUILTINS,
                      compati_rand=False, system_no_target=False,
                      methods=methods, shared=dict(shared or {}))
    symbols.headers_known = True
    symbols.engine_ordered = engine_ordered
    unit, = lower(text.encode('utf-8'), author=author, aliases={},
                  symbols=symbols)[:1]
    return unit


def shared_matrix(name='CM', rows=5, cols=5):
    return {name: Shared(name, 'int', rows, False, 'vars.erh', 1, cols)}


class Wave13CompilerTests(unittest.TestCase):
    def test_private_and_shared_matrix_clear_whole_matrix(self):
        unit = compile_unit(
            '@Work\n'
            '#DIM MATRIX, 3, 4\n'
            'VARSET MATRIX\n'
            'VARSET MATRIX,\n'
            'RETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        clears = [op.value for op in unit.ops if op.kind == 'clear-array']
        self.assertEqual(clears, ['MATRIX', 'MATRIX'])

        shared = compile_unit('@Work\nVARSET CM\nRETURN\n',
                              shared=shared_matrix())
        self.assertFalse(shared.issues, shared.issues)
        self.assertEqual(
            [op.value for op in shared.ops if op.kind == 'clear-array'],
            ['CM'])

        legacy = compile_unit('@Work\n#DIM MATRIX, 3, 4\nVARSET MATRIX\nRETURN\n',
                              engine_ordered=False)
        self.assertIn('array-dimension', {i.code for i in legacy.issues})

    def test_matrix_clear_keeps_comma_and_vector_contracts(self):
        bad = compile_unit(
            '@Work\n'
            '#DIM MATRIX, 3, 4\n'
            'VARSET MATRIX, 1\n'
            'VARSET MATRIX, 0, 1, 2\n'
            'RETURN\n')
        self.assertTrue(bad.issues)
        vector = compile_unit(
            '@Work\n'
            '#DIM ITEMS, 3\n'
            'VARSET ITEMS\n'
            'RETURN\n')
        self.assertFalse(vector.issues, vector.issues)
        self.assertEqual(
            [op.value for op in vector.ops if op.kind == 'clear-array'],
            ['ITEMS'])

    def test_gdraw_sprite_seven_argument_matrix_cells(self):
        unit = compile_unit(
            '@Work\n'
            '#DIM GID\n'
            '#DIM MATRIX, 5, 5\n'
            'GDRAWSPRITE GID, "sprite", 0, 0, 5, 5, MATRIX:0:0\n'
            'GDRAWSPRITE GID, "sprite"\n'
            'GDRAWSPRITE GID, "sprite", 1, 2, 3, 4\n'
            'RETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        draws = [op.value for op in unit.ops if op.kind == 'gdraw-sprite']
        self.assertEqual(len(draws), 3)
        self.assertEqual(draws[0][-1], Slot('MATRIX', (0, 0)))
        self.assertEqual(len(draws[0]), 7)
        self.assertEqual(len(draws[1]), 2)
        self.assertEqual(len(draws[2]), 6)

        shared = compile_unit(
            '@Work\n'
            '#DIM GID\n'
            'GDRAWSPRITE GID, "sprite", 0, 0, 5, 5, CM:0:0\n'
            'RETURN\n', shared=shared_matrix())
        self.assertFalse(shared.issues, shared.issues)
        self.assertEqual(
            [op.value[-1] for op in shared.ops if op.kind == 'gdraw-sprite'],
            [Slot('CM', (0, 0))])

    def test_gdraw_sprite_seven_argument_rejections(self):
        bad = compile_unit(
            '@Work\n'
            '#DIM GID\n'
            '#DIM N\n'
            '#DIMS S, 3\n'
            'GDRAWSPRITE GID, "sprite", 0, 0, 5, 5, N\n'
            'GDRAWSPRITE GID, "sprite", 0, 0, 5, 5, S:0\n'
            'RETURN\n')
        self.assertTrue(bad.issues)
        legacy = compile_unit(
            '@Work\n'
            '#DIM GID\n'
            '#DIM MATRIX, 5, 5\n'
            'GDRAWSPRITE GID, "sprite", 0, 0, 5, 5, MATRIX:0:0\n'
            'RETURN\n', engine_ordered=False)
        self.assertTrue(legacy.issues)

    def test_gcreate_live_sizes_only_in_ordered_profile(self):
        unit = compile_unit(
            '@Work\n'
            '#DIM GID\n'
            '#DIM WIDTHV\n'
            '#DIM HEIGHTV\n'
            'GCREATE GID, WIDTHV, HEIGHTV\n'
            'GCREATE GID, 10, 20\n'
            'RETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        creates = [op.value for op in unit.ops if op.kind == 'gcreate']
        self.assertEqual(creates, [
            (Slot('GID', (0,)), Slot('WIDTHV', (0,)), Slot('HEIGHTV', (0,))),
            (Slot('GID', (0,)), 10, 20),
        ])

        legacy = compile_unit(
            '@Work\n'
            '#DIM GID\n'
            '#DIM WIDTHV\n'
            'GCREATE GID, WIDTHV, 100\n'
            'RETURN\n', engine_ordered=False)
        self.assertIn('gcreate-size', {i.code for i in legacy.issues})

    def test_gcreate_live_size_rejections(self):
        for body in (
            'GCREATE GID, RAND:2, 100',
            'GCREATE GID, WIDTHV + RAND:2, 100',
            'GCREATE GID, 0, 100',
            'GCREATE GID, 100, 8193',
            'GCREATE GID, "x", 100',
        ):
            unit = compile_unit(
                '@Work\n'
                '#DIM GID\n'
                '#DIM WIDTHV\n'
                + body + '\nRETURN\n')
            self.assertTrue(unit.issues, body)


if __name__ == '__main__':
    unittest.main()
