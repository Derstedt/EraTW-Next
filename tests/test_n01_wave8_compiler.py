"""Wave-8 compiler checks for empty entries, ITEM targets, form calls, BEGIN and debug."""
import unittest

from tools.n01.compiler import lower
from tools.n01.symbols import BUILTINS, Shared, Symbols
from tools.n01.terms import Index, Slot


def compile_unit(text: str, *, author=False, **symbols_kwargs):
    options = dict(native=True, macro_names=set(), builtins=BUILTINS,
                   compati_rand=False, system_no_target=False)
    options.update(symbols_kwargs)
    symbols = Symbols(**options)
    unit, = lower(text.encode('utf-8'), author=author, aliases={}, symbols=symbols)[:1]
    return unit


class Wave8CompilerTests(unittest.TestCase):
    def test_empty_show_juel_is_native_fallthrough(self):
        unit = compile_unit('@SHOW_JUEL\n@SHOW_ABLUP_SELECT\nRETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        self.assertTrue(any(op.kind == 'fallthrough' for op in unit.ops), unit.ops)

    def test_item_result_decrement_is_item_indexed_by_result(self):
        unit = compile_unit('@Work\nITEM:RESULT --\nRETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        op = next(op for op in unit.ops if op.kind == 'store')
        self.assertEqual(op.value.dest, Slot('ITEM', (Index(Slot('RESULT', (0,))),)))
        self.assertEqual((op.value.value, op.value.operator), (1, '-='))

    def test_callform_numeric_private_and_shared_vectors(self):
        scope = Symbols(native=True, macro_names=set(), builtins=BUILTINS,
                        compati_rand=False, system_no_target=False,
                        shared={'SHAREDV': Shared('SHAREDV', 'int', 5, False, 0, 1)})
        unit, = lower(
            ('@Work\n#DIM CHECK, 4\n#DIM SHAFFLE_ARRAY, 4\n'
             'CALLFORM COM{LOCAL}\n'
             'CALLFORM COM_ABLE{CHECK:(SHAFFLE_ARRAY:COUNT)}\n'
             'CALLFORM COM_ABLE{SHAREDV:(SHAFFLE_ARRAY:COUNT)}\n'
             'RETURN\n').encode(),
            author=False, aliases={}, symbols=scope)
        self.assertFalse(unit.issues, unit.issues)
        self.assertEqual([op.kind for op in unit.ops],
                         ['call-form', 'call-form', 'call-form', 'return'])

    def test_begin_turnend_and_debug_block(self):
        unit = compile_unit(
            '@Work\nBEGIN TURNEND\n[IF_DEBUG]\nPRINTL probe\n[ENDIF]\nRETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        self.assertEqual(unit.ops[0].kind, 'begin')
        self.assertEqual(unit.ops[0].value, 'TURNEND')

    def test_printform_callname_padding_and_label_retry(self):
        unit = compile_unit(
            '@Work(ARG)\n$AGAIN\nPRINTFORM %CALLNAME:(ARG),14,RIGHT%\n'
            'SIF ARG\nGOTO DONE\nSIF LOCAL\nGOTO AGAIN\n$DONE\nRETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        self.assertIn('format', [op.kind for op in unit.ops])

    def test_guard_and_join_draft_preserve_literals(self):
        from tools.n01.batch import Build, Profile
        symbols = Symbols(native=True, macro_names=set(), builtins=BUILTINS,
                          compati_rand=False, system_no_target=False)
        units = lower(b'@SHOW_JUEL\n@Work\nIF ARG\n[IF_DEBUG]\nCALL Probe\n[ENDIF]\nENDIF\n'
                      b'{\nLOCAL = 2 +\n 3\n}\n{\nPRINTFORMW CALLNAME:(ARG)\n%CALLNAME:(ARG),14,RIGHT%\n}\n'
                      b'@Probe\nRETURN\n', author=False, aliases={}, symbols=symbols)
        self.assertFalse([issue for unit in units for issue in unit.issues])
        draft = Build((), Profile.native_rules(), {'a.erb': units}, 0, symbols).draft('a.erb')
        self.assertIn('CALLNAME:(ARG)', draft)
        self.assertIn('自然结束', draft)

    def test_item_result_with_loop_label(self):
        unit = compile_unit(
            '@Work\n$LOOP\nITEM:RESULT --\nSIF ARG\nGOTO DONE\n'
            'SIF COUNT\nGOTO LOOP\n$DONE\nRETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        self.assertTrue(any(op.kind == 'store' for op in unit.ops))


if __name__ == '__main__':
    unittest.main()
