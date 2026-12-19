"""F13: each ordered print mode keeps the same padding field."""
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.terms import PaddedText


class OrderedPrintModeTests(unittest.TestCase):
    def test_modes(self):
        rows = (
            ('PRINTPLAINFORM', 'plain-format'),
            ('PRINTFORMDL', 'default-line'),
            ('PRINTFORMDW', 'default-pause-line'),
        )
        source = '@SYSTEM_TITLE\n' + ''.join(
            instruction + ' [%ARGS,4,Left%]\n' for instruction, _ in rows) + 'RETURN\n'
        target = unit(build({'a.erb': source}))
        self.assertFalse(target.issues, target.issues)
        self.assertEqual([op.kind for op in target.ops[:4]],
                         [kind for _, kind in rows] + ['return'])
        for (_, kind), op in zip(rows, target.ops[:3]):
            with self.subTest(kind=kind):
                fragments = op.value.fragments
                self.assertEqual(len(fragments), 3, fragments)
                self.assertEqual((fragments[0], fragments[2]), ('[', ']'))
                node = fragments[1]
                self.assertIsInstance(node, PaddedText)
                self.assertEqual((node.value.bank, node.width, node.align), ('ARGS', 4, 'LEFT'))
