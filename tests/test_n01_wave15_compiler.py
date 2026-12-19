"""Wave-15 compiler checks: ordered REF arrays, dynamic params, methods, FORCEWAIT."""
import unittest

from tools.n01.compiler import lower
from tools.n01.symbols import BUILTINS, Shared, Symbols


def compile_units(text: str, *, author=False, engine_ordered=True, shared=None,
                  methods=(), text_methods=()):
    symbols = Symbols(native=True, macro_names=set(), builtins=BUILTINS,
                      compati_rand=False, system_no_target=False,
                      methods=frozenset(methods),
                      text_methods=frozenset(text_methods),
                      shared=dict(shared or {}))
    symbols.headers_known = True
    symbols.engine_ordered = engine_ordered
    return lower(text.encode('utf-8'), author=author, aliases={}, symbols=symbols)


class Wave15CompilerTests(unittest.TestCase):
    def test_ordered_writer_ref_arrays_dynamic_parameter_and_var(self):
        source = (
            '@SYSTEM_TITLE\n'
            '#DIMS ITEMS, 10\n'
            '#DIMS LABELS, 10\n'
            '#DIM TOTAL\n'
            '#DIM MODE\n'
            'CALL Fill(ITEMS, LABELS, TOTAL, MODE)\n'
            'RETURN\n'
            '@Fill(items, names, total, mode, step = -2)\n'
            '#DIM REF items\n'
            '#DIMS REF names\n'
            '#DIM REF total\n'
            '#DIM mode\n'
            '#DIM DYNAMIC step\n'
            'VARSET items\n'
            'VARSET names\n'
            'total = mode + step\n'
            'items:total = 1\n'
            'names:total \'= "x"\n'
            'total++\n')
        units = compile_units(source)
        by_name = {u.source_name: u for u in units}
        for unit in units:
            self.assertFalse(unit.issues, (unit.source_name, unit.issues))
        fill = by_name['Fill']
        self.assertEqual(fill.params[4].default, -2)
        self.assertEqual([o.kind for o in fill.ops[:2]], ['clear-array', 'clear-array'])
        self.assertEqual([o.value for o in fill.ops[:2]], ['items', 'names'])
        call = next(o for o in by_name['SYSTEM_TITLE'].ops if o.kind == 'call')
        self.assertEqual(call.value.args.bare, frozenset({0, 1, 2, 3}))

    def test_ordered_writer_dynamic_parameter_rejects_unordered(self):
        source = (
            '@SYSTEM_TITLE\n'
            '#DIMS ITEMS, 4\n'
            '#DIM TOTAL\n'
            'CALL Fill(ITEMS, TOTAL)\n'
            'RETURN\n'
            '@Fill(items, total, step = 0)\n'
            '#DIM REF items\n'
            '#DIM REF total\n'
            '#DIM DYNAMIC step\n'
            'total = step\n')
        units = compile_units(source, engine_ordered=False)
        fill = next(u for u in units if u.source_name == 'Fill')
        self.assertIn('ref-signature', {i.code for i in fill.issues})

    def test_ordered_ref_method_and_private_text_method_name(self):
        source = (
            '@SYSTEM_TITLE\n'
            '#DIMS KEY\n'
            '#DIMS LIST, 10\n'
            '#DIM COUNTS, 10\n'
            '#DIM NUM\n'
            'CALLF SPLITTER(KEY, LIST, COUNTS, NUM)\n'
            'RETURN\n'
            '@SPLITTER(TGT, STRS, CNTS, NUM)\n'
            '#FUNCTION\n'
            '#DIMS TGT\n'
            '#DIMS REF STRS\n'
            '#DIM REF CNTS\n'
            '#DIM REF NUM\n'
            '#DIMS DYNAMIC TEXTER, 1000\n'
            '#DIM DYNAMIC TMP\n'
            '#DIM IDX\n'
            'VARSET STRS\n'
            'VARSET CNTS\n'
            'NUM = 0\n'
            'SPLIT TGT, "/", TEXTER\n'
            'TMP = RESULT\n'
            'FOR IDX, 0, TMP\n'
            '    STRS:NUM \'= TEXTER:IDX\n'
            '    CNTS:NUM = 1\n'
            '    NUM++\n'
            'NEXT\n'
            '@TEXTER(CMD)\n'
            '#FUNCTIONS\n'
            '#DIMS CMD\n'
            'RETURNF CMD\n')
        units = compile_units(source, methods=('splitter', 'texter'),
                              text_methods=('texter',))
        for unit in units:
            self.assertFalse(unit.issues, (unit.source_name, unit.issues))
        splitter = next(u for u in units if u.source_name == 'SPLITTER')
        kinds = [o.kind for o in splitter.ops]
        for kind in ('clear-array', 'split-text', 'for', 'string-store', 'store', 'next'):
            self.assertIn(kind, kinds)
        self.assertIn('TEXTER', {d.name for d in splitter.private})

    def test_private_text_method_name_still_rejected_unordered(self):
        source = (
            '@SYSTEM_TITLE\n'
            'RETURN\n'
            '@COLLIDE\n'
            '#DIMS DYNAMIC TEXTER, 100\n'
            'RETURN\n'
            '@TEXTER(CMD)\n'
            '#FUNCTIONS\n'
            '#DIMS CMD\n'
            'RETURNF CMD\n')
        units = compile_units(source, engine_ordered=False,
                              methods=('texter',), text_methods=('texter',))
        collide = next(u for u in units if u.source_name == 'COLLIDE')
        self.assertIn('private-text-declaration', {i.code for i in collide.issues})

    def test_shared_and_private_matrix_varset(self):
        shared = {'TalentSet': Shared('TalentSet', 'int', 200, False, 'vars.erh', 1, 160)}
        source = (
            '@SYSTEM_TITLE\n'
            'CALL Clear(1)\n'
            'RETURN\n'
            '@Clear(C_ID)\n'
            '#DIM C_ID\n'
            '#DIM TLNT_CNT, 6\n'
            '#DIM TLNT_NO, 6, 100\n'
            'VARSET TalentSet:C_ID:0, 0\n'
            'VARSET TLNT_CNT\n'
            'VARSET TLNT_NO\n'
            'TLNT_NO:0:(TLNT_CNT:0) = 1\n'
            'TLNT_CNT:0++\n')
        units = compile_units(source, shared=shared)
        unit = next(u for u in units if u.source_name == 'Clear')
        self.assertFalse(unit.issues, unit.issues)
        clears = [o.value for o in unit.ops if o.kind == 'clear-array']
        self.assertEqual(clears[:3], ['TalentSet', 'TLNT_CNT', 'TLNT_NO'])

    def test_name_assignment_and_forcewait(self):
        source = (
            '@SYSTEM_TITLE\n'
            'CALL Rename(1)\n'
            'FORCEWAIT\n'
            'RETURN\n'
            '@Rename(ARG)\n'
            'NAME:ARG \'= RESULTS\n'
            'CALLNAME:ARG \'= RESULTS\n'
            'RETURN\n')
        units = compile_units(source)
        for unit in units:
            self.assertFalse(unit.issues, (unit.source_name, unit.issues))
        rename = next(u for u in units if u.source_name == 'Rename')
        stores = [o.value.dest.bank for o in rename.ops if o.kind == 'string-store']
        self.assertEqual(stores, ['NAME', 'CALLNAME'])
        top = next(u for u in units if u.source_name == 'SYSTEM_TITLE')
        self.assertIn('force-wait', [o.kind for o in top.ops])

    def test_forcewait_rejections_and_old_name_form(self):
        cases = [('@SYSTEM_TITLE\nFORCEWAIT 1\nRETURN\n', 'SYSTEM_TITLE', 'arity'),
                 ('@SYSTEM_TITLE\nCALL X\nRETURN\n@X\n#FUNCTION\nFORCEWAIT\nRETURNF 0\n', 'X', 'unsafe-method')]
        for body, name, expected in cases:
            units = compile_units(body)

            unit = next(u for u in units if u.source_name == name)
            self.assertIn(expected, {i.code for i in unit.issues}, (body, unit.issues))
        units = compile_units('@SYSTEM_TITLE\nNAME:0 = North\nRETURN\n')
        top = next(u for u in units if u.source_name == 'SYSTEM_TITLE')
        self.assertFalse(top.issues, top.issues)
        store = top.ops[0]
        self.assertEqual((store.kind, store.value.dest.bank, store.value.dest.indices, store.value.value),
                         ('text-store', 'NAME', (0,), 'North'))
        bad, = compile_units('@SYSTEM_TITLE\nNAME:0:0 = North\nRETURN\n')
        self.assertIn('dimension', {i.code for i in bad.issues})


if __name__ == '__main__':
    unittest.main()
