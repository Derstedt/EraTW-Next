"""Shared native actions keep live operands; never access a save file."""
import json
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.pack import _pack


class CoreFollow(unittest.TestCase):
    def test_native(self):
        body = ('@SYSTEM_TITLE\n#DIM ActorId\nSWAPCHARA ActorId, NO:ActorId\n'
                'LOCAL = MAX(LOCAL, CSVTALENT(ActorId, 47))\nSAVETEXT SAVESTR:1, (1700+RESULT)\n'
                'SETCOLORBYNAME yellow\nCHKCHARADATA RESULTS:0\nRETURN\n')
        built = build({'a.erb': body})
        self.assertFalse(unit(built).issues, unit(built).issues)
        built.draft('a.erb')
        ops = json.loads(_pack(built))['units'][0]['ops']
        self.assertEqual([o['kind'] for o in ops], ['swap-characters', 'store', 'save-text-index',
                                                   'foreground', 'check-character', 'return'])
        self.assertEqual(ops[0]['value'][1]['bank'], 'NO')
        self.assertEqual(ops[1]['value']['value']['args'][1]['args'][0]['bank'], 'ACTORID')
        self.assertEqual(ops[2]['value'][1]['args'][1]['bank'], 'RESULT')
        self.assertEqual(ops[3]['value'], 0xFFFF00)
        self.assertEqual(ops[4]['value'][0]['bank'], 'RESULTS')

    def test_following_colors(self):
        for name, rgb in [('Red', 0xFF0000), ('PINK', 0xFFC0CB), ('gold', 0xFFD700)]:
            with self.subTest(name=name):
                built = build({'a.erb': f'@SYSTEM_TITLE\nSETCOLORBYNAME {name}\nRETURN\n'})
                self.assertEqual(unit(built).ops[0].value, rgb)

    def test_boundaries(self):
        for line in ('SAVETEXT "x", "../file"', 'CHKCHARADATA "../x"', 'SWAPCHARA 1, ARGS',
                     'SETCOLORBYNAME UnknownColor'):
            with self.subTest(line=line):
                self.assertTrue(unit(build({'a.erb': '@SYSTEM_TITLE\n' + line + '\nRETURN\n'})).issues)
