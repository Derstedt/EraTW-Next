"""F05: ordered CALL binds an exact canonical unit and never a near name."""
import json
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.pack import _pack


class OrderedCallTargetTests(unittest.TestCase):
    def test_call_target(self):
        rows = (
            ('exact', 1,
             '@SYSTEM_TITLE\nCALL fetchRow\nRETURN\n@FetchRow\nRETURN 1\n@FETCHROW\nRETURN 2\n'),
            ('near name', None,
             '@SYSTEM_TITLE\nCALL fetchRow\nRETURN\n@FetchRows\nRETURN 1\n'),
        )
        for label, target, source in rows:
            with self.subTest(label=label):
                result = build({'a.erb': source})
                entry = unit(result)
                self.assertFalse(entry.issues, entry.issues)
                self.assertIsInstance(result.draft('a.erb'), str)
                op = json.loads(_pack(result))['units'][0]['ops'][0]
                self.assertEqual(op['kind'], 'call')
                self.assertEqual(op['value']['target'], target)
                if target is None:
                    self.assertEqual(op['value']['name'], 'fetchrow')
                    self.assertEqual(op['exact_target'].casefold(), 'fetchrow')
                    self.assertEqual(op['value']['args'], [])
        invalid = build({'a.erb': '@SYSTEM_TITLE\nCALL fetchRow(ARG)\nRETURN\n'})
        self.assertIn('unresolved-call', [issue.code for issue in unit(invalid).issues])
