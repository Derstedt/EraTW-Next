import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.n01_proof import declared_line, readback, row_semantics
from tools.n01.batch import Profile, Session
from tools.n01.pack import _pack


class OrderedCallTests(unittest.TestCase):
    def build(self, body, header=None):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'test.erb').write_bytes(b'@SYSTEM_TITLE\n' + body)
            if header is not None:
                (root / 'vars.erh').write_bytes(header)
            profile = replace(Profile.native_rules(), load_order='emuera-enumerated-v1')
            return Session().build(root, profile, native=True)

    def test_static_try_preserves_missing_target_and_terms(self):
        build = self.build(b'TRYCALL Absent(TARGET)\nTRYJUMP Other\nRETURN\n')
        packet = json.loads(_pack(build))
        first, second, _ = packet['units'][0]['ops']
        self.assertEqual((first['kind'], first['exact_target'], first['value']['target']), ('trycall', 'Absent', None))
        self.assertEqual(first['value']['args'][0]['bank'], 'TARGET')
        self.assertEqual((second['kind'], second['value']['target']), ('tryjump', None))
        self.assertIn('TARGET', build.draft('test.erb'))

    def test_required_missing_target_is_still_an_error(self):
        build = self.build(b'CALL Absent(TARGET)\nRETURN\n')
        self.assertEqual(build.files['test.erb'][0].issues[0].code, 'unresolved-call')

    def test_method_in_runtime_domain_stays_registered(self):
        build = self.build(b'TRYCALLFORM Probe{LOCAL}(ARG)\nRETURN\n'
                           b'@Probe1()\n#FUNCTION\nRETURNF 0\n@Probe2(ARG)\nRETURN\n')
        units = json.loads(_pack(build))['units']
        self.assertEqual(units[0]['ops'][0]['kind'], 'try-form-args')
        self.assertEqual((units[1]['name'], units[1]['returns']), ('Probe1', 'int'))
        self.assertEqual(units[2]['name'], 'Probe2')

    def test_shared_defaults_and_proof(self):
        header = b'#DIMS Palette,3 = "sky,blue", "x\\ny"\n#DIMS CONST Tones = "a", "b"\n'
        build = self.build(b'PRINTFORML %Palette:0% %Tones:1%\nRETURN\n', header)
        rows = json.loads(_pack(build))['shared']
        self.assertEqual(rows[0]['initial_strings'], ['sky,blue', 'x\ny'])
        self.assertEqual(rows[1]['const_strings'], ['a', 'b'])
        self.assertTrue(build.symbols.readonly_integer('tones'))
        self.assertFalse(build.symbols.readonly_integer('palette'))
        self.assertEqual(self.build(b'RETURN\n', build.shared_header().encode()).shared_header(), build.shared_header())
        for line, row in zip(header.decode().splitlines(), rows, strict=True):
            declared_line(line, row, {})
            self.assertEqual(row_semantics(row), readback(build.symbols, build.symbols.shared[row['name']]))
        with self.assertRaises(ValueError):
            declared_line(header.decode().splitlines()[1], dict(rows[1], const_strings=['a', 'changed']), {})

    def test_matrix_draw_round_trip(self):
        build = self.build(b'#DIM MATRIX,5,5\n#DIM GID\n#DIM WIDTHV\nVARSET MATRIX\n'
                           b'GCREATE GID, WIDTHV, 5\nGDRAWSPRITE GID, "sprite", 0, 0, 5, 5, MATRIX:0:0\nRETURN\n')
        self.assertIn('MATRIX:0:0', build.draft('test.erb'))
        ops = json.loads(_pack(build))['units'][0]['ops']
        self.assertEqual(ops[2]['value'][6]['indices'], [0, 0])
