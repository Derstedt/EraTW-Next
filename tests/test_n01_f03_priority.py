"""F03: ordered #PRI marks the first event entry only."""
import unittest

from tests.test_n01_f09_arrays import build


class OrderedPriorityTests(unittest.TestCase):
    def test_priority(self):
        for name in ('EVENTTRAIN', 'EVENTTURNEND'):
            with self.subTest(name=name):
                result = build({'a.erb': '@SYSTEM_TITLE\nRETURN\n@' + name + '\n#PRI\nRETURN\n@'
                                        + name + '\nRETURN\n'})
                entry, first, second = result.files['a.erb']
                self.assertFalse([(unit.name, issue.code) for unit in result.files['a.erb']
                                  for issue in unit.issues])
                self.assertIsInstance(result.draft('a.erb'), str)
                self.assertEqual(first.ops[0].kind, 'event-priority')
                self.assertIsNone(first.ops[0].value)
                self.assertNotIn('event-priority', [op.kind for op in second.ops])
        result = build({'a.erb': '@SYSTEM_TITLE\nRETURN\n@EVENTTRAIN\nRETURN\n#PRI\nRETURN\n'})
        self.assertTrue(result.files['a.erb'][1].issues)
