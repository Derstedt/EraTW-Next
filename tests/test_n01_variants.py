"""Original ERB source variants at the native pack boundary."""
from codecs import BOM_UTF8
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from tools.n01.batch import Profile
from tools.n01.pack import compile_pack
from tools.n01.variants import select_methods


class MethodVariants(unittest.TestCase):
    def test_explicit_pair(self):
        left, right = 'west/garden.erb', 'east/garden.erb'
        inputs = {'start.erb': b'@SYSTEM_TITLE\nCALL West\nCALL East\nRETURN Bloom(1)'}
        for path, local, count, flower in ((left, 'West', 3, '梅'), (right, 'East', 7, '兰')):
            inputs[path] = BOM_UTF8 + (
                f'@Bloom(ARG = 1)\r\n#FUNCTION\r\nRETURNF {count}\r\n'
                f'@{local}\r\nPRINTFORML %Flower()%\r\nRETURN\r\n'
                f'@Flower\r\n#FUNCTIONS\r\nRETURNF "{flower}"').encode()
        profile = Profile.native_rules()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for path, raw in inputs.items():
                (root / path).parent.mkdir(exist_ok=True)
                (root / path).write_bytes(raw)
            with self.assertRaises(ValueError):
                compile_pack(root, profile=profile)
            for selected, other, local, count, flower in ((left, right, 'East', 3, '梅'),
                                                         (right, left, 'West', 7, '兰')):
                view = select_methods(inputs, selected)
                self.assertEqual(view[selected], inputs[selected])
                raw = inputs[other]
                start, stop = raw.index(b'@' + local.encode()), raw.index(b'@Flower')
                expected = bytes(b if i < len(BOM_UTF8) or start <= i < stop or b in (10, 13) else 32
                                 for i, b in enumerate(raw))
                self.assertEqual(view[other], expected)
                pack = json.loads(compile_pack(root, profile=profile, method_source=selected))
                sources = pack['sources']
                self.assertEqual({s['path']: s['digest'] for s in sources},
                                 {p: sha256(b).hexdigest() for p, b in inputs.items()})
                units = {u['name']: u for u in pack['units']}
                self.assertEqual(set(units), {'SYSTEM_TITLE', 'West', 'East', 'Bloom', 'Flower'})
                self.assertEqual(units[local]['header'], [4, start, start + 1 + len(local)])
                for name in ('Bloom', 'Flower'):
                    self.assertEqual(sources[units[name]['source']]['path'], selected)
                self.assertEqual(units['Bloom']['ops'][0]['value'], count)
                self.assertEqual(units['Flower']['ops'][0]['value']['text'], flower)
        for choice in ('start.erb', left.upper()):
            with self.assertRaises(ValueError):
                select_methods(inputs, choice)
        for before, after in ((b'ARG = 1', b'ARG = 2'), (b'#FUNCTIONS', b'#FUNCTION'),
                              (b'#FUNCTIONS', b''), (b'@Flower', b'@flower'),
                              (b'@Flower', b'[SKIPSTART]\n@Flower\n[SKIPEND]'),
                              (b'@Flower', b'{\n@Flower\n}')):
            with self.assertRaises(ValueError):
                select_methods({**inputs, right: inputs[right].replace(before, after)}, left)
        with self.assertRaises(ValueError):
            select_methods({**inputs, 'third.erb': b'@Flower\n#FUNCTIONS\nRETURNF ""'}, left)
