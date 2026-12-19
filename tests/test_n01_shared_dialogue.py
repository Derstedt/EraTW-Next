"""Ordered dialogue import: live data, not a precomputed caption or a new opcode."""
import json
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.pack import _pack
from tools.n01.terms import Builtin, Index, SharedTextSlot, Slot, TextMethod


class SharedDialogue(unittest.TestCase):
    def test_shared_dialogue(self):
        # One occurrence per root in calls-timed. Keep the control spellings in
        # the same file so draft re-import also checks unit-local resolution.
        source = r'''@SYSTEM_TITLE
#DIM 主体
PRINTFORMDW A%\@ 主体 == 2 ? B # %CALLNAME:主体% \@%C%RowLabel(findelement(markrows:主体:0, 1, 0), 主体)%D
CSTR:70:1 = %Stamp(ARG)%、在%cflag:70:SavedDay%:%CALLNAME:MASTER%
CSTR:70:2 = %Stamp(ARG)%、%在%Place()%:%CALLNAME:MASTER%
PRINTFORML %CFLAG:70:300%
CALL Deliver("Blue")
RETURN
@Deliver(贈り物)
#DIMS 贈り物
PRINTFORMDW %CALLNAME:MASTER%:%礼物%!
PRINTFORMDW %CALLNAME:MASTER%:%贈り物%!
RETURN
@Original(贈り物)
#DIMS 贈り物
#DIMS 礼物
PRINTFORMDW %礼物%
RETURN
@RowLabel(ARG, ARG:1)
#FUNCTIONS
RETURNF TOSTR(ARG)
@Stamp(ARG)
#FUNCTIONS
RETURNF "stamp"
@Place()
#FUNCTIONS
RETURNF "here"
'''
        built = build({'dialogue.erb': source, 'rows.erh': '#DIM CHARADATA SAVEDATA MarkRows, 35\n',
                       'CSV/CFLAG.csv': '300,SavedDay\n'})
        entry, delivery, original = (unit(built, n) for n in ('SYSTEM_TITLE', 'Deliver', 'Original'))
        for target in (entry, delivery, original):
            self.assertFalse(target.issues, target.issues)
        actor = Slot('主体', (0,))
        row = Slot('MarkRows', (Index(actor), 0))
        lookup = Builtin('FINDELEMENT', (row, 1, 0))
        master = Slot('CALLNAME', ('MASTER',))
        stamp = TextMethod('stamp', (Slot('ARG', (0,)),))
        day = Slot('CFLAG', (70, 300))
        cases = [
            ('1949:19', entry.ops[0].value.fragments[-2], TextMethod('rowlabel', (lookup, actor))),
            ('2620:34', entry.ops[1].value.value.fragments, (stamp, '、在', day, ':', master)),
            ('2621:24', entry.ops[2].value.value.fragments, (stamp, '、在', TextMethod('place', ()), ':', master)),
            ('2620:121', delivery.ops[0].value.fragments, (master, ':', SharedTextSlot('贈り物', (0,)), '!')),
        ]
        for root, observed, expected in cases:
            with self.subTest(root=root):
                self.assertEqual(observed, expected)
        self.assertEqual(entry.ops[0].kind, 'default-pause-line')
        self.assertEqual(entry.ops[3].value.fragments, (day,))
        self.assertEqual(delivery.ops[0].value, delivery.ops[1].value)
        self.assertEqual(original.ops[0].value.fragments, (SharedTextSlot('礼物', (0,)),))
        draft = built.draft('dialogue.erb')
        self.assertIn('{CFLAG:70:300}', draft)
        self.assertNotIn('%在%', draft)
        wire = json.loads(_pack(built))['units'][0]['ops'][0]['value']['fragments'][-2]
        self.assertEqual(wire['type'], 'TextMethod')
        self.assertEqual(wire['args'][0]['name'], 'FINDELEMENT')
        self.assertEqual(wire['args'][0]['args'][0]['indices'], [{'type': 'Index', 'value': wire['args'][1]}, 0])

    def test_missing_evidence(self):
        for line in ('PRINTFORML %在%', 'PRINTFORMDW %礼物%', 'CSTR:70:2 = %在%UnknownCall()%',
                     'RESULT = FINDELEMENT(MarkRows:主体:1, 1, 0)',
                     'RESULT = FINDELEMENT(Grid:主体:0, 1, 0)'):
            with self.subTest(line=line):
                built = build({'rows.erh': '#DIM CHARADATA SAVEDATA MarkRows, 35\n#DIM Grid, 3, 35\n',
                               'dialogue.erb': '@SYSTEM_TITLE\n#DIM 主体\n#DIMS 贈り物\n' + line + '\nRETURN\n'})
                self.assertTrue(unit(built).issues)
