"""F05: ordered CALLFORM resolves a generated label name."""
import unittest

from tests.test_n01_f09_arrays import build, unit


class OrderedCallFormTests(unittest.TestCase):
    def test_call_form(self):
        rows = [('Page_1', True), ('Other_1', False)]
        for target, accepted in rows:
            with self.subTest(target=target):
                result = build({'a.erb': '@SYSTEM_TITLE\nCALLFORM Page_{SELECTCOM}\nRETURN\n@'
                                        + target + '\nRETURN\n'})
                u = unit(result)
                if not accepted:
                    self.assertTrue(u.issues)
                    continue
                self.assertFalse(u.issues, u.issues)
                self.assertEqual(u.ops[0].kind, 'call-form')
                self.assertIsInstance(result.draft('a.erb'), str)
