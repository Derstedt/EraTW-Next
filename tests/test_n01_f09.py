"""REF vector bounds must survive unrelated multidimensional text accesses."""
import unittest

from tools.n01.batch import _ref_indices
from tools.n01.terms import Builtin, Index, SharedTextSlot


class RefExtentTests(unittest.TestCase):
    def test_vector_extent_in_mixed_operands(self):
        vector = SharedTextSlot('Names', (Index(7),))
        nested = Index(Builtin('TOINT', (SharedTextSlot('Names', (9,)),)))
        for axes, expected in [((40, 80), [7]), ((nested, 80), [9, 7])]:
            with self.subTest(axes=axes):
                matrix = SharedTextSlot('Grid', axes)
                self.assertEqual(list(_ref_indices((matrix, vector))), expected)
