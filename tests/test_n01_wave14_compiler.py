"""Wave-14 compiler checks for ordered references, matrices and 3D row stores."""
import unittest

from tools.n01.compiler import (BareActuals, PrivateMatrix, PrivateRef, lower)
from tools.n01.symbols import BUILTINS, Shared, Symbols
from tools.n01.terms import Index, Literal, SharedTextSlot, Slot


def compile_units(text: str, *, author=False, engine_ordered=True, shared=None,
                  methods=()):
    symbols = Symbols(native=True, macro_names=set(), builtins=BUILTINS,
                      compati_rand=False, system_no_target=False,
                      methods=methods, shared=dict(shared or {}))
    symbols.headers_known = True
    symbols.engine_ordered = engine_ordered
    return lower(text.encode('utf-8'), author=author, aliases={}, symbols=symbols)


def compile_unit(text: str, **options):
    units = compile_units(text, **options)
    assert len(units) == 1, len(units)
    return units[0]


def cube():
    return {'Cube': Shared('Cube', 'int', 22, False, 'vars.erh', 1, 5, third=5)}


class Wave14CompilerTests(unittest.TestCase):
    def test_ordered_mixed_refs_defaults_and_forwarded_matrix(self):
        source = (
            '@SYSTEM_TITLE\n'
            '#DIM GID\n'
            '#DIM Pal, 4, 4\n'
            'CALL ComposeImage(GID, "blue")\n'
            'CALL Paint(Pal, 1)\n'
            'RETURN\n'
            '@ComposeImage(GraphicID, SpriteName, OffsetX = 0)\n'
            '#DIM REF GraphicID\n'
            '#DIMS SpriteName\n'
            '#DIM OffsetX\n'
            '#DIM Grid, 2, 2\n'
            'VARSET Grid\n'
            'GraphicID = OffsetX\n'
            'GraphicID++\n'
            'CALL Blend(Grid, SpriteName)\n'
            'RETURN 1\n'
            '@Blend(Tint, Shade)\n'
            '#DIM REF Tint, 0, 0\n'
            '#DIMS Shade\n'
            'CALL Copy(Tint, 0)\n'
            'RETURN 1\n'
            '@Copy(Cells, Plane)\n'
            '#DIM REF Cells, 0, 0\n'
            '#DIM Plane\n'
            'Cells:0:(LOCAL:0) = Cube:Plane:1:0\n'
            'RETURN 1\n'
            '@Paint(Cells, Plane)\n'
            '#DIM REF Cells, 0, 0\n'
            '#DIM Plane\n'
            'Cells:0:0 = Plane\n'
            'RETURN\n')
        units = compile_units(source, shared=cube())
        by_name = {unit.source_name: unit for unit in units}
        for unit in units:
            self.assertFalse(unit.issues, (unit.source_name, unit.issues))

        compose = by_name['ComposeImage']
        self.assertEqual(compose.params[0].dest, Slot('GraphicID', (0,)))
        self.assertIsNone(compose.params[0].default)
        self.assertEqual(compose.params[1].default, Literal(''))
        self.assertEqual(compose.params[2].default, 0)
        self.assertIn(PrivateRef('GraphicID', False, compose.private[0].at),
                      compose.private)
        call = next(op for op in compose.ops if op.kind == 'call')
        self.assertIs(type(call.value.args), BareActuals)
        self.assertEqual(call.value.args.bare, frozenset({0, 1}))
        self.assertEqual(call.value.args[0], Slot('GRID', (0, 0)))
        self.assertEqual(type(call.value.args[1]), SharedTextSlot)

        blend = by_name['Blend']
        self.assertIn(PrivateRef('Tint', False, blend.private[0].at, 2), blend.private)
        self.assertEqual(blend.params[0].dest, Slot('Tint', (0,)))
        forward = next(op for op in blend.ops if op.kind == 'call')
        self.assertIs(type(forward.value.args), BareActuals)
        self.assertEqual(forward.value.args[0], Slot('Tint', (0, 0)))
        self.assertEqual(forward.value.args.bare, frozenset({0}))

        top = by_name['SYSTEM_TITLE']
        first_call = next(op for op in top.ops if op.kind == 'call')
        self.assertIs(type(first_call.value.args), BareActuals)
        self.assertEqual(first_call.value.args[0], Slot('GID', (0,)))
        self.assertEqual(first_call.value.args.bare, frozenset({0}))
        paint = [op for op in top.ops if op.kind == 'call'][1]
        self.assertEqual(paint.value.args[0], Slot('PAL', (0, 0)))
        self.assertEqual(paint.value.args.bare, frozenset({0}))

    def test_rank_two_borrow_write_and_cube_read(self):
        unit = compile_unit(
            '@Copy(Cells, Plane)\n'
            '#DIM REF Cells, 0, 0\n'
            '#DIM Plane\n'
            'Cells:0:(LOCAL:0) = Cube:Plane:1:0\n'
            'RETURN\n',
            shared=cube())
        self.assertFalse(unit.issues, unit.issues)
        self.assertIn(PrivateRef('Cells', False, unit.private[0].at, 2), unit.private)
        self.assertEqual(unit.params[0].dest, Slot('Cells', (0,)))
        self.assertIsNone(unit.params[0].default)
        self.assertEqual(unit.params[1].dest, Slot('Plane', (0,)))
        self.assertEqual(unit.params[1].default, 0)
        store = next(op for op in unit.ops if op.kind == 'store')
        self.assertEqual(store.value.dest,
                         Slot('Cells', (0, Index(Slot('LOCAL', (0,))))))
        self.assertEqual(store.value.value,
                         Slot('Cube', (Index(Slot('Plane', (0,))), 1, 0)))

    def test_cube_row_store_lowering_and_author_roundtrip(self):
        unit = compile_unit(
            '@Work\n'
            '#DIM Sheet\n'
            'Cube:Sheet:1:0 = 256, 0, 0, 0, 0\n'
            'RETURN\n',
            shared=cube())
        self.assertFalse(unit.issues, unit.issues)
        op, = [op for op in unit.ops if op.kind == 'integer-list-store']
        dest, values = op.value
        self.assertEqual(dest, Slot('Cube', (Index(Slot('SHEET', (0,))), 1, 0)))
        self.assertEqual(values, (256, 0, 0, 0, 0))

        author = compile_unit(
            '场景 Fill(Sheet:0 = 0)\n'
            '私有 STATIC Sheet, 1\n'
            '写整数列 Cube:(Sheet:0):1:0, 256, 0, 0, 0, 0\n'
            '返回 0\n',
            author=True, shared=cube())
        self.assertFalse(author.issues, author.issues)
        draft, = [op for op in author.ops if op.kind == 'integer-list-store']
        self.assertEqual(draft.value,
                         (Slot('Cube', (Index(Slot('Sheet', (0,))), 1, 0)),
                          (256, 0, 0, 0, 0)))

    def test_cube_row_and_rank_two_rejections(self):
        cases = (
            '@Work\n#DIM Sheet\nCube:Sheet:1:1 = 1, 2\nRETURN\n',
            '@Work\n#DIM Sheet\nCube:Sheet:0:0 = 1, 2, 3, 4, 5, 6\nRETURN\n',
            '@M(CELLS)\n#DIMS REF CELLS, 0, 0\nRETURN\n',
            '@M(CELLS)\n#DIM REF CELLS, 1, 1\nRETURN\n',
        )
        for source in cases:
            bad = compile_unit(source, shared=cube())
            self.assertTrue(bad.issues, source)

        legacy = compile_unit('@M(CELLS)\n#DIM REF CELLS, 0, 0\nRETURN\n',
                              engine_ordered=False)
        self.assertIn('matrix-size', {i.code for i in legacy.issues})
        legacy_row = compile_unit(
            '@Work\n#DIM Sheet\nCube:Sheet:1:0 = 256, 0, 0, 0, 0\nRETURN\n',
            engine_ordered=False, shared=cube())
        self.assertTrue(legacy_row.issues)
        method = compile_unit(
            '@M(CELLS)\n#FUNCTION\n#DIM REF CELLS, 0, 0\nRETURNF 0\n',
            methods=('m',))
        self.assertTrue(method.issues)
        matrix_shared = {
            'Cube': Shared('Cube', 'int', 22, False, 'h', 1, 5, third=5),
            'Grid': Shared('Grid', 'int', 4, False, 'h', 2, second=2),
        }
        two = compile_unit('@Work\n#DIM ROWX\nGrid:ROWX:0 = 1, 2\nRETURN\n',
                           shared=matrix_shared)
        self.assertFalse(two.issues, two.issues)
        row, = [op.value for op in two.ops if op.kind == 'integer-list-store']
        self.assertEqual(row, (Slot('Grid', (Index(Slot('ROWX', (0,))), 0)), (1, 2)))
        overflow = compile_unit('@Work\n#DIM ROWX\nGrid:ROWX:0 = 1, 2, 3\nRETURN\n',
                                shared=matrix_shared)
        self.assertIn('integer-list', {i.code for i in overflow.issues})

    def test_ordered_writer_signature_and_second_ref_writes(self):
        good = compile_unit(
            '@Two(VECA, VECB)\n'
            '#DIM REF VECA\n'
            '#DIM REF VECB\n'
            'VECB = VECA\n'
            'VECB++\n'
            'RETURN\n')
        self.assertFalse(good.issues, good.issues)
        writes = [op.value for op in good.ops if op.kind == 'store']
        self.assertEqual(writes[0].dest, Slot('VECB', (0,)))
        self.assertEqual(writes[0].operator, '=')
        self.assertEqual(writes[1].operator, '+=')

        dynamic = compile_unit('@Bad(VECA, NUMX)\n#DIM REF VECA\n#DIM DYNAMIC NUMX\nRETURN\n')
        self.assertFalse(dynamic.issues, dynamic.issues)
        self.assertEqual([(p.dest, p.default) for p in dynamic.params],
                         [(Slot('VECA', (0,)), None), (Slot('NUMX', (0,)), 0)])
        ref, scalar = dynamic.private
        self.assertEqual(ref, PrivateRef('VECA', False, ref.at))
        self.assertEqual((scalar.name, scalar.size, scalar.dynamic), ('NUMX', 1, True))

        for source in (
            '@Bad(VECA, VECB)\n#DIM REF VECA\nVECB = 1\nRETURN\n',
            '@Bad(REFV = 1)\n#DIM REF REFV\nRETURN\n',
            '@Bad(VECA, NUMX)\n#DIM REF VECA\n#DIM CONST NUMX = 1\nRETURN\n',
            '@Bad(VECA, MATX)\n#DIM REF VECA\n#DIM MATX, 2, 2\nRETURN\n',
        ):
            bad = compile_unit(source)
            self.assertTrue(bad.issues, source)

        unordered = compile_unit(
            '@Mix(VECA, VECB)\n#DIM REF VECA\n#DIMS REF VECB\nRETURN\n',
            engine_ordered=False)
        self.assertIn('ref-signature', {i.code for i in unordered.issues})
        old_writer = compile_unit(
            '@Writer(VEC)\n#DIM REF VEC\nVEC:0 = RAND:3\nRETURN\n',
            engine_ordered=False)
        self.assertTrue(old_writer.issues)

    def test_bare_actuals_distinguish_matrices_and_explicit_cells(self):
        unit = compile_unit(
            '@Work\n'
            '#DIM VEC, 3\n'
            '#DIM GRID, 2, 2\n'
            '#DIMS TXT, 2\n'
            'CALL Use(VEC, GRID, TXT, 7)\n'
            'CALL Use(VEC:0, GRID:0:0, TXT:0, 7)\n'
            'RETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        first, second = [op.value for op in unit.ops if op.kind == 'call']
        self.assertIs(type(first.args), BareActuals)
        self.assertEqual(first.args.bare, frozenset({0, 1, 2}))
        self.assertEqual(first.args[0], Slot('VEC', (0,)))
        self.assertEqual(first.args[1], Slot('GRID', (0, 0)))
        self.assertEqual(type(first.args[2]), SharedTextSlot)
        self.assertEqual(first.args[3], 7)
        self.assertIs(type(second.args), tuple)
        self.assertEqual(second.args, (
            Slot('VEC', (0,)), Slot('GRID', (0, 0)),
            SharedTextSlot('TXT', (0,)), 7))

    def test_author_rank_two_and_defaults_draft(self):
        unit = compile_unit(
            '场景 Compose(GraphicID, Grid, SpriteName:0 = "", OffsetX:0 = 0)\n'
            '私有 REF GraphicID\n'
            '私有 REF Grid, 0, 0\n'
            '私有字符串 STATIC SpriteName, 1\n'
            '私有 STATIC OffsetX, 1\n'
            '返回 0\n',
            author=True)
        self.assertFalse(unit.issues, unit.issues)
        self.assertEqual(unit.params[0].dest, Slot('GraphicID', (0,)))
        self.assertIsNone(unit.params[0].default)
        self.assertEqual(unit.params[1].dest, Slot('Grid', (0,)))
        self.assertIsNone(unit.params[1].default)
        self.assertEqual(unit.params[2].default, Literal(''))
        self.assertEqual(unit.params[3].default, 0)
        self.assertIn(PrivateRef('Grid', False, unit.private[1].at, 2), unit.private)


if __name__ == '__main__':
    unittest.main()
