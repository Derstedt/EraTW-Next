"""Synthetic F02/F15 actions: lower, draft and pack only; never run the host."""
import json
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.compiler import State
from tools.n01.pack import _pack
from tools.n01.terms import Builtin, Expr, Literal, Slot, Store


class CoreActionTests(unittest.TestCase):
    def test_shared_actions_and_method(self):
        result = Slot('RESULT', (0,))
        master = Slot('MASTER', (0,))
        local = Slot('LOCAL', (0,))
        head = Slot('CALLNAME', ('TARGET',))
        # One shared file, one row per operand shape. The method below covers
        # the second FINDCHARA site. No paths or script commands in the packet.
        cases = [
            (1, 'addcopychara result', 'add-copy-character', (result,)),
            (1, 'PICKUPCHARA MASTER', 'pick-up-character', (master,)),
            (3, 'INITRAND', 'init-rand', None),
            (2, 'DOTRAIN 4', 'do-train', (4,)),
            (1, 'SAVEDATA 24, "MiX,Case"', 'save-live', (24, Literal('MiX,Case'))),
            (1, 'SAVEDATA local, LOCALS', 'save-live', (local, Slot('LOCALS', (0,)))),
            (1, 'SAVECHARA "Unit_7", "Note", MASTER', 'save-character',
             (Literal('Unit_7'), Literal('Note'), master)),
            (1, 'SAVECHARA TOSTR(CFLAG:MASTER:2), CSTR:MASTER:3, MASTER', 'save-character',
             (Builtin('TOSTR', (Slot('CFLAG', ('MASTER', 2)),)), Slot('CSTR', ('MASTER', 3)), master)),
            (1, 'LOADCHARA TOSTR(LOCAL)', 'load-character', (Builtin('TOSTR', (local,)),)),
            (2, 'LOADTEXT (30 + LOCAL)', 'load-text-index', (Expr('+', (30, local)),)),
            (1, 'FINDCHARA CALLNAME, "AbC"', 'store', Store(result, Builtin('FINDCHARA', (head, Literal('AbC'))))),
            (1, 'CHKFONT "MiXeD"', 'store', Store(result, Builtin('CHKFONT', (Literal('MiXeD'),)))),
            (0, 'SAVEDATA 03, "Old"', 'save', (3, 'Old')),
        ]
        body = '\n'.join(row[1] for row in cases)
        built = build({'a.erb': f'@SYSTEM_TITLE\n{body}\nRETURN\n'
                       '@LOOKUP_ACTOR\n#FUNCTION\nFINDCHARA CALLNAME, LOCALS:1\nRETURNF RESULT\n'})
        target = unit(built)
        method = unit(built, 'LOOKUP_ACTOR')
        self.assertFalse(target.issues)
        self.assertFalse(method.issues)
        self.assertEqual(method.ops[0].value, Store(result, Builtin('FINDCHARA', (head, Slot('LOCALS', (1,))))))
        draft = built.draft('a.erb')  # Includes author re-lowering and semantic comparison.
        self.assertIn('"MiX,Case"', draft)
        self.assertIn('存档 3, "Old"', draft)
        wire = json.loads(_pack(built))['units'][0]['ops']
        for i, (sites, line, kind, value) in enumerate(cases):
            with self.subTest(line=line, sites=sites):
                self.assertEqual((target.ops[i].kind, target.ops[i].value), (kind, value))
                self.assertEqual(wire[i]['kind'], kind)
                if kind == 'store':
                    self.assertEqual(wire[i]['value']['dest']['bank'], 'RESULT')
                    self.assertEqual(wire[i]['value']['value']['name'], value.value.name)

    def test_reject_unsafe_or_invalid_shapes(self):
        for line in ['PICKUPCHARA "x"', 'INITRAND 1', 'SAVEDATA 20, 1',
                     'SAVECHARA "../x", "note", MASTER', 'LOADCHARA TOSTR(LOCAL, "00")',
                     'LOADTEXT "file.txt"']:
            with self.subTest(line=line):
                target = unit(build({'a.erb': f'@SYSTEM_TITLE\n{line}\nRETURN\n'}))
                self.assertEqual(target.state, State.BLOCKED)
                self.assertFalse(target.ops)

    def test_do_train_is_not_method_safe(self):
        built = build({'a.erb': '@SYSTEM_TITLE\nRETURN\n@BAD_TRAIN\n#FUNCTION\nDOTRAIN 4\nRETURNF 0\n'})
        target = unit(built, 'BAD_TRAIN')
        self.assertIn('unsafe-method', [issue.code for issue in target.issues])
        self.assertFalse(target.ops)
