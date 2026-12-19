import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.pack import _pack


class FormRecovery(unittest.TestCase):
    def test_missing_display(self):
        source = ('@SYSTEM_TITLE\n#DIM Actor\nSELECTCASE ARG\nCASE 718\n'
                  'PRINTFORMW %CALLNAME:Actor%:%GIRL_SOUBI_NAME(3, CFLAG:(FLAG:12):753)%!\n'
                  'ENDSELECT\nRETURN\n')
        for method, kind in [('', 'throw'), ('@GIRL_SOUBI_NAME(ARG,ARG:1)\n#FUNCTIONS\nRETURNF "ok"\n', 'format')]:
            with self.subTest(kind=kind):
                result = build({'a.erb': source + method})
                entry = unit(result)
                self.assertFalse(entry.issues, entry.issues)
                self.assertEqual(entry.ops[2].kind, kind)
                if method:
                    self.assertEqual(entry.ops[4].kind, 'wait')
                else:
                    self.assertIn('GIRL_SOUBI_NAME', entry.ops[2].value)
                    self.assertEqual(entry.ops[3].kind, 'end-select')
                result.draft('a.erb')
                _pack(result)

    def test_text_return(self):
        parts = ' + '.join(f'ARGS:{i} * LIMIT(ARG:0 * ARG:2 / ARG:1, 0, ARG:2)' for i in range(5))
        result = build({'a.erb': '@SYSTEM_TITLE\nRETURN\n@Caption\n#FUNCTIONS\nRETURNF ' + parts + '\n'})
        self.assertFalse(unit(result, 'Caption').issues)
        result.draft('a.erb')
