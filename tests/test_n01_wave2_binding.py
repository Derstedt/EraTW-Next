"""Wave-2 binding and author-draft contract tests for the shared N01 core."""
import unittest
from types import SimpleNamespace

from tools.n01.batch import Build, _native_instruction_draft
from tools.n01.compiler import Op, lower
from tools.n01.symbols import BUILTINS, Shared, Symbols
from tools.n01.terms import Format, Invalid, Literal, PaddedText, RandomRange, Slot, Unsupported, expression, formatted


def native(**kwargs):
    kwargs.setdefault('builtins', BUILTINS)
    kwargs.setdefault('headers_known', True)
    kwargs.setdefault('macro_names', set())
    return Symbols(native=True, **kwargs)


class Wave2BindingTests(unittest.TestCase):
    def test_unused_anchor_draft_roundtrip(self):
        # Synthetic shape: an unused label retained inside a generated retry DO.
        raw = (b'@ROUTINE\n$RETRY\nPRINTFORML alpha\n$UNUSED\n'
               b'IF RESULT == 1\nGOTO RETRY\nENDIF\nRETURN 0\n')
        symbols = native()
        unit, = lower(raw, author=False, aliases={}, symbols=symbols)
        self.assertFalse(unit.issues)
        self.assertIn('local-anchor', [op.kind for op in unit.ops])
        build = Build((), SimpleNamespace(aliases=(), adapted=False),
                      {'a.erb': (unit,)}, 0, symbols)
        draft = build.draft('a.erb')
        lines = draft.splitlines()
        self.assertEqual(lines[0], '场景 ROUTINE')
        self.assertIn('局部标记 UNUSED', lines)
        self.assertLess(lines.index('执行'), lines.index('局部标记 UNUSED'))
        self.assertTrue(any(line.startswith('执行') for line in lines))

    def test_fullwidth_question_mask_only(self):
        symbols = native()
        symbols.shared['LABEL_TEXT'] = Shared('LABEL_TEXT', 'str', 8, False, 0, 1)
        mask = formatted('%"？" * (STRLENS(LABEL_TEXT:3) / 2), 30, LEFT%', symbols)
        self.assertIsInstance(mask.fragments[0], PaddedText)
        value = mask.fragments[0].value
        self.assertEqual(value.op, '*')
        self.assertEqual(value.args[0], Literal('？'))
        star = formatted('%"*" * (STRLENS(LABEL_TEXT:3) / 2), 30, LEFT%', symbols)
        self.assertEqual(star.fragments[0].value.args[0], Literal('*'))
        for marker in ('?', 'x', '　'):
            with self.assertRaises((Invalid, Unsupported), msg=marker):
                formatted(f'%"{marker}" * (STRLENS(LABEL_TEXT:3) / 2), 30, LEFT%', symbols)

    def test_rand_local_fixed_low_positive_constant(self):
        symbols = native(compati_rand=False)
        symbols.header('const.erh', b'#DIM CONST MAXPANTS = 27\n', strict=True)
        expected = RandomRange(Slot('LOCAL', (0,)), 27)
        self.assertEqual(expression('RAND(LOCAL:0, MAXPANTS)', symbols), expected)
        self.assertEqual(expression('RAND(LOCAL:0, 27)', symbols), RandomRange(Slot('LOCAL', (0,)), 27))
        for bad in ('RAND(ARG, 7)', 'RAND(ARG, 27)', 'RAND(0)'):
            with self.assertRaises(Invalid, msg=bad):
                expression(bad, symbols)
        unknown = Symbols(native=True, builtins=BUILTINS, compati_rand=False)
        with self.assertRaises(Invalid):
            expression('RAND(LOCAL:0, 7)', unknown)

    def test_wave2_draft_keyword_shape(self):
        at = SimpleNamespace(line=1)
        self.assertEqual(_native_instruction_draft(Op('gdispose', Slot('LOCAL', (0,)), at)), '回收图像 LOCAL:0')
        self.assertEqual(_native_instruction_draft(Op('gdispose', 3, at)), '回收图像 3')
        self.assertEqual(_native_instruction_draft(Op('set-anime-timer', 0, at)), '动画间隔 0')
        self.assertEqual(_native_instruction_draft(Op('set-anime-timer', 50, at)), '动画间隔 50')
        form = Format(('a%b',))
        self.assertEqual(_native_instruction_draft(Op('strlen-form', form, at)),
                         '插值长度 a\\%b')
        self.assertEqual(_native_instruction_draft(Op('strlen-form', 'x%y', at)),
                         '插值长度 x\\%y')
        self.assertEqual(_native_instruction_draft(Op('get-millisecond', None, at)), '读取毫秒')
        from tools.n01.batch import Profile
        symbols = native(compati_rand=False)
        raw = (b'@Marker\n#DIM RATE, 3 = 1, 2, 3\nTWAIT (RATE:(COUNT - 1)), 0\n'
               b'GDISPOSE 3\nSETANIMETIMER 20\nSTRLENFORM x%LOCALS%\nGETMILLISECOND\nRETURN\n')
        units = lower(raw, author=False, aliases={}, symbols=symbols)
        self.assertFalse(units[0].issues)
        draft = Build((), Profile.native_rules(), {'a.erb': units}, 0, symbols).draft('a.erb')
        self.assertIn('读取毫秒', draft)


if __name__ == '__main__':
    unittest.main()
