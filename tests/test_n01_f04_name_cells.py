"""F04: ordered NAME-family text cells keep upper-case banks."""
import unittest

from tests.test_n01_f09_arrays import build, unit


class OrderedNameCellTests(unittest.TestCase):
    def test_name_cells(self):
        rows = (
            ('NAME:0 = North;{ARG}', 'NAME'),
            ('callname:TARGET = %NAME:MASTER%', 'CALLNAME'),
            ('NICKNAME:1 = East', 'NICKNAME'),
        )
        for statement, bank in rows:
            with self.subTest(statement=statement):
                result = build({'a.erb': '@SYSTEM_TITLE\n' + statement + '\nRETURN\n'})
                target = unit(result)
                self.assertFalse(target.issues, target.issues)
                self.assertIsInstance(result.draft('a.erb'), str)
                op = target.ops[0]
                self.assertEqual(op.kind, 'text-store')
                dest = op.value.dest
                self.assertEqual((dest.bank, len(dest.indices)), (bank, 1))
                if bank == 'NAME':
                    self.assertEqual(op.value.value.fragments[0], 'North;')
        result = build({'a.erb': '@SYSTEM_TITLE\nNAME:0:0 = Bad\nRETURN\n'})
        self.assertTrue(unit(result).issues)
