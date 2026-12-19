"""A counted REF writer must survive the canonical author round trip."""
import unittest

from tests.test_n01_f09_arrays import build
from tools.n01.compiler import PrivateRef
from tools.n01.terms import BorrowedIntVector, Counted, Index, RandomRange, Slot, Store


SOURCE = '''@SYSTEM_TITLE
#DIM Samples, 4
CALL FillRange(Samples, 4, 2, 12)
RETURN
@FillRange(OutputVec, CellCount, LowerBound, UpperBound)
#DIM REF OutputVec
#DIM CellCount
#DIM LowerBound
#DIM UpperBound
#DIM CursorPos
FOR CursorPos, 0, CellCount
OutputVec:CursorPos = RAND(LowerBound, UpperBound)
NEXT
'''


class RangeWriter(unittest.TestCase):
    def test_roundtrip(self):
        for axis in ('CursorPos', 'cursorpos'):
            with self.subTest(axis=axis):
                result = build({'a.erb': SOURCE.replace(':CursorPos', ':' + axis)})
                caller, writer = result.files['a.erb']
                self.assertFalse(caller.issues + writer.issues)
                self.assertIsInstance(caller.ops[0].value.args[0], BorrowedIntVector)
                ref = writer.private[0]
                self.assertIsInstance(ref, PrivateRef)
                self.assertEqual((ref.text, ref.rank, writer.params[0].dest), (False, 1, Slot(ref.name, (0,))))
                loop, store, close = writer.ops[:3]
                self.assertEqual((loop.kind, store.kind, close.kind), ('for', 'store', 'next'))
                cursor = Slot('CURSORPOS', (0,))
                self.assertEqual(loop.value, Counted(cursor, 0, writer.params[1].dest, 1))
                self.assertEqual(store.value, Store(Slot(ref.name, (Index(cursor),)),
                                                    RandomRange(writer.params[2].dest, writer.params[3].dest)))
                result.draft('a.erb')

    def test_reject_wrong_axis_or_bound(self):
        for before, after in [(':CursorPos', ':UndeclaredAxis'), (':CursorPos', ':CursorPos:0'),
                              ('RAND(LowerBound,', 'RAND(ARGS,')]:
            with self.subTest(after=after):
                result = build({'a.erb': SOURCE.replace(before, after)})
                self.assertTrue(result.files['a.erb'][1].issues)
