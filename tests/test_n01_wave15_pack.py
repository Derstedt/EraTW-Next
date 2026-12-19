import json
import unittest

from tests import test_n01_wave14_pack as borrowing
from tools.n01.pack import _pack


class DynamicReferenceTests(unittest.TestCase):
    build = borrowing.ProcedureBorrowTests.build

    def test_force_wait_roundtrip(self):
        build = self.build('FORCEWAIT\nRETURN\n')
        self.assertIn('强制等候', build.draft('test.erb'))
        self.assertEqual(json.loads(_pack(build))['units'][0]['ops'][0]['kind'], 'force-wait')

    def test_character_maximum_keeps_live_range(self):
        build = self.build('LOCAL:1 = MAXCARRAY(CFLAG:LOCAL:3, 1, CHARANUM)\nRETURN\n')
        first = json.loads(_pack(build))['units'][0]['ops'][0]['value']['value']
        self.assertEqual(first['name'], 'MAXCARRAY')
        self.assertEqual(first['args'][0]['indices'], ['LOCAL', 3])
        self.assertEqual(first['args'][2]['bank'], 'CHARANUM')

    def test_dynamic_defaults_and_live_reference_length(self):
        build = self.build('''#DIMS choices, 100
CALL Ask(choices)
CALL Ask(choices, 100, "finish")
RETURN
@Ask(refChoices, cancelNo=-1, cancelText="stop")
#DIMS REF refChoices, 0
#DIM DYNAMIC cancelNo
#DIMS DYNAMIC cancelText
LOCAL = VARSIZE("refChoices")
RETURN cancelNo
''')
        self.assertFalse([i for u in build.files['test.erb'] for i in u.issues])
        root, ask = json.loads(_pack(build))['units']
        for op in root['ops'][:2]:
            self.assertEqual(op['value']['args'][0], {'type': 'BorrowedTextVector', 'bank': 'choices'})
        self.assertEqual(ask['params'][1]['default'], -1)
        self.assertTrue(all(d['dynamic'] for d in ask['private'][1:]))
        self.assertIn('VARSIZE("refChoices")', build.draft('test.erb'))
