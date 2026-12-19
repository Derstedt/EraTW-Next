"""F10: ordered integer list stores."""
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.terms import Expr, Slot


class OrderedIntegerListTests(unittest.TestCase):
    ROWS = (
        ('toint pair', 'LOCAL:1 = TOINT(LOCALS:1), TOINT(LOCALS:2)', 'LOCAL', (1,), 2),
        ('arithmetic pair', 'RESULT = LOCAL - 6, LOCAL:1 - 6', 'RESULT', (0,), 2),
    )

    def test_integer_lists(self):
        for label, source, bank, indices, count in self.ROWS:
            with self.subTest(label=label):
                result = build({'a.erb': '@SYSTEM_TITLE\n' + source + '\nRETURN\n'})
                target = unit(result)
                self.assertFalse(target.issues, target.issues)
                stores = [op for op in target.ops if op.kind == 'integer-list-store']
                self.assertEqual(len(stores), 1, [op.kind for op in target.ops])
                dest, values = stores[0].value
                self.assertEqual((dest.bank, dest.indices), (bank, indices))
                self.assertEqual(len(values), count)
                for offset, value in enumerate(values):
                    if bank == 'LOCAL':
                        self.assertEqual(value.name, 'TOINT')
                        argument, = value.args
                        self.assertEqual((argument.bank, argument.indices), ('LOCALS', (offset + 1,)))
                    else:
                        self.assertIsInstance(value, Expr)
                        self.assertEqual(value.op, '-')
                        self.assertEqual(value.args, (Slot('LOCAL', (offset,)), 6))

        with self.subTest(label='past end of private array'):
            result = build({'a.erb': '@SYSTEM_TITLE\n#DIM RoomCells,2\nRoomCells:1 = 1, 2\nRETURN\n'})
            self.assertTrue(unit(result).issues)
