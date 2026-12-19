import json
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.pack import _pack


class TextCommands(unittest.TestCase):
    def test_message(self):
        built = build({'a.erb': '@SYSTEM_TITLE\n$Again\nINPUT\nCHKCHARADATA RESULTS:0\n'
                       'STRFIND RESULTS:0, ":"\nSUBSTRING RESULTS:0, 0, RESULT\n'
                       'SIF RESULT < 0\nGOTO Again\nRETURN\n'})
        entry = unit(built)
        self.assertFalse(entry.issues, entry.issues)
        find, cut = [op.value for op in entry.ops if op.kind in ('store', 'string-store')]
        self.assertEqual((find.value.name, find.dest.bank), ('STRFIND', 'RESULT'))
        self.assertEqual((cut.value.name, cut.dest.bank), ('SUBSTRING', 'RESULTS'))
        self.assertEqual(cut.value.args[2], find.dest)
        built.draft('a.erb')

    def test_description(self):
        built = build({'a.erb': '@SYSTEM_TITLE\nSTRLENFORMU %CALLNAME:MASTER%\nRETURN\n'
                       '@SAVEINFO\nPUTFORM %MakeNote(0)%;tail  \nRETURN\n'
                       '@MakeNote(ARG)\n#FUNCTIONS\nRETURNF TOSTR(ARG)\n'})
        self.assertFalse(unit(built, 'SAVEINFO').issues)
        built.draft('a.erb')
        title, save, _ = json.loads(_pack(built))['units']
        self.assertEqual(title['ops'][0]['kind'], 'unicode-form-length')
        op = save['ops'][0]
        self.assertEqual(op['kind'], 'save-description')
        method, tail = op['value']['fragments']
        self.assertEqual((method['target'], method['args'], tail), (2, [0], ';tail  '))
        self.assertTrue(unit(build({'a.erb': '@SYSTEM_TITLE\nPUTFORM x\nRETURN\n'})).issues)
