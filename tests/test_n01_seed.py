"""F15: ordered RANDOMIZE keeps one real integer seed."""
import json
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.pack import _pack
from tools.n01.terms import Expr, Index, Slot


class OrderedSeedTests(unittest.TestCase):
    def test_randomize(self):
        rows = (
            ('private', {},
             '@SYSTEM_TITLE\n#DIM SeedCell\nRANDOMIZE SeedCell\nRETURN\n',
             'SYSTEM_TITLE', Slot('SEEDCELL', (0,))),
            ('shared subscript', {'a.erh': '#DIM SAVEDATA Vector, 10\n'},
             '@SYSTEM_TITLE\n#DIM Pick\nRANDOMIZE vector:Pick\nRETURN\n',
             'SYSTEM_TITLE', Slot('Vector', (Index(Slot('PICK', (0,))),))),
            ('function day', {},
             '@SYSTEM_TITLE\nRETURN\n@Seed()\n#FUNCTION\nRANDOMIZE DAY:0\nRETURNF 1\n',
             'Seed', Slot('DAY', (0,))),
            ('function sum', {},
             '@SYSTEM_TITLE\nRETURN\n@Seed()\n#FUNCTION\nRANDOMIZE (DAY:0 + TIME:0)\nRETURNF 1\n',
             'Seed', Expr('+', (Slot('DAY', (0,)), Slot('TIME', (0,))))),
        )
        for label, extra, body, name, seed in rows:
            with self.subTest(label=label):
                result = build({'a.erb': body, **extra})
                target = unit(result, name)
                self.assertFalse(target.issues, target.issues)
                self.assertIsInstance(result.draft('a.erb'), str)
                op = target.ops[0]
                self.assertEqual(op.kind, 'randomize')
                self.assertEqual(op.value, seed)
                payload = json.loads(_pack(result))
                self.assertTrue(any(packed['kind'] == 'randomize'
                                    for block in payload['units'] for packed in block['ops']))
        for body in ('@SYSTEM_TITLE\nRANDOMIZE ARGS\nRETURN\n',
                     '@SYSTEM_TITLE\nRANDOMIZE\nRETURN\n'):
            with self.subTest(body=body):
                self.assertTrue(unit(build({'a.erb': body})).issues)
