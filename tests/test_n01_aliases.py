"""One original fixture at the header scanner / constant resolver boundary."""
import unittest

from tools.n01.aliases import resolve_aliases
from tools.n01.symbols import Definition, HOST_FUNCTIONS, PackageNames, Symbols, builtin_conflicts


class ConstantAliasTests(unittest.TestCase):
    def test_one_hop_only(self):
        symbols = Symbols(native=True)
        package = PackageNames()
        header = b'#DIM CONST SeedCount = 0\n'
        symbols.header('seed.erh', header, strict=True)
        builtin_conflicts(header, package)
        symbols.alias_rows = [
            ('Sprouts', 'SeedCount', 'garden.erh', 1),
            ('Harvest', 'Sprouts', 'garden.erh', 2),
            ('RepeatCount', 'SeedCount', 'garden.erh', 3),
            ('RepeatCount', 'SeedCount', 'garden.erh', 4),
            ('Winter', 'Spring', 'garden.erh', 5),
            ('Spring', 'Winter', 'garden.erh', 6),
            ('PRINT', 'SeedCount', 'garden.erh', 7),
            ('Summer', 'seedcount', 'garden.erh', 8),
        ]
        package.declarations.update(name.upper() for name, *_ in symbols.alias_rows)
        with self.assertRaisesRegex(ValueError, r'^garden\.erh:2:'):
            resolve_aliases(symbols, package, HOST_FUNCTIONS, strict=True)
        self.assertEqual(symbols.constants, {'SeedCount': Definition('seed.erh', 1, 0)})
        resolve_aliases(symbols, package, HOST_FUNCTIONS, strict=False)
        self.assertEqual(symbols.constants, {'SeedCount': Definition('seed.erh', 1, 0),
                                             'Sprouts': Definition('garden.erh', 1, 0)})
