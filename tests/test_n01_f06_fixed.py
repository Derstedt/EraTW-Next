"""F06: host signature arity on ordered builtin calls."""
import json
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.pack import _pack


def builtin_count(node, name: str) -> int:
    """Count Builtin nodes with this exact upper-case name in a wire subtree."""
    if isinstance(node, dict):
        own = 1 if node.get('type') == 'Builtin' and node.get('name') == name else 0
        return own + sum(builtin_count(value, name) for value in node.values())
    if isinstance(node, list):
        return sum(builtin_count(value, name) for value in node)
    return 0


class OrderedBuiltinSignatureTests(unittest.TestCase):
    # Five verified host signatures: one accepted and one rejected call each.
    ROWS = (
        ('html_escape', "LOCALS '= html_escape(ARGS)",
         "LOCALS '= html_escape(1)", 'HTML_ESCAPE'),
        ('HTML_TOPLAINTEXT', "LOCALS '= HTML_TOPLAINTEXT(ARGS)",
         "LOCALS '= HTML_TOPLAINTEXT()", 'HTML_TOPLAINTEXT'),
        ('Convert', "LOCALS '= Convert(LOCAL,16)",
         "LOCALS '= Convert(LOCAL)", 'CONVERT'),
        ('COLOR_FROMRGB', 'RESULT = COLOR_FROMRGB(LOCAL,1,2)',
         'RESULT = COLOR_FROMRGB(1,2)', 'COLOR_FROMRGB'),
        ('printcperline', 'RESULT = printcperline()',
         'RESULT = printcperline(1)', 'PRINTCPERLINE'),
    )

    def test_signatures(self):
        for label, good, bad, name in self.ROWS:
            with self.subTest(label=label, case='accepted'):
                result = build({'a.erb': '@SYSTEM_TITLE\n' + good + '\nRETURN\n'})
                target = unit(result)
                self.assertFalse(target.issues, target.issues)
                self.assertIsInstance(result.draft('a.erb'), str)
                ops = json.loads(_pack(result))['units'][0]['ops'][0]
                self.assertEqual(builtin_count(ops, name), 1, ops)
            with self.subTest(label=label, case='rejected'):
                result = build({'a.erb': '@SYSTEM_TITLE\n' + bad + '\nRETURN\n'})
                self.assertTrue(unit(result).issues)
                with self.assertRaises(ValueError):
                    result.draft('a.erb')


if __name__ == '__main__':
    unittest.main()
