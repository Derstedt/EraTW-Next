"""Ordered lowering and packet contract only; no execution or save file access."""
import json
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.pack import _pack


class SharedActions(unittest.TestCase):
    def test_sorted_vectors_save_state_and_mask_arms(self):
        built = build({
            'a.erh': '#DIM _SORT_KEYS, 200\n#DIMS _SORT_LABELS, 200\n',
            'a.erb': '''@SYSTEM_TITLE
#DIM 未所持数配列, 999
#DIM 角色配列, 999
#DIM DYNAMIC ScanSlot
#DIM PickedSlot
ARRAYMSORT 未所持数配列,角色配列
arraymsort _sort_keys, _sort_labels
CHKDATA scanslot
SIF RESULT:0
CHKDATA 99
CHKDATA pickedslot
IF !RESULT
DELDATA pickedslot
ENDIF
SELECTCASE TIME:5
CASE 0,1
PRINTL plain
CASE IS & 4
PRINTL first
CASE IS & 8
PRINTL second
ENDSELECT
RESETDATA
RETURN
''',
        })
        target = unit(built)
        self.assertFalse(target.issues, target.issues)
        draft = built.draft('a.erb')
        ops = json.loads(_pack(built))['units'][0]['ops']
        # 416/1068: one pair per shape. 426/2963: two private reads and one literal.
        # 436: the original selector stays live once, not repeated in each mask arm.
        selected = {'type': 'Slot', 'bank': 'PICKEDSLOT', 'indices': [0]}
        cases = [
            ('sort-vectors', [['未所持数配列', '角色配列'], ['_SORT_KEYS', '_SORT_LABELS']], '联动排序'),
            ('check-save', [[{'type': 'Slot', 'bank': 'SCANSLOT', 'indices': [0]}], [99], [selected]], '检查存档状态'),
            ('delete-save', [[selected]], '删除编号存档'),
            ('select', [{'type': 'Slot', 'bank': 'TIME', 'indices': [5]}], 'TIME:5'),
            ('case', [[0, 1], [{'type': 'CaseTest', 'operator': '&', 'value': 4}],
                      [{'type': 'CaseTest', 'operator': '&', 'value': 8}]], 'IS & 4'),
            ('reset-data', [None], '重置游戏数据'),
        ]
        for kind, expected, spelling in cases:
            with self.subTest(kind=kind):
                self.assertEqual([op['value'] for op in ops if op['kind'] == kind], expected)
                self.assertIn(spelling, draft)

    def test_reject_wrong_operands(self):
        for line in ('ARRAYMSORT BankA:1, BankB', 'ARRAYMSORT BankB, BankA',
                     'CHKDATA "slot"', 'DELDATA 99', 'SELECTCASE LOCALS\nCASE IS & 4\nENDSELECT'):
            with self.subTest(line=line):
                source = '@SYSTEM_TITLE\n#DIM BankA, 3\n#DIMS BankB, 3\n' + line + '\nRETURN\n'
                self.assertTrue(unit(build({'a.erb': source})).issues)
