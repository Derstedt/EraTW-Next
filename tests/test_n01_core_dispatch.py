import json
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.pack import _pack


class SharedDispatch(unittest.TestCase):
    def test_player_argument(self):
        result = build({'a.erb': '@SYSTEM_TITLE\nTRYCALLFORM Can_Act{SELECTCOM}(1)\n'
                        'TRYCALLFORM Can_Act{SELECTCOM}(0)\nRETURN\n'
                        '@Can_Act1(ARG)\nRETURN ARG\n@Can_Act2(Shown)\n#DIM Shown\nRETURN Shown\n'
                        '@Can_Act3(PLAYER)\nRETURN PLAYER\n'})
        self.assertFalse(unit(result).issues, unit(result).issues)
        result.draft('a.erb')
        ops = json.loads(_pack(result))['units'][0]['ops']
        for op, arg in zip(ops[:2], [1, 0], strict=True):
            with self.subTest(arg=arg):
                self.assertEqual(op['kind'], 'try-form-args')
                self.assertEqual(op['value']['args'], [arg])
                self.assertEqual({r['target']: r['steps'] for r in op['value']['routes']},
                                 {1: ['pass'], 2: ['pass'], 3: ['pass']})

    def test_do_entry(self):
        result = build({'a.erb': '@SYSTEM_TITLE\nSIF LOCAL\nGOTO Done\nDO\nINPUT\n$Done\nWAIT\nLOOP RESULT\nRETURN\n'})
        entry = unit(result)
        self.assertFalse(entry.issues, entry.issues)
        self.assertEqual([op.kind for op in entry.ops if op.kind in ('do', 'loop', 'input-int', 'wait')],
                         ['do', 'input-int', 'wait', 'loop'])
        result.draft('a.erb')
        for body in ('REPEAT 2\n$Done\nWAIT\nREND', 'DO\n$Here\nLOOP 0\nDO\n$Done\nWAIT\nLOOP 0'):
            with self.subTest(body=body):
                line = body.replace('$Here', 'GOTO Done') if '$Here' in body else 'GOTO Done\n' + body
                invalid = build({'a.erb': '@SYSTEM_TITLE\n' + line + '\nRETURN\n'})
                self.assertIn('unsupported-transfer', [i.code for i in unit(invalid).issues])
