"""Wave-7 compiler checks for native array shift, delete character and timed wait expressions."""
import unittest

from tools.n01.compiler import lower
from tools.n01.symbols import BUILTINS, Shared, Symbols
from tools.n01.terms import Expr, Slot


def compile_unit(text: str, *, author=False, **symbols_kwargs):
    options = dict(native=True, macro_names=set(), builtins=BUILTINS,
                   compati_rand=False, system_no_target=False)
    options.update(symbols_kwargs)
    symbols = Symbols(**options)
    unit, = lower(text.encode('utf-8'), author=author, aliases={}, symbols=symbols)
    return unit


class Wave7CompilerTests(unittest.TestCase):
    def test_array_shift_system_and_private_vectors(self):
        unit = compile_unit(
            '@Work\n#DIM VEC, 4\n'
            'ARRAYSHIFT TARGET, 1, LOCAL:1\n'
            'ARRAYSHIFT VEC, -1, 0\n'
            'RETURN\n', shared={})
        self.assertFalse(unit.issues, unit.issues)
        shifts = [op for op in unit.ops if op.kind == 'array-shift']
        self.assertEqual(len(shifts), 2)
        self.assertEqual(shifts[0].value, (Slot('TARGET', (0,)), 1, Slot('LOCAL', (1,))))
        self.assertEqual(shifts[1].value, (Slot('VEC', (0,)), -1, 0))

        authored = compile_unit('场景 Work\n移位数组 TARGET, -1, 0\n返回 0\n', author=True)
        self.assertFalse(authored.issues, authored.issues)
        self.assertEqual(authored.ops[0].kind, 'array-shift')

    def test_array_shift_rejections_keep_native_shape(self):
        for body in ('ARRAYSHIFT LOCAL:1, 1, 0', 'ARRAYSHIFT TARGET, 1, "x"',
                     'ARRAYSHIFT TARGET, 1', 'ARRAYSHIFT TARGET, LOCAL:1, 0'):
            unit = compile_unit('@Work\n' + body + '\nRETURN\n')
            self.assertTrue(unit.issues, (body, unit.issues))

    def test_delete_character_slot_and_author_alias(self):
        unit = compile_unit('@Work(ARG)\nDELCHARA ARG\nRETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        op = next(op for op in unit.ops if op.kind == 'delete-character')
        self.assertEqual(op.value, Slot('ARG', (0,)))

        authored = compile_unit('场景 Work(ARG)\n移除角色 ARG\n返回 0\n', author=True)
        self.assertFalse(authored.issues, authored.issues)
        self.assertEqual(authored.ops[0].kind, 'delete-character')

        bad = compile_unit('@Work\nDELCHARA 1\nDELCHARA ARG + 1\nRETURN\n')
        self.assertTrue(any(i.code == 'delete-character' for i in bad.issues), bad.issues)

    def test_timed_wait_conditional_expression(self):
        unit = compile_unit('@Work\nTWAIT 55 + (COUNT == 4) * 100, 0\nRETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        wait = next(op.value for op in unit.ops if op.kind == 'timed-wait')
        self.assertEqual(wait[1], 0)
        self.assertIsInstance(wait[0], Expr)

    def test_timed_wait_keeps_old_rejections(self):
        for body in ('TWAIT 1 + 1, 0', 'TWAIT 55 + (COUNT == 4) * LOCAL, 0',
                     'TWAIT WAIT_VECTOR:(COUNT - 2), 0'):
            unit = compile_unit(
                '@Work\n#DIM WAIT_VECTOR = 10, 20, 30\n' + body + '\nRETURN\n')
            self.assertTrue(any(i.code == 'timed-wait' for i in unit.issues), (body, unit.issues))

    def test_array_shift_shared_vector(self):
        scope = Symbols(native=True, macro_names=set(), builtins=BUILTINS,
                        compati_rand=False, system_no_target=False,
                        shared={'SHAREDV': Shared('SHAREDV', 'int', 5, False, 0, 1)})
        unit, = lower('@Work\nARRAYSHIFT SHAREDV, 1, 0\nRETURN\n'.encode(),
                      author=False, aliases={}, symbols=scope)
        self.assertFalse(unit.issues, unit.issues)
        self.assertEqual(unit.ops[0].value, (Slot('SHAREDV', (0,)), 1, 0))


if __name__ == '__main__':
    unittest.main()
