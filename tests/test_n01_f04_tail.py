"""Ordered shared storage, header constants and literal default-colour lines."""
import json
import unittest

from tests.n01_proof import declared_line
from tests.test_n01_f09_arrays import build, unit
from tools.n01.pack import _pack
from tools.n01.terms import Index, SharedTextSlot, Slot


class SharedTail(unittest.TestCase):
    def compile_source(self, header, body):
        files = {'main.erb': '@SYSTEM_TITLE\n' + body + '\nRETURN\n'}
        if header:
            files['vars.erh'] = header + '\n'
        result = build(files)
        self.assertFalse(unit(result).issues)
        result.draft('main.erb')
        return result

    def test_mutable_defaults_and_global(self):
        result = self.compile_source('#DIM ColorRow = 0xD5DEDF, 0xC7F0B9, 7\n#DIM GLOBAL RoundKey',
                                     'IF roundkey\ncolorrow:(1 + LOCAL) = 42\nENDIF\nRoundKey = ColorRow:1')
        declarations = {row['name']: row for row in json.loads(_pack(result))['shared']}
        self.assertEqual(declarations['ColorRow']['initial'], [0xD5DEDF, 0xC7F0B9, 7])
        self.assertNotIn('const_values', declarations['ColorRow'])
        self.assertTrue(declarations['RoundKey']['global_save'])
        self.assertFalse(declarations['RoundKey']['save'])
        declared_line('#DIM GLOBAL RoundKey', declarations['RoundKey'], {})
        declared_line('#DIM ColorRow = 0xD5DEDF, 0xC7F0B9, 7', declarations['ColorRow'], {})
        with self.assertRaises(ValueError):
            declared_line('#DIM ColorRow = 0xD5DEDF, 0xC7F0B9, 8', declarations['ColorRow'], {})
        self.assertEqual(unit(result).ops[-2].value.dest, Slot('RoundKey', (0,)))
        other = self.compile_source(result.shared_header(), 'ColorRow:1 = RoundKey')
        self.assertEqual(other.shared_header(), result.shared_header())

    def test_header_constants(self):
        result = self.compile_source('#DEFINE Climate TIME:5\n#DIM CONST ActorLimit = 200\n#DIM CONST BitCount = 7',
                                     '#LOCALSIZE actorlimit\n#DIM CONST ReadMask = (1<<BitCount)-1,(1 << bitcount) - 1\n'
                                     'climate = ReadMask:(ARG)')
        entry = unit(result)
        self.assertEqual(entry.local_size, 200)
        self.assertEqual(entry.private[0].initial, (127, 127))
        self.assertEqual(entry.ops[0].value.dest, Slot('TIME', (5,)))
        self.assertEqual(entry.ops[0].value.value.indices, (Index(Slot('ARG', (0,))),))

    def test_character_text_column(self):
        result = self.compile_source('#DIMS CHARADATA SAVEDATA ChildLabel, 11',
                                     'PRINTFORML [%childlabel:(TALENT:22:154)%]')
        self.assertEqual(unit(result).ops[0].value.fragments[1],
                         SharedTextSlot('ChildLabel', (Index(Slot('TARGET', (0,))), Index(Slot('TALENT', (22, 154))))))

    def test_literal_marker(self):
        for art in ('"..[[o]].."', '[[UnknownToken]];raw'):
            with self.subTest(art=art):
                op = unit(self.compile_source('', 'PRINTDL ' + art)).ops[0]
                self.assertEqual((op.kind, op.value), ('default-line', art))

    def test_rejections(self):
        for line in ['#LOCALSIZE LiveSize', '#DIM CONST Bits = (1<<LiveSize)-1',
                     'LOCAL = [[UnknownToken]]', 'PRINTFORML %在%']:
            with self.subTest(line=line):
                result = build({'vars.erh': '#DIM LiveSize\n', 'main.erb': '@SYSTEM_TITLE\n' + line + '\nRETURN\n'})
                self.assertTrue(unit(result).issues)
