"""Ordered print of a bound text method, not a runtime source program."""
import json
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.pack import _pack
from tools.n01.terms import calls


class MethodDisplay(unittest.TestCase):
    def test_live_value(self):
        for spelling, bank, axes in [('PrevRoom', 'PREVROOM', [0]),
                                     ('CFLAG:arg:300', 'CFLAG', ['ARG', 300]),
                                     ('CFLAG:MASTER:300', 'CFLAG', ['MASTER', 300])]:
            with self.subTest(spelling=spelling):
                result = build({'a.erb': f'''@SYSTEM_TITLE
#DIM PrevRoom
PRINTFORMS RoomLabel({spelling})
WAIT
RETURN
@RoomLabel(ARG)
#FUNCTIONS
FLAG:1 += 1
RETURNF STR:(ARG)
'''})
                self.assertFalse([(u.name, i.code) for u in result.files['a.erb'] for i in u.issues])
                self.assertEqual([c.name for c in calls(unit(result).ops)], ['roomlabel'])
                self.assertIn('方法显示值 roomlabel(', result.draft('a.erb'))
                root, label = json.loads(_pack(result))['units']
                self.assertEqual([o['kind'] for o in root['ops']], ['method-display', 'wait', 'return'])
                self.assertEqual(root['ops'][0]['value'], {
                    'type': 'TextMethod', 'name': 'roomlabel', 'target': 1,
                    'args': [{'type': 'Slot', 'bank': bank, 'indices': axes}]})
                self.assertEqual(label['ops'][-1]['value']['bank'], 'STR')

    def test_no_program_or_unbound_target(self):
        valid = '@RoomLabel(ARG)\n#FUNCTIONS\nRETURNF STR:(ARG)\n'
        for expr, body in [('LOCALS', valid), ('RoomLabel(ARG) + ARGS', valid),
                           ('RoomLabel(RAND:4)', valid), ('RoomLabel(CFLAG:ARG:LOCAL)', valid),
                           ('RoomLabel(ARG)', ''), ('RoomLabel(ARG)', valid + valid),
                           ('RoomLabel(ARG)', '@RoomLabel(ARG)\n#FUNCTION\nRETURNF ARG\n'),
                           ('RoomLabel(ARG)', '@RoomLabel(ARGS)\n#FUNCTIONS\nRETURNF ARGS\n'),
                           ('RoomLabel(ARG)', '@RoomLabel(ARG,ARG:1=3)\n#FUNCTIONS\nRETURNF ARGS\n'),
                           ('RoomLabel(LOCAL)', '@RoomLabel(Vec)\n#FUNCTIONS\n#DIM REF Vec\nRETURNF ARGS\n')]:
            with self.subTest(expr=expr, body=body):
                result = build({'a.erb': f'@SYSTEM_TITLE\nPRINTFORMS {expr}\nRETURN\n' + body})
                self.assertTrue(unit(result).issues)

    def test_unbound_text_not_an_alias(self):
        result = build({'a.erb': '@SYSTEM_TITLE\n#DIMS Present\nPRINTFORMDW %CALLNAME:MASTER% %OtherName%\nRETURN\n'})
        self.assertTrue(unit(result).issues)
