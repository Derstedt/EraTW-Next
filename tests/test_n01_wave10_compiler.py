"""Wave-10 compiler checks for native CASE, additive TWAIT, ADDCHARA and CALLFORM."""
import unittest

from tools.n01.compiler import Inclusive, lower
from tools.n01.symbols import BUILTINS, Shared, Symbols
from tools.n01.terms import Slot


def compile_unit(text: str, *, author=False, engine_ordered=False, shared=None):
    symbols = Symbols(native=True, macro_names=set(), builtins=BUILTINS,
                      compati_rand=False, system_no_target=False,
                      shared=shared or {})
    symbols.headers_known = True
    symbols.engine_ordered = engine_ordered
    unit, = lower(text.encode('utf-8'), author=author, aliases={}, symbols=symbols)[:1]
    return unit


class Wave10CompilerTests(unittest.TestCase):
    def test_native_case_live_conditions_and_slot_value(self):
        unit = compile_unit(
            '@Work(ARG)\n'
            'SELECTCASE ARG\n'
            'CASE 3 && EXP:TARGET:0 > 0\nWAIT\n'
            'CASE -3 || -5\nWAIT\n'
            'CASE SELECTCOM\nWAIT\n'
            'CASE 1 TO 3\nWAIT\n'
            'ENDSELECT\nRETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        cases = [op.value for op in unit.ops if op.kind == 'case']
        self.assertEqual(len(cases), 4)
        self.assertEqual(cases[0][0].op, '&&')
        self.assertEqual(cases[1][0].op, '||')
        self.assertEqual(cases[2], (Slot('SELECTCOM', (0,)),))
        self.assertIsInstance(cases[3][0], Inclusive)

    def test_native_case_old_negative_shapes_stay_rejected(self):
        for item in ('ARG + 1', 'RAND:2 || 0', 'ARG || 2',
                     'IS > FLAG:(RAND:2)', '01 || 2'):
            unit = compile_unit(
                '@Work(ARG)\nSELECTCASE ARG\nCASE ' + item + '\nWAIT\nENDSELECT\nRETURN\n')
            self.assertEqual({issue.code for issue in unit.issues}, {'case-value'}, item)

    def test_twait_additive_live_terms_preserve_expression(self):
        unit = compile_unit(
            '@Work\nFOR COUNT, 0, 3\n'
            'TWAIT 550 + COUNT * 75 + (COUNT == 2) * 700, 0\n'
            'NEXT\nRETURN\n')
        self.assertFalse(unit.issues, unit.issues)
        wait = next(op for op in unit.ops if op.kind == 'timed-wait')
        expression, flag = wait.value
        self.assertEqual(flag, 0)
        self.assertEqual(expression.op, '+')
        left, right = expression.args
        self.assertEqual(left.op, '+')
        self.assertEqual(left.args[0], 550)
        self.assertEqual(left.args[1].op, '*')
        self.assertEqual(right.op, '*')
        self.assertEqual(right.args[0].op, '==')
        for body in ('TWAIT 1 + 1, 0', 'TWAIT 55 + (COUNT == 4) * LOCAL, 0'):
            bad = compile_unit('@Work\n' + body + '\nRETURN\n')
            self.assertEqual({issue.code for issue in bad.issues}, {'timed-wait'}, body)

    def test_addchara_shared_slot_and_author_word(self):
        shared = {'RANDOM_CHARANUM': Shared('RANDOM_CHARANUM', 'int', 1, False, 0, 1)}
        unit = compile_unit('@Work\nADDCHARA RANDOM_CHARANUM\nRETURN\n', shared=shared)
        self.assertFalse(unit.issues, unit.issues)
        op = next(op for op in unit.ops if op.kind == 'add-character')
        self.assertEqual(op.value, Slot('RANDOM_CHARANUM', (0,)))
        author = compile_unit('场景 Work\n添加角色 RANDOM_CHARANUM\n返回 0\n',
                              author=True, shared=shared)
        self.assertFalse(author.issues, author.issues)
        self.assertIn('add-character', [op.kind for op in author.ops])
        for body in ('ADDCHARA RANDOM_CHARANUM, RESULT', 'ADDCHARA 0'):
            bad = compile_unit('@Work\n' + body + '\nRETURN\n', shared=shared)
            self.assertEqual({issue.code for issue in bad.issues}, {'add-character'}, body)

    def test_callform_shared_scalar_requires_engine_order(self):
        shared = {'MAIN_MAP': Shared('MAIN_MAP', 'int', 1, False, 0, 1)}
        unit = compile_unit('@Work\nCALLFORM Map_{MAIN_MAP}\nRETURN\n',
                            engine_ordered=True, shared=shared)
        self.assertFalse(unit.issues, unit.issues)
        op = next(op for op in unit.ops if op.kind == 'call-form')
        self.assertEqual(op.value.fragments, ('Map_', Slot('MAIN_MAP', (0,))))
        old = compile_unit('@Work\nCALLFORM Map_{MAIN_MAP}\nRETURN\n',
                           engine_ordered=False, shared=shared)
        self.assertEqual({issue.code for issue in old.issues}, {'dynamic'})


if __name__ == '__main__':
    unittest.main()
