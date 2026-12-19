"""Wave-3 compiler checks for local label retention and proven edges."""
import unittest

from tools.n01.compiler import lower
from tools.n01.symbols import BUILTINS, Symbols


def compile_unit(text: str, **symbols_kwargs):
    options = dict(native=True, macro_names=set(), builtins=BUILTINS, compati_rand=False)
    options.update(symbols_kwargs)
    symbols = Symbols(**options)
    unit, = lower(text.encode('utf-8'), author=False, aliases={}, symbols=symbols)
    return unit


class Wave3CompilerTests(unittest.TestCase):
    def test_unreferenced_labels_kept_in_place(self):
        inner = compile_unit('@Work\n#DIM WORKVAL\nIF WORKVAL\n$KEEP\nTRYCALLFORM Foo{FLAG:0}\nENDIF\nRETURN\n')
        self.assertFalse(inner.issues, inner.issues)
        anchor = next(op for op in inner.ops if op.at.line == 4)
        self.assertIn(anchor.kind, ('local-anchor', 'local-retry-point'))

        root = compile_unit('@Work\n#DIM WORKVAL\n$ROOT\nRESTART\n')
        self.assertFalse(root.issues, root.issues)
        anchor = next(op for op in root.ops if op.at.line == 3)
        self.assertEqual(anchor.kind, 'local-anchor')

    def test_root_anchor_coexists_with_ancestor_retry(self):
        unit = compile_unit('@Work\n#DIM WORKVAL\nIF WORKVAL\n$LOOP\nWORKVAL = 0\nIF WORKVAL\nELSE\nGOTO LOOP\nENDIF\n'
                            'ENDIF\n$ROOT_KEEP\nRETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        root = next(op for op in unit.ops if op.at.line == 11)
        self.assertEqual(root.kind, 'local-anchor')
        self.assertTrue(any(op.kind in ('break', 'continue') and op.value == 'do' for op in unit.ops)
                        or any(op.kind == 'local-retry-point' for op in unit.ops))

    def test_ancestor_retry_and_forward_skip_keep_loops(self):
        retry = compile_unit('@Work\n#DIM WORKVAL\n$RETRY\nIF WORKVAL\nFOR WORKVAL, 0, 2\nWORKVAL = WORKVAL\nNEXT\n'
                             'ELSEIF WORKVAL\nGOTO RETRY\nENDIF\nRETURN\n')
        self.assertFalse(retry.issues, retry.issues)
        skip = compile_unit('@Work\n#DIM WORKVAL\nSIF WORKVAL\nGOTO DONE\nFOR WORKVAL, 0, 2\nWORKVAL = WORKVAL\nNEXT\n'
                             '$DONE\nRETURN\n')
        self.assertFalse(skip.issues, skip.issues)
        select = compile_unit('@Work\n#DIM WORKVAL\n$LOOP\nSELECTCASE WORKVAL\nCASE 1\nGOTO LOOP\n'
                               'CASEELSE\nRETURN 0\nENDSELECT\nRETURN 0\n')
        self.assertFalse(select.issues, select.issues)

    def test_nested_retry_edges_beyond_old_pair_cap(self):
        lines = ['@Work', '#DIM WORKVAL', '$OUTER', 'IF WORKVAL', '$INNER', 'IF WORKVAL', 'GOTO OUTER',
                 'ELSE', 'GOTO INNER', 'ENDIF']
        for _ in range(7):
            lines.extend(('ELSEIF WORKVAL', 'GOTO OUTER'))
        lines.extend(('ELSEIF WORKVAL', 'GOTO TAIL', 'ENDIF', '$TAIL', 'RETURN'))
        unit = compile_unit('\n'.join(lines) + '\n')
        self.assertFalse(unit.issues, unit.issues)
        kinds = [op.kind for op in unit.ops]
        self.assertEqual(kinds.count('local-retry-point'), 3)
        self.assertEqual(kinds.count('local-retry-edge'), 10)

    def test_fullwidth_underscore_label(self):
        unit = compile_unit('@Work\n#DIM WORKVAL\n$INPUT＿LOOP＿KISS\nIF WORKVAL\nGOTO INPUT＿LOOP＿KISS\n'
                            'ENDIF\nRETURN\n')
        self.assertFalse(unit.issues, unit.issues)

    def test_unsafe_edges_remain_rejected(self):
        bad = (
            '@Work\n#DIM WORKVAL\nIF WORKVAL\n$ONE\nELSE\nGOTO ONE\nENDIF\nRETURN\n',
            '@Work\n#DIM WORKVAL\n$ONE\nWHILE WORKVAL\nGOTO ONE\nWEND\nRETURN\n',
            '@Work\n$One\nGOTO one\nRETURN\n',
            '@Work\n$One\n$ONE\nGOTO ONE\nRETURN\n',
            '@Work\n$ONE\nGOTO ONE, 1\nRETURN\n',
        )
        for text in bad:
            with self.subTest(text=text):
                unit = compile_unit(text)
                self.assertTrue(unit.issues, text)


if __name__ == '__main__':
    unittest.main()
