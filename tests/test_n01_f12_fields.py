"""F12: ordered padding fields keep literal text and an upper-case direction."""
import json
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.pack import _pack


class OrderedPaddingFieldTests(unittest.TestCase):
    # label, source, node type, value (literal 0 or a bank), width, align, next op
    ROWS = (
        ('integer default', 'PRINTFORML [{0,4}]', 'PaddedInteger', 0, 4, None, 'newline'),
        ('integer right', 'PRINTFORM [{LOCAL,4,right}]', 'PaddedInteger', 'LOCAL', 4, 'RIGHT', None),
        ('text left', 'PRINTFORM [%ARGS,15,Left%]', 'PaddedText', 'ARGS', 15, 'LEFT', None),
    )

    def test_fields(self):
        for label, source, node_type, value, width, align, next_kind in self.ROWS:
            with self.subTest(label=label):
                result = build({'a.erb': '@SYSTEM_TITLE\n' + source + '\nRETURN\n'})
                target = unit(result)
                self.assertFalse(target.issues, target.issues)
                self.assertIsInstance(result.draft('a.erb'), str)
                packet = json.loads(_pack(result))['units'][0]['ops']
                fragments = packet[0]['value']['fragments']
                self.assertEqual(len(fragments), 3, fragments)
                self.assertEqual((fragments[0], fragments[2]), ('[', ']'))
                node = fragments[1]
                self.assertEqual((node['type'], node['width'], node['align']),
                                 (node_type, width, align))
                if isinstance(value, int):
                    self.assertEqual(node['value'], value)
                else:
                    self.assertEqual(node['value']['bank'], value)
                if next_kind is not None:
                    self.assertEqual(packet[1]['kind'], next_kind)


if __name__ == '__main__':
    unittest.main()
