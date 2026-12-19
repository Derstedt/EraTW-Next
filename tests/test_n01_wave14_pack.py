import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.n01_proof import declared_line
from tools.n01.batch import Profile, Session
from tools.n01.pack import _pack


class ProcedureBorrowTests(unittest.TestCase):
    def build(self, source, header=None):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'test.erb').write_text('@SYSTEM_TITLE\n' + source, encoding='utf8')
            if header:
                (root / 'vars.erh').write_text(header, encoding='utf8')
            profile = replace(Profile.native_rules(), load_order='emuera-enumerated-v1')
            return Session().build(root, profile, native=True)

    def test_forward_matrix_and_default(self):
        build = self.build('''#DIM GID
CALL Paint(GID, "layer")
RETURN
@Paint(Handle, Caption, OffsetX = 0)
#DIM REF Handle
#DIMS Caption
#DIM OffsetX
#DIM MATRIX, 5, 5
Handle = OffsetX + 1
CALL Blend(MATRIX, Caption)
RETURN
@Blend(Colors, Shade)
#DIM REF Colors, 0, 0
#DIMS Shade
CALL CopyColors(Colors, 1)
RETURN
@CopyColors(Buffer, MID)
#DIM REF Buffer, 0, 0
#DIM MID
Buffer:LOCAL:(LOCAL:1) = Cube:MID:LOCAL:(LOCAL:1)
RETURN
''', '#DIM Cube, 22, 5, 5\n')
        self.assertFalse([issue for unit in build.files['test.erb'] for issue in unit.issues])
        root, paint, blend, copy = json.loads(_pack(build))['units']
        for call, bank in [(root['ops'][0], 'GID'), (paint['ops'][1], 'MATRIX'), (blend['ops'][0], 'Colors')]:
            self.assertEqual(call['value']['args'][0], {'type': 'BorrowedIntVector', 'bank': bank})
        self.assertNotIn('rank', paint['private'][0])
        self.assertEqual(copy['private'][0]['rank'], 2)
        self.assertEqual(paint['params'][2]['default'], 0)
        self.assertIn('REF Colors, 0, 0', build.draft('test.erb'))

    def test_reject_wrong_rank(self):
        build = self.build('#DIM Vector, 25\nCALL FillGrid(Vector)\nRETURN\n'
                           '@FillGrid(Grid)\n#DIM REF Grid, 0, 0\nGrid:0:0 = 1\nRETURN\n')
        self.assertIn('ref-argument', {i.code for i in build.files['test.erb'][0].issues})

    def test_row_and_source_proof(self):
        header = '#DIM Cube, 22, 5, 5\n'
        build = self.build('#DIM Sheet\nCube:Sheet:1:0 = 0, 256, 0, 0, 0\nRETURN\n', header)
        packet = json.loads(_pack(build))
        op = packet['units'][0]['ops'][0]
        self.assertEqual(op['kind'], 'integer-list-store')
        self.assertEqual(op['value'][0]['indices'][1:], [1, 0])
        self.assertEqual(build.shared_header(), header)
        self.assertIn('写整数列', build.draft('test.erb'))
        row, = packet['shared']
        declared_line(header.strip(), row, {})
        with self.assertRaises(ValueError):
            declared_line(header.strip(), dict(row, third=6), {})
