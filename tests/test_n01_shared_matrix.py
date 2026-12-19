"""Ordered frame identity and fixed/live SET paths shared by 248, 422 and 430."""
import json
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.pack import _pack
from tools.n01.terms import BorrowedIntVector, Expr, Index, Method, Slot


class SharedMatrix(unittest.TestCase):
    def packet(self, source):
        result = build({'a.erb': source})
        self.assertFalse([(u.name, i.code, i.at.line) for u in result.files['a.erb'] for i in u.issues])
        return unit(result).ops, result.draft('a.erb'), json.loads(_pack(result))['units']

    def test_private_matrix_identity(self):
        ops, draft, wire = self.packet('''@SYSTEM_TITLE
#DIM target_id
#DIM DYNAMIC a_index
#DIM DYNAMIC a_id, 20
#DIM DYNAMIC a_cost, 20, 10
#DIM DYNAMIC a_max_lv, 20
#DIMS DYNAMIC a_name, 20
#DIMS DYNAMIC a_info, 20
#DIM max_stp
#DIM _COUNT, 2
#DIM t_a_info, 20
#DIM cost_stp
#DIM at_lv
#DIM a_lack_stp, 20
#DIM stp
#DIMS html
CALL sys_assi_tattoo, target_id, a_index, a_id, a_cost, a_max_lv, a_name, a_info, max_stp
FOR _COUNT, 0, a_index
cost_stp += a_cost:_COUNT:(t_a_info:_COUNT)
at_lv = t_a_info:_COUNT
a_lack_stp:_COUNT = MAX(0, (a_cost:_COUNT:(at_lv + 1) - (a_cost:_COUNT:at_lv) - stp))
html += @"<font>{a_cost:_COUNT:((t_a_info:_COUNT) + 1), 3}</font>"
NEXT
RETURN
@sys_assi_tattoo, target_id, a_index, a_id, a_cost, a_max_lv, a_name, a_info, max_stp
#DIM target_id
#DIM max_stp
#DIM REF a_index
#DIM REF a_id
#DIM REF a_cost, 0, 0
#DIM REF a_max_lv
#DIMS REF a_name
#DIMS REF a_info
a_id:a_index = 0
a_cost:a_index:1 = 20
a_cost:a_index:2 = 40
a_cost:a_index:3 = 60
a_max_lv:a_index = 3
a_name:a_index = Name
a_info:a_index = Info
a_index += 1
RETURN
''')
        matrix, = [d for d in wire[0]['private'] if d['type'] == 'PrivateMatrix']
        self.assertEqual((matrix['dynamic'], matrix['size'], matrix['second']), (True, 20, 10))
        self.assertIn('私有 DYNAMIC A_COST, 20, 10', draft)
        self.assertEqual(ops[0].value.args[3], BorrowedIntVector(matrix['name']))
        self.assertEqual(wire[0]['ops'][0]['value']['args'][3], {'type': 'BorrowedIntVector', 'bank': matrix['name']})
        param = wire[1]['params'][3]['dest']['bank']
        ref, = [d for d in wire[1]['private'] if d['name'] == param]
        self.assertEqual((ref['type'], ref['rank'], ref['text']), ('PrivateRef', 2, False))
        for col in (1, 2, 3):
            with self.subTest(column=col):
                write = wire[1]['ops'][col]['value']
                self.assertEqual((write['dest']['bank'], write['dest']['indices'][1], write['value']),
                                 (param, col, col * 20))
        row = Index(Slot('_COUNT', (0,)))
        self.assertEqual(ops[2].value.value, Slot('A_COST', (row, Index(Slot('T_A_INFO', (row,))))))

    def test_item_update_captures_one_selector(self):
        ops, draft, wire = self.packet('''@SYSTEM_TITLE
#DIM 授与個数
IF ITEM:TB_ITEM() + 授与個数 > 99
ITEM:TB_ITEM() = 99
ELSE
ITEM:TB_ITEM() += 授与個数
ENDIF
RETURN
@TB_ITEM()
#FUNCTION
FLAG:1 += 1
RETURNF FLAG:1
''')
        self.assertEqual((ops[1].kind, ops[3].kind), ('store', 'character-update'))
        self.assertEqual(ops[3].value.dest, Slot('ITEM', (Index(Method('tb_item', ())),)))
        self.assertEqual(ops[3].value.value, Slot('授与個数', (0,)))
        self.assertEqual(draft.count('tb_item()'), 3)
        store = wire[0]['ops'][3]['value']
        self.assertEqual(json.dumps(store).count('"type": "Method"'), 1)
        self.assertEqual(store['dest']['indices'][0]['value']['target'], 1)

    def test_ordered_result_list(self):
        ops, _, wire = self.packet('''@SYSTEM_TITLE
#DIM nXp
#DIM nEffective
RESULT = nXp - 21, (EXPLV:(nEffective) * 2) - 21, (EXPLV:(nEffective) * 2)
RESULT = nXp - (EXPLV:(nEffective - 1) * 2), (EXPLV:(nEffective) * 2) - (EXPLV:(nEffective - 1) * 2), (EXPLV:(nEffective) * 2)
RETURN
''')
        level = Slot('NEFFECTIVE', (0,))
        scaled = Expr('*', (Slot('EXPLV', (Index(level),)), 2))
        previous = Expr('*', (Slot('EXPLV', (Index(Expr('-', (level, 1))),)), 2))
        for i, subtrahend in enumerate((21, previous)):
            with self.subTest(line=(78, 80)[i]):
                self.assertEqual(wire[0]['ops'][i]['kind'], 'integer-list-store')
                self.assertEqual(ops[i].value, (Slot('RESULT', (0,)), (
                    Expr('-', (Slot('NXP', (0,)), subtrahend)), Expr('-', (scaled, subtrahend)), scaled)))
