"""Ordered symbol boundaries, from parsed input through the native packet."""
import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.n01_proof import declared_line, source_declaration
from tools.n01.batch import Profile, Session
from tools.n01.pack import _pack
from tools.n01.symbols import Definition, Shared


class OrderedSymbolTests(unittest.TestCase):
    def build(self, body, header=''):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'a.erb').write_bytes(('@SYSTEM_TITLE\n' + body).encode())
            if header:
                (root / 's.erh').write_bytes(header.encode())
            profile = replace(Profile.native_rules(), load_order='emuera-enumerated-v1')
            return Session().build(root, profile, native=True)

    def test_live_cells(self):
        for source, bank, indices in [('lastload_Version', 'LASTLOAD_VERSION', []),
                                      ('gAmEbAsE_VERSION', 'GAMEBASE_VERSION', []),
                                      ('itemprice:result', 'ITEMPRICE', ['RESULT']),
                                      ('ITEMPRICE:(tflag:193)', 'ITEMPRICE', [{'type': 'Index', 'value': {
                                          'type': 'Slot', 'bank': 'TFLAG', 'indices': [193]}}])]:
            with self.subTest(source=source):
                b = self.build(f'LOCAL = {source}\nRETURN\n')
                self.assertFalse(b.files['a.erb'][0].issues)
                op = json.loads(_pack(b))['units'][0]['ops'][0]
                self.assertEqual(op['value']['value'], {'type': 'Slot', 'bank': bank, 'indices': indices})

    def test_scope_and_text(self):
        cases = [('window_title = %gamebase_title% MiXeD', 'WINDOW_TITLE', 'GAMEBASE_TITLE'),
                 ('#DIMS Caption\ncapTION = %drawlinestr% MiXeD', 'Caption', 'DRAWLINESTR')]
        for source, dest, read in cases:
            with self.subTest(source=source):
                b = self.build(source + '\nRETURN\n')
                self.assertFalse(b.files['a.erb'][0].issues)
                op = json.loads(_pack(b))['units'][0]['ops'][0]
                self.assertEqual(op['value']['dest']['bank'], dest)
                self.assertEqual(op['value']['value']['fragments'], [
                    {'type': 'Slot', 'bank': read, 'indices': []}, ' MiXeD'])

    def test_method_and_storage_identity(self):
        b = self.build('call Work(3)\nRETURN\n@Work(MyArg)\n#DIM myarg\n'
                       'counter:0 = MYARG\nRETURN\n', '#DIM SAVEDATA Counter, 2\n')
        self.assertFalse([i for u in b.files['a.erb'] for i in u.issues])
        title, work = json.loads(_pack(b))['units']
        self.assertEqual(title['ops'][0]['value']['target'], 1)
        store = work['ops'][0]['value']
        self.assertEqual(store['dest']['bank'], 'Counter')
        self.assertEqual(store['value'], work['params'][0]['dest'])

    def test_readonly_and_wrong_kind(self):
        for source in ['GAMEBASE_VERSION = 1', 'ITEMPRICE:0 = 1', 'LOCAL = DRAWLINESTR',
                       'WINDOW_TITLE:1 = MiXeD', 'LOCAL = ITEMPRICE:1000000',
                       '#DIMS CONST Guard = "MiXeD"\nguard = changed']:
            with self.subTest(source=source):
                self.assertTrue(self.build(source + '\nRETURN\n').files['a.erb'][0].issues)

    def test_named_axes_keep_origin(self):
        labels = Shared('Labels', 'str', 2, False, 0, 1, const_strings=('a;b', 'A+B')).wire()
        source_declaration(['{', '#DIMS CONST Labels = "a;"', '+ "b", "A+B"', '}'], labels, {}, {})
        constants = {'Width': Definition('s.erh', 1, 4)}
        row = Shared('Caption', 'str', 2, False, 0, 2, 4).wire()
        declared_line('#dims Caption, 2, width', row, constants, {})
        for line in ['#DIMS Caption, 2, 5', '#DIM Caption, 2, Width', '#DIMS caption, 2, Width']:
            with self.subTest(line=line), self.assertRaises(ValueError):
                declared_line(line, row, constants, {})
