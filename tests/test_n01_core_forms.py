"""Import-only repairs leave ordinary live IR operands."""
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.terms import ConditionalText, Slot, TextMethod


class CoreForms(unittest.TestCase):
    def test_fields(self):
        for line, expected in [('【%{CFLAG:99:1001}%】', Slot('CFLAG', (99, 1001))),
                               ('「%Caption()❤」', TextMethod('caption', ()) )]:
            with self.subTest(line=line):
                result = build({'a.erb': '@SYSTEM_TITLE\nPRINTFORML ' + line + '\nRETURN\n'
                                '@Caption()\n#FUNCTIONS\nRETURNF "ok"\n'})
                target = unit(result)
                self.assertFalse(target.issues, target.issues)
                self.assertEqual(target.ops[0].value.fragments, (line[0], expected, line[line.rfind(')') + 1:] if ')' in line else '】'))
                result.draft('a.erb')

    def test_join(self):
        result = build({'a.erb': '@SYSTEM_TITLE\n#DIMS Phrase\n{\nPhrase = /%\\@ LOCAL\n?A\n/B\n#C\n/D\n/E \\@%\n}\nRETURN\n'})
        target = unit(result)
        self.assertFalse(target.issues, target.issues)
        arm, = [v for v in target.ops[0].value.value.fragments if isinstance(v, ConditionalText)]
        self.assertEqual((arm.yes, arm.no), ('A /B', 'C /D /E'))
        result.draft('a.erb')

    def test_unbound(self):
        for line in ('%Unknown()!', '%{CFLAG:0:0}', '%{ARGS}%'):
            with self.subTest(line=line):
                self.assertTrue(unit(build({'a.erb': '@SYSTEM_TITLE\nPRINTFORML ' + line + '\nRETURN\n'})).issues)
