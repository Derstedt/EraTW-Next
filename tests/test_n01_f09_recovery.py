"""Ordered F09: the author copy must survive the real structural comparison."""
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.compiler import RowFill, State
from tools.n01.terms import Expr, Fill, Index, Literal, Method, SharedTextSlot, Slot


class RecoveryTests(unittest.TestCase):
    def draft(self, source, **extra):
        result = build({'a.erb': '@SYSTEM_TITLE\n' + source, **extra})
        self.assertFalse([(u.name, i.code, i.at.line) for u in result.files['a.erb'] for i in u.issues])
        return unit(result).ops, result.draft('a.erb')

    def test_live_columns(self):
        for line, kind, value, text in [
            ('VARSET RESULTS', 'fill', Fill('RESULTS', Literal('')), '整列 RESULTS, ""'),
            ('VARSET results, 差分', 'fill', Fill('RESULTS', SharedTextSlot('差分', (0,))), '整列 RESULTS, 差分:0'),
            ('VARSET Locals , "VoId"', 'fill', Fill('LOCALS', Literal('VoId')), '整列 LOCALS, "VoId"'),
            ('VARSET locals,', 'clear-text', 'LOCALS', '清空整列 LOCALS'),
            ('VARSET RESULT', 'fill', Fill('RESULT', 0), '整列 RESULT, 0'),
            ('VARSET 差分', 'clear-array', '差分', '清空数组 差分'),
        ]:
            with self.subTest(line=line):
                ops, draft = self.draft(f'#DIMS 差分\n{line}\nRETURN\n')
                self.assertEqual([(o.kind, o.value) for o in ops[:-1]], [(kind, value)])
                self.assertIn(text, draft.splitlines())

    def test_character_rows(self):
        for line, expected in [
            ('VARSET weather:ARG:0, ""', RowFill(SharedTextSlot('Weather', (Index(Slot('ARG', (0,))), 0)), Literal(''), None, None)),
            ('VARSET BASE:ownerId:40, 0, 40, 86', RowFill(Slot('BASE', (Index(Slot('OwnerId', (0,))), 40)), 0, 40, 86)),
            ('VARSET CFLAG:30:0, 0, 1698, 1701', RowFill(Slot('CFLAG', (30, 0)), 0, 1698, 1701)),
        ]:
            with self.subTest(line=line):
                ops, draft = self.draft(f'$Retry\n{line}\nRETURN\n', **{
                    'a.erh': '#DIMS CHARADATA SAVEDATA Weather, 11\n#DIM SAVEDATA OwnerId\n'})
                self.assertEqual([o.value for o in ops if o.kind == 'fill-row'], [expected])
                self.assertEqual(draft.count('整列 '), 1)

    def test_long_store(self):
        rhs = ' + '.join(f'Trophy:{n}' for n in range(1, 31))
        ops, text = self.draft(f'RESULT:3 = {rhs}\nRETURN\n', **{'a.erh': '#DIM SAVEDATA Trophy, 32\n'})
        tree = ops[0].value.value
        for n in range(30, 1, -1):
            self.assertIsInstance(tree, Expr)
            self.assertEqual((tree.op, tree.args[1]), ('+', Slot('Trophy', (n,))))
            tree = tree.args[0]
        self.assertEqual(tree, Slot('Trophy', (1,)))
        self.assertIn('赋值 RESULT:3 = ' + rhs, text.splitlines())

    def test_column_and_method(self):
        ops, text = self.draft('TFLAG:KeyName = 1\nSIF TFLAG:KeyName\nRESULT = KeyName(1)\nRETURN\n'
                               '@KeyName(ARG)\n#FUNCTION\nRETURNF ARG\n', **{'CSV/TFLAG.csv': '14,KeyName\n'})
        self.assertEqual(ops[0].value.dest, Slot('TFLAG', (14,)))
        self.assertEqual(ops[1].value, Slot('TFLAG', (14,)))
        self.assertIn('keyname(1)', text)

    def test_call_axis(self):
        ops, text = self.draft('Visit:(PickCell()) = 1\nRETURN\n@PickCell()\n#FUNCTION\nRETURNF 3\n',
                               **{'a.erh': '#DIM SAVEDATA Visit, 10\n'})
        self.assertEqual(ops[0].kind, 'store')
        self.assertEqual(ops[0].value.dest, Slot('Visit', (Index(Method('pickcell', ())),)))
        self.assertEqual(text.count('pickcell()'), 1)

    def test_refusals(self):
        for line, code in [('VARSET RESULTS, 1', 'fill-type'), ('VARSET RESULTS:ARG, ""', 'fill-target'),
                           ('VARSET Weather:ARG:11, ""', 'shared-index'), ('VARSET Weather:ARG:0, 0', 'fill-type'),
                           ('VARSET Weather:ARG:0, "", 0, 12', 'fill-range'), ('TFLAG:Missing = 0', 'index'),
                           ('ITEM:(PickCell()) += LOCAL', 'unstable-index')]:
            with self.subTest(line=line):
                result = build({'a.erh': '#DIMS CHARADATA SAVEDATA Weather, 11\n',
                                'a.erb': '@SYSTEM_TITLE\n' + line + '\nRETURN\n@PickCell()\n#FUNCTION\nRETURNF 3\n'})
                self.assertIn(code, [i.code for i in unit(result).issues if i.state == State.BLOCKED])
                with self.assertRaisesRegex(ValueError, 'incomplete source'):
                    result.draft('a.erb')
