"""Original native declaration and keyword boundaries, independent of the loader."""
import unittest

from tools.n01.symbols import PackageNames, Symbols, builtin_conflicts


class IdentifierTests(unittest.TestCase):
    def test_whole_declaration_not_its_suffix_or_values(self):
        raw = ('#DIM CONST Dawn = 17\n#DIM SAVEDATA 岸・Dawn, Dawn\n'
               '#DIMS CONST 雾（MAX） = "MIN"\n#DEFINE 山·GETBIT Dawn').encode()
        package = PackageNames()
        self.assertFalse(builtin_conflicts(raw, package))
        self.assertEqual(package.declarations, {'DAWN': 1, '岸・DAWN': 1, '雾（MAX）': 1, '山·GETBIT': 1})
        symbols = Symbols(native=True)
        symbols.header('names.erh', raw)
        self.assertEqual(symbols.constant('Dawn'), 17)
        self.assertEqual(symbols.reserved, set(package.declarations))
        self.assertEqual(builtin_conflicts(b'#DIM STATIC getbit', package), {'GETBIT'})
        builtin_conflicts(b'#DIM DYNAMIC dawn', package)
        self.assertEqual(package.declarations['DAWN'], 2)
        symbols.header('joined.erh', b'{\n#DIM Store =\nDawn\n}')
        self.assertEqual(symbols.constant('Dawn'), 17)
        symbols.header('shadow.erh', b'{\n#DIM\ndawn\n}')
        self.assertIsNone(symbols.constant('Dawn'))

    def test_alias_rows_record_only_the_left_side(self):
        for lines in (['#DIM CONST Tide = 14', '#DIM CONST Wave = Tide'],
                      ['#DIM CONST Wave = Tide', '#DIM CONST Tide = 14']):
            raw = ('\ufeff; demo\r\n' + '\r\n'.join(lines)).encode()
            symbols = Symbols(native=True)
            symbols.header('vals.erh', raw, strict=True)
            self.assertEqual(symbols.constant('Tide'), 14)
            self.assertIsNone(symbols.constant('Wave'))
            self.assertEqual(symbols.alias_rows, [('Wave', 'Tide', 'vals.erh', lines.index('#DIM CONST Wave = Tide') + 2)])
            package = PackageNames()
            builtin_conflicts(raw, package)
            self.assertEqual(package.declarations, {'TIDE': 1, 'WAVE': 1})
        for bad in ('#DIM CONST Wave = Tide + 1', '#DIM CONST Wave = Tide;!; + 2',
                    '[IF_DEBUG]\n#DIM CONST Wave = Tide\n[ENDIF]', '{\n#DIM CONST Wave = Tide\n}',
                    '#DIM CONST Wave = [[Tide]]', '#DIM Wave = Tide', '#DIM CONST Wave, 1 = Tide'):
            symbols = Symbols(native=True)
            symbols.header('bad.erh', bad.encode())
            self.assertFalse(symbols.alias_rows)
            with self.assertRaises(ValueError):
                symbols.header('bad.erh', bad.encode(), strict=True)
        with self.assertRaises(ValueError):
            Symbols().header('legacy.erh', b'#DIM CONST Wave = Tide', strict=True)

    def test_native_decimal_case_symbols(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from tools.n01.batch import Profile, Session

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            header = root / 'flags.erh'
            raw = ('#DIM CONST 岸・北 = 7\n#DIM CONST 岸×南 = 9\n'
                   '#DIM CONST 海\u200b岸\u200b线 = 3\n#DIM CONST 海岸线 = 5')
            header.write_bytes(raw.encode())
            (root / 'probe.erb').write_bytes(('@Probe\nSELECTCASE ARG\nCASE 岸・北, 岸×南\nRETURN 1\n'
                                              'CASE 海\u200b岸\u200b线\nRETURN GROUPMATCH(ARG, 海岸线, 海\u200b岸\u200b线)\nENDSELECT').encode())
            session = Session()
            profile = Profile.native_rules()
            build = session.build(root, profile=profile, native=True)
            self.assertIn('取值 7, 9', build.draft('probe.erb'))
            self.assertIn('取值 3\n返回 GROUPMATCH(ARG:0, 5, 3)', build.draft('probe.erb'))
            self.assertEqual(build.symbols.constants['岸×南'], ('flags.erh', 2, 9))
            for word in ('岸', '南', '岸·北', '岸×南端'):
                self.assertIsNone(build.symbols.constant(word))
            self.assertFalse(session.build(root).files['probe.erb'][0].ops)
            self.assertEqual(session.build(root, profile=profile, native=True).reused, 0)
            header.write_bytes(raw.replace('= 9', '= 0').encode())
            changed = session.build(root, profile=profile, native=True)
            self.assertEqual(changed.reused, 0)
            self.assertIn('取值 7, 0', changed.draft('probe.erb'))
            for bad in ('岸\u200b×南 = 9', '岸 ×南 = 9', '岸+南 = 9', '岸×南 = 0x9', '岸×南 = 1p3',
                        '岸×南 = 9223372036854775808', '岸×南 = 9\n#DIM CONST 岸×南 = 9', 'ITEMPRICE = 9'):
                header.write_bytes(raw.replace('岸×南 = 9', bad).encode())
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    session.build(root, profile=profile, native=True)

    def test_native_binary_power_literal(self):
        from tools.n01.terms import Unsupported, expression

        symbols = Symbols(native=True, macro_names=set())
        self.assertEqual(expression('1p0', symbols), 1)
        self.assertEqual(expression('1P62', symbols), 1 << 62)
        with self.assertRaises(Unsupported):
            expression('1p63', symbols)
        for bad in ('1p0 + 1', '1 + 1p0', '(1p0)', '1p0:1'):
            with self.subTest(bad=bad), self.assertRaises(Unsupported):
                expression(bad, symbols)
        symbols.macro_names.add('1P1')
        with self.assertRaises(Unsupported):
            expression('1p1', symbols)

    def test_exact_csv_keys(self):
        symbols = Symbols(native=True)
        raw = '1,雾（晨）\n2,潮・岸\n3,潮·岸\n4,风+雪\n5,潮・岸\n6,\n7,海　风'.encode()
        for table in ('TALENT', 'TCVAR', 'FLAG'):
            symbols.table(f'CSV/{table}.csv', raw)
            self.assertEqual({key: d.number for (bank, key), d in symbols.names.items() if bank == table},
                             {'雾（晨）': 1, '潮·岸': 3})
        legacy = Symbols()
        legacy.table('CSV/Talent.csv', raw)
        self.assertFalse(legacy.names)
