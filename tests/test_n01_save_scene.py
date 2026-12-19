"""Ordered import and pack only. No host or save files are used."""
import json
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.pack import _pack
from tools.n01.terms import Slot


class SaveScene(unittest.TestCase):
    def test_shop_branches_and_live_cells(self):
        # 415:1 enters either menu from a branch. Preserve the continuation
        # and the native commands; neither menu is a direct slot operation.
        source = '''@SYSTEM_TITLE
#DIM SlotCount
#DIM PickedSlot
IF RESULT == 1
savegame
ELSEIF RESULT == 2
LOADGAME
ENDIF
LOADGLOBAL
SAVEGLOBAL
SAVENOS slotcount
PRINTFORML %gamebase_info%
LOADDATA pickedslot
LOADDATA 3
RETURN
@CountSlots()
#FUNCTION
SAVENOS
RETURNF RESULT
'''
        built = build({'menu.erb': source})
        entry, method = unit(built), unit(built, 'CountSlots')
        self.assertFalse(entry.issues, entry.issues)
        self.assertFalse(method.issues, method.issues)
        self.assertEqual([op.kind for op in entry.ops[:5]], ['if', 'save-scene', 'elseif', 'load-scene', 'end'])
        self.assertEqual(method.ops[0].value, (Slot('RESULT', (0,)),))
        draft = built.draft('menu.erb')
        wire = json.loads(_pack(built))['units'][0]['ops']
        # Counts include later occurrences in files represented by the review.
        cases = [
            (1, 1, 'save-scene', None, '打开存档画面'),
            (2, 3, 'load-scene', None, '打开读档画面'),
            (4, 5, 'load-global', None, '读取全局数据'),
            (3, 6, 'save-global', None, '保存全局数据'),
            (1, 7, 'save-count', [{'type': 'Slot', 'bank': 'SLOTCOUNT', 'indices': [0]}], '读取存档数量'),
            (1, 8, 'format', {'type': 'Format', 'fragments': [
                {'type': 'Slot', 'bank': 'GAMEBASE_INFO', 'indices': []}]}, '%GAMEBASE_INFO%'),
            (1, 10, 'load-live', [{'type': 'Slot', 'bank': 'PICKEDSLOT', 'indices': [0]}], '按编号读档'),
            (0, 11, 'load', 3, '读档 3'),
        ]
        for count, i, kind, value, spelling in cases:
            with self.subTest(kind=kind, sites=count):
                self.assertEqual((wire[i]['kind'], wire[i]['value']), (kind, value))
                self.assertIn(spelling, draft)

    def test_reject_outside_contract(self):
        for line in ('SAVEGAME 1', 'LOADGLOBAL "other"', 'SAVENOS 1',
                     'SAVENOS LOCALS', 'LOADDATA "file"', 'GAMEBASE_INFO = changed'):
            with self.subTest(line=line):
                target = unit(build({'bad.erb': '@SYSTEM_TITLE\n' + line + '\nRETURN\n'}))
                self.assertTrue(target.issues)
        for line in ('SAVEGAME', 'LOADGAME', 'LOADDATA LOCAL'):
            with self.subTest(method=line):
                source = '@SYSTEM_TITLE\nRETURN\n@BadScene()\n#FUNCTION\n' + line + '\nRETURNF 0\n'
                target = unit(build({'bad.erb': source}), 'BadScene')
                self.assertIn('unsafe-method', [issue.code for issue in target.issues])
