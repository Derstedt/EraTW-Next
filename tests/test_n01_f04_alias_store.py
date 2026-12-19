"""F04: a verified character alias names one ordered TCVAR integer slot."""
import unittest

from tools.n01.symbols import PackageNames, Symbols, ordered_renames


class F04AliasStoreTests(unittest.TestCase):
    def symbols(self, rename='49,覚', character=True, ordered=True):
        sym = Symbols(native=True, engine_ordered=ordered)
        if rename:
            sym.table('CSV/_Rename.csv', rename.encode())
        if character:
            sym.table('CSV/Chara/Chara49 さとり.csv',
                      '番号,49,\n名前,古明地 覚,\n呼び名,覚,\n'.encode())
        sym.resolve_time_macros(PackageNames(), set(), strict=True)
        return sym

    def test_alias_store(self):
        line = 'TCVAR:引力点 = CFLAG:[[さとり]]:現在位置'
        cases = (
            ('mixed case', 'tCvAr:引力点 = CfLaG:[[さとり]]:現在位置',
             'tCvAr:引力点 = CfLaG:49:現在位置', self.symbols()),
            ('comment kept', line + ' ; [[さとり]] 注',
             'TCVAR:引力点 = CFLAG:49:現在位置 ; [[さとり]] 注', self.symbols()),
            ('explicit wins', line, 'TCVAR:引力点 = CFLAG:33:現在位置',
             self.symbols(rename='49,覚\n33,さとり')),
            ('alias miss', 'TCVAR:引力点 = CFLAG:[[他人]]:現在位置',
             'TCVAR:引力点 = CFLAG:[[他人]]:現在位置', self.symbols()),
            ('string untouched', 'PRINTDL "TCVAR:引力点 = CFLAG:[[さとり]]:現在位置"',
             'PRINTDL "TCVAR:引力点 = CFLAG:[[さとり]]:現在位置"', self.symbols()),
            ('no column untouched', 'TCVAR:引力点 = CFLAG:[[さとり]]',
             'TCVAR:引力点 = CFLAG:[[さとり]]', self.symbols()),
            ('text store untouched', 'TSTR:0 = "[[さとり]]"',
             'TSTR:0 = "[[さとり]]"', self.symbols()),
            ('unordered untouched', line, line, self.symbols(ordered=False)),
        )
        for label, source, expected, sym in cases:
            with self.subTest(label):
                self.assertEqual(ordered_renames(source, sym.numeric_renames), expected)


if __name__ == '__main__':
    unittest.main()
