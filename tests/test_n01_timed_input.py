"""Ordered F14/F15 timed inputs. Synthetic operands only, never source text."""
import json
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.compiler import State
from tools.n01.pack import _pack
from tools.n01.terms import Draw, Expr, Literal, Slot


class OrderedTimedInputTests(unittest.TestCase):
    def test_site_shapes_and_draft_round_trip(self):
        delay = Slot('N01_DELAY', (0,))
        negative = Expr('-', (7,))
        # Seven shapes, in manifest order within each command (14 + 1 + 6).
        cases = [
            (7, 'TINPUT N01_DELAY, -7, 0', 'timed-int', '限时输入整数', (delay, negative, 0)),
            (4, 'tinput n01_Delay, 5, 1, ""', 'timed-int', '限时输入整数', (delay, 5, 1, Literal(''))),
            (1, 'TINPUT 850, -7, 1', 'timed-int', '限时输入整数', (850, negative, 1)),
            (2, 'TINPUT 850, -7', 'timed-int', '限时输入整数', (850, negative)),
            (1, 'TINPUTS n01_delay, "MiX,Case", 0, ""', 'timed-text', '限时输入文本',
             (delay, Literal('MiX,Case'), 0, Literal(''))),
            (5, 'TONEINPUTS N01_DELAY, "AbC", 0', 'timed-one-text', '限时单次输入文本',
             (delay, Literal('AbC'), 0)),
            (1, 'TONEINPUTS 850, "", 1', 'timed-one-text', '限时单次输入文本', (850, Literal(''), 1)),
        ]
        for count, line, kind, word, expected in cases:
            with self.subTest(line=line, sites=count):
                built = build({'a.erb': f'@SYSTEM_TITLE\n#DIM N01_DELAY\n{line}\nRETURN\n'})
                target = unit(built)
                self.assertFalse(target.issues)
                self.assertEqual((target.ops[0].kind, target.ops[0].value), (kind, expected))
                self.assertIn('\n' + word + ' ', built.draft('a.erb'))
                wire = json.loads(_pack(built))['units'][0]['ops'][0]
                self.assertEqual((wire['kind'], len(wire['value'])), (kind, len(expected)))
                if isinstance(expected[1], Literal):
                    self.assertEqual(wire['value'][1], {'type': 'Literal', 'text': expected[1].text})

    def test_live_wait_before_back_edge_and_loop_restart(self):
        # RESTART inside DO requires a real yield. Retain the dollar edge and
        # all four live operands; do not insert a synthetic WAIT or RESULT store.
        cases = [
            ('TINPUT', 'timed-int', 'RESULT', Slot('RESULT', (0,))),
            ('TINPUTS', 'timed-text', 'RESULTS', Slot('RESULTS', (0,))),
            ('TONEINPUTS', 'timed-one-text', 'RESULTS', Slot('RESULTS', (0,))),
        ]
        for command, kind, fallback, term in cases:
            with self.subTest(command=command):
                built = build({'a.erb': '@SYSTEM_TITLE\nCALL ASK_AGAIN\nRETURN\n@ASK_AGAIN\nDO\n$RETRY_HERE\n'
                               f'{command} RAND:500, {fallback}, LOCAL:1, LOCALS:2\n'
                               'IF LOCAL:3\nGOTO RETRY_HERE\nENDIF\nRESTART\nLOOP 0\nRETURN\n'})
                target = unit(built, 'ASK_AGAIN')
                self.assertFalse(target.issues)
                self.assertEqual([op.kind for op in target.ops],
                                 ['do', 'local-point', kind, 'if', 'local-edge', 'end',
                                  'restart-procedure', 'loop', 'return'])
                self.assertEqual(target.ops[1].value, target.ops[4].value)
                self.assertEqual(target.ops[2].value, (Draw(500), term, Slot('LOCAL', (1,)), Slot('LOCALS', (2,))))
                self.assertIn('RAND:500', built.draft('a.erb'))

    def test_reject_invalid_signatures(self):
        cases = [
            'TINPUT 100', 'TINPUT 100, 1, 1, "", 0', 'TINPUT 100, 1,, "x"',
            'TINPUT "100", 1', 'TINPUT 100, "1"', 'TINPUTS 100, 1',
            'TONEINPUTS 100, "x", "1"', 'TINPUTS 100, "x", 1, 0',
        ]
        for line in cases:
            with self.subTest(line=line):
                target = unit(build({'a.erb': f'@SYSTEM_TITLE\n{line}\nRETURN\n'}))
                self.assertEqual(target.state, State.BLOCKED)
                self.assertFalse(target.ops)

    def test_method_cannot_wait(self):
        built = build({'a.erb': '@SYSTEM_TITLE\nRETURN\n@READ_NOW\n#FUNCTION\nTONEINPUTS 100, "x"\nRETURNF 0\n'})
        target = unit(built, 'READ_NOW')
        self.assertIn('unsafe-method', [issue.code for issue in target.issues])
        self.assertFalse(target.ops)
