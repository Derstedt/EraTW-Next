"""Required live CALLFORM must survive draft and pack, including a runtime miss."""
import json
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.pack import _pack


class TailCalls(unittest.TestCase):
    def packet(self, source, headers=''):
        files = {'a.erb': '@SYSTEM_TITLE\nRETURN\n' + source}
        if headers:
            files['defs.erh'] = headers
        result = build(files)
        self.assertFalse([(u.name, i.at.line, i.code) for u in result.files['a.erb'] for i in u.issues])
        draft = result.draft('a.erb')
        return draft, json.loads(_pack(result))['units']

    def test_page_parameters(self):
        for ident in (38, 49):
            with self.subTest(ident=ident):
                prefix = f'DIARY_K{ident}_'
                _, units = self.packet('@Show(PAGENUM, MODE, PAGECOUNT)\n#DIM PAGENUM\n#DIMS MODE\n#DIM PAGECOUNT\n'
                                       f'CALLFORM {prefix}{{PAGENUM}}\nRETURN\n@{prefix}01\nRETURN\n')
                call = units[1]['ops'][0]
                self.assertEqual(call['kind'], 'call-form')
                self.assertEqual(call['value']['fragments'],
                                 [prefix, {'type': 'Slot', 'bank': 'PAGENUM', 'indices': [0]}])

    def test_map_lookup_and_real_writer(self):
        for writer in (False, True):
            with self.subTest(writer=writer):
                labels = ('@map_spotname_1(Rows)\n#DIMS REF Rows\nRows:1 = one\nRETURN\n' if writer else '')
                draft, units = self.packet('@PRINT_SPOT\n#DIMS SPOTNAME, 100\nVARSET SPOTNAME\n'
                                           'CALLFORM MAP_SPOTNAME_{MAIN_MAP}(SPOTNAME)\n'
                                           'FOR LOCAL, 0, VARSIZE("SPOTNAME")\nPRINTS SPOTNAME:LOCAL\nNEXT\nRETURN\n'
                                           + labels, '#DIM SAVEDATA MAIN_MAP\n')
                self.assertIn('(SPOTNAME)', draft)
                call, = [op for op in units[1]['ops'] if op['kind'] == 'call-form-args']
                value = call['value']
                self.assertEqual(value['form']['fragments'][1]['bank'], 'MAIN_MAP')
                self.assertEqual(value['args'][0]['bank'], 'SPOTNAME')
                if writer:
                    self.assertEqual((value['targets'], value['args'][0]['type']), ([2], 'BorrowedTextVector'))
                else:
                    self.assertNotIn('targets', value)
                    self.assertEqual(value['args'][0]['indices'], [0])

    def test_indexed_callback_without_literal_domain(self):
        _, units = self.packet('''@LIST_FOREACH(_LIST, _FUNCNAME)
#DIMS _LIST
#DIMS _FUNCNAME
#DIM _KEYCOUNT
#DIM _CNT
#DIMS _LIST_ELEMENT_P,100
SPLIT _LIST, ",", _LIST_ELEMENT_P
_KEYCOUNT = RESULT-1
FOR _CNT,0,_KEYCOUNT
CALLFORM %_FUNCNAME%, _LIST_ELEMENT_P:_CNT
NEXT
RETURN
@Sink(ARGS)
RETURN 1
@sINK(ARGS)
RETURN 2
''')
        call, = [op for op in units[1]['ops'] if op['kind'] == 'call-form-args']
        value = call['value']
        self.assertEqual(value['lookup'], 'indexed-text')
        self.assertNotIn('targets', value)
        self.assertEqual(value['form']['fragments'][0]['bank'], '_FUNCNAME')
        self.assertEqual(value['args'][0]['indices'], [{'type': 'Index', 'value':
                         {'type': 'Slot', 'bank': '_CNT', 'indices': [0]}}])
        self.assertEqual([u['name'] for u in units[2:]], ['Sink', 'sINK'])

    def test_no_unscoped_fallback(self):
        for stmt in ('CALLFORM Absent_{PageNo}', 'CALLFORM %CallbackName%, ARGS'):
            with self.subTest(stmt=stmt):
                result = build({'a.erb': '@SYSTEM_TITLE\nRETURN\n@Visit(CallbackName)\n#DIMS CallbackName\n'
                                         '#DIM PageNo\n' + stmt + '\nRETURN\n'})
                self.assertTrue(unit(result, 'Visit').issues)
