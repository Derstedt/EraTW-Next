import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.batch import Profile


class TailRecovery(unittest.TestCase):
    def test_nested_max_after_label(self):
        chain = ' + '.join(f'MARK:TARGET:{i} * 30' for i in range(13))
        text = ('@SYSTEM_TITLE\n$Retry\nLOCAL:3 = MAX(0, LOCAL:3 + ' + chain
                + ')\nSIF LOCAL:3\nGOTO Retry\nRETURN\n')
        result = build({'a.erb': text})
        self.assertFalse(unit(result).issues, unit(result).issues)
        result.draft('a.erb')

    def test_empty_rhs(self):
        text = '@SYSTEM_TITLE\nLOCAL = 3\nIF FLAG:1\nLOCAL = \nENDIF\nRETURN LOCAL\n'
        result = build({'a.erb': text})
        entry = unit(result)
        self.assertFalse(entry.issues, entry.issues)
        self.assertEqual(entry.ops[0].value.value, 3)
        self.assertEqual((entry.ops[2].kind, entry.ops[2].at.line), ('throw', 4))
        self.assertEqual(entry.ops[2].value, '代入文の右辺の読み取りに失敗しました')
        result.draft('a.erb')
        self.assertTrue(unit(build({'a.erb': text}, Profile.native_rules())).issues)
