"""Wave-2 DS-1 compiler checks for native instruction and binding shapes."""
import unittest

from tools.n01.compiler import lower
from tools.n01.symbols import BUILTINS, Symbols
from tools.n01.terms import Expr, Format, Index, RandomRange, Slot


def compile_unit(text: str, **symbols_kwargs):
    options = dict(native=True, macro_names=set(), builtins=BUILTINS, compati_rand=False)
    options.update(symbols_kwargs)
    symbols = Symbols(**options)
    unit, = lower(text.encode('utf-8'), author=False, aliases={}, symbols=symbols)
    return unit


class Wave2CompilerTests(unittest.TestCase):
    def test_timed_wait_three_native_shapes(self):
        unit = compile_unit(
            '@Work\n#DIM TIME_REDRAW\n#DIM WAIT_VECTOR = 10, 20, 30\n'
            'TWAIT TIME_REDRAW, 0\nTWAIT (WAIT_VECTOR:(COUNT - 1)), 0\n'
            'TWAIT 100 + RAND(2, 5) * 10, 0\nRETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        waits = [op.value for op in unit.ops if op.kind == 'timed-wait']
        self.assertEqual(waits[0], (Slot('TIME_REDRAW', (0,)), 0))
        self.assertEqual(waits[1], (
            Slot('WAIT_VECTOR', (Index(Expr('-', (Slot('COUNT', (0,)), 1))),)), 0))
        self.assertEqual(waits[2], (
            Expr('+', (100, Expr('*', (RandomRange(2, 5), 10)))), 0))

    def test_timed_wait_rejects_unproven_shapes(self):
        for body in ('TWAIT 1 + 1, 0', 'TWAIT 100 + RAND(2, 5), 0',
                     'TWAIT 100 + RAND(2, 5) * LOCAL, 0',
                     'TWAIT WAIT_VECTOR:(COUNT - 2), 0'):
            unit = compile_unit(
                '@Work\n#DIM WAIT_VECTOR = 10, 20, 30\n' + body + '\nRETURN\n')
            self.assertTrue(unit.issues, body)
        unknown = compile_unit('@Work\nTWAIT ARG, 0\nRETURN\n', macro_names=None)
        self.assertEqual(unknown.issues[0].code, 'timed-wait')
        missing = compile_unit('@Work\nTWAIT TIME_REDRAW, 0\nRETURN\n')
        self.assertTrue(missing.issues)

    def test_four_native_instruction_shapes(self):
        unit = compile_unit(
            '@Work\n#DIM GID\n#DIM VECTOR, 4\n'
            'GDISPOSE GID\nGDISPOSE 3\nGDISPOSE VECTOR:COUNT\n'
            'SETANIMETIMER 0\nSETANIMETIMER 32627\n'
            'STRLENFORM abc\nSTRLENFORM x%LOCALS%\nGETMILLISECOND\nRETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        kinds = [op.kind for op in unit.ops]
        self.assertEqual(kinds.count('gdispose'), 3)
        self.assertEqual(kinds.count('set-anime-timer'), 2)
        self.assertEqual(kinds.count('strlen-form'), 2)
        self.assertEqual(kinds.count('get-millisecond'), 1)
        dispose = [op.value for op in unit.ops if op.kind == 'gdispose']
        self.assertEqual(dispose[0], Slot('GID', (0,)))
        self.assertEqual(dispose[1], 3)
        self.assertEqual(dispose[2], Slot('VECTOR', (Index(Slot('COUNT', (0,))),)))
        timers = [op.value for op in unit.ops if op.kind == 'set-anime-timer']
        self.assertEqual(timers, [0, 32627])
        forms = [op.value for op in unit.ops if op.kind == 'strlen-form']
        self.assertEqual(forms[0], 'abc')
        self.assertIsInstance(forms[1], Format)
        self.assertEqual(next(op.value for op in unit.ops
                             if op.kind == 'get-millisecond'), None)

    def test_four_instruction_rejections(self):
        for body in ('GDISPOSE GID + 1', 'GDISPOSE -1', 'GDISPOSE 1, 2',
                     'SETANIMETIMER -1', 'SETANIMETIMER 32768', 'SETANIMETIMER NOPE',
                     'GETMILLISECOND 1'):
            unit = compile_unit('@Work\n#DIM GID\n' + body + '\nRETURN\n')
            self.assertTrue(unit.issues, body)

    def test_author_words_lower(self):
        scope = Symbols(native=True, macro_names=set(), builtins=BUILTINS, compati_rand=False)
        authored, = lower(
            '场景 Work\n回收图像 3\n动画间隔 150\n插值长度 abc\n读取毫秒\n返回 0\n'.encode('utf-8'),
            author=True, aliases={}, symbols=scope)
        self.assertFalse(authored.issues, authored.issues)
        self.assertEqual([op.kind for op in authored.ops[:5]],
                         ['gdispose', 'set-anime-timer', 'strlen-form',
                          'get-millisecond', 'return'])
        self.assertEqual(authored.ops[0].value, 3)
        self.assertEqual(authored.ops[1].value, 150)
        self.assertEqual(authored.ops[2].value, 'abc')


if __name__ == '__main__':
    unittest.main()
