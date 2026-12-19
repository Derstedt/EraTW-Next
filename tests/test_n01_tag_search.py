"""Ordered method-local tag storage and the debugger's one-dimensional extents."""
import json
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.pack import _pack
from tools.n01.terms import Builtin, Index, Literal, RandomIndex, SharedTextSlot, Slot, Store


class TagSearch(unittest.TestCase):
    def packet(self, source):
        result = build({'a.erb': source})
        self.assertFalse([(u.name, issue.code, issue.at.line) for u in result.files['a.erb'] for issue in u.issues])
        result.draft('a.erb')
        return result, json.loads(_pack(result))['units']

    def test_tag_methods(self):
        result, wire = self.packet('''@SYSTEM_TITLE
LOCALS = %MakeTags(1)%
LOCAL = ScoreTags(LOCALS, "A/B") * 2
RETURN
@MakeTags(CHR = -1, MINTAG = 5, MAXTAG = 9)
#FUNCTIONS
#DIM CHR
#DIM MINTAG
#DIM MAXTAG
#DIM MAXCNT
#DIM TAGNUMBER
#DIMS TASTE
#DIMS TasteTag, 100
#DIMS TASTETAG_ORI
VARSET TASTE
TASTETAG_ORI = A/B/C/D/E/F/G/H/I/J/
VARSET TasteTag
SPLIT TASTETAG_ORI, "/", TasteTag
SIF RESULT < MINTAG
THROW insufficient tags
MAXCNT = RAND(MINTAG, MAXTAG + 1)
DO
TAGNUMBER = RAND:VARSIZE("TASTETAG")
SIF TasteTag:TAGNUMBER == ""
CONTINUE
TASTE = %TASTE%%TasteTag:TAGNUMBER%/
MAXCNT--
TasteTag:TAGNUMBER =
LOOP MAXCNT != 0
SIF SUBSTRINGU(TASTE, STRLENSU(TASTE) - 1, 1) == "/"
TASTE = %SUBSTRINGU(TASTE, 0, STRLENSU(TASTE) - 1)%
RETURNF TASTE
@ScoreTags(料理味 = "", 要求味 = "")
#FUNCTION
#DIMS 料理味
#DIMS 要求味
#DIMS 料理味分割, 20
#DIMS 要求味分割, 20
#DIM SCORE
#DIM CNT
#DIM MAXCNT
VARSET SCORE
VARSET 料理味分割
VARSET 要求味分割
SPLIT 料理味, "/", 料理味分割
SPLIT 要求味, "/", 要求味分割
MAXCNT = RESULT
FOR CNT, 0, MAXCNT
FINDELEMENT 料理味分割 , 要求味分割:CNT
IF RESULT >= 0
料理味分割:RESULT =
SCORE++
ENDIF
NEXT
RETURNF SCORE
''')
        draw = RandomIndex(Builtin('VARSIZE', (Literal('TasteTag'),)))
        find = Builtin('FINDELEMENT', (SharedTextSlot('料理味分割', (0,)),
                                       SharedTextSlot('要求味分割', (Index(Slot('CNT', (0,))),))))
        for name, dest, value, bank, axis in [
                ('MakeTags', 'TAGNUMBER', draw, 'TasteTag', 'TAGNUMBER'),
                ('ScoreTags', 'RESULT', find, '料理味分割', 'RESULT')]:
            with self.subTest(method=name):
                ops = unit(result, name).ops
                writes = [i for i, op in enumerate(ops) if op.kind == 'store' and op.value == Store(Slot(dest, (0,)), value)]
                self.assertEqual(len(writes), 1)
                clear, = [op for op in ops[writes[0] + 1:] if op.kind == 'text-store' and op.value.dest.bank == bank]
                self.assertEqual(clear.value.dest.indices, (Index(Slot(axis, (0,))),))
                self.assertEqual(clear.value.value, '')
                self.assertTrue(any(op.kind == 'split-text' for op in ops[:writes[0]]))
        self.assertEqual(json.dumps(wire[1]['ops']).count('RandomIndex'), 1)
        self.assertEqual(json.dumps(wire[2]['ops']).count('FINDELEMENT'), 1)

    def test_debugger_extents(self):
        banks = ('FLAG TFLAG CFLAG BASE MAXBASE EXP ABL TALENT PALAM JUEL EX SOURCE EQUIP TEQUIP ITEM MARK '
                 'RELATION STAIN GOTJUEL NOWEX TCVAR STR CSTR TSTR TRAINNAME').split()
        body = ''.join(f'REPEAT VARSIZE("{bank}")\nLOCAL = COUNT\nREND\n' for bank in banks)
        result, _ = self.packet('@SYSTEM_TITLE\nVARSIZE TFLAG\nLOCAL:9 = RESULT\n' + body + 'RETURN\n')
        ops = unit(result).ops
        self.assertEqual(ops[0].value, Store(Slot('RESULT', (0,)), Builtin('VARSIZE', (Literal('TFLAG'),))))
        self.assertEqual(ops[1].value.value, Slot('RESULT', (0,)))
        repeats = [op.value for op in ops if op.kind == 'repeat']
        self.assertEqual(len(repeats), len(banks))
        for bank, loop in zip(banks, repeats):
            with self.subTest(bank=bank):
                self.assertEqual(loop.limit, Builtin('VARSIZE', (Literal(bank),)))

    def test_closed_queries(self):
        for line in ('VARSIZE TFLAG:1', 'VARSIZE UnknownBank', 'LOCAL = RAND:VARSIZE("MissingTag")',
                     'FINDELEMENT Tags:1, Needles:0', 'FINDELEMENT Tags, LOCAL', 'FINDELEMENT Tags, Needles:0, 1'):
            with self.subTest(line=line):
                result = build({'a.erb': '@SYSTEM_TITLE\n#DIMS Tags, 20\n#DIMS Needles, 20\n' + line + '\nRETURN\n'})
                self.assertTrue(unit(result).issues)
