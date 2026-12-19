"""F09 array normalisation, A-owned families.

One row per real v17 spelling: array-name, fill-range, fill-target,
unstable-index and array-shift. Every row is compiled in an isolated root and
checked against the ordered IR the host consumes.
"""
import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.n01.batch import Profile, Session
from tools.n01.compiler import PrivateRef, State
from tools.n01.pack import _pack
from tools.n01.terms import Expr, GetNum, Index, Literal, Method, Slot

PROFILE = replace(Profile.native_rules(), load_order='emuera-enumerated-v1')


def build(files, profile=PROFILE):
    with TemporaryDirectory() as root:
        root = Path(root)
        for name, text in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='utf-8')
        return Session().build(root, profile, native=True)


def unit(built, name='SYSTEM_TITLE'):
    for units in built.files.values():
        for candidate in units:
            if candidate.source_name == name:
                return candidate
    raise AssertionError(f'missing unit {name}')


class OrderedArrayTests(unittest.TestCase):
    def compile(self, files, name='SYSTEM_TITLE'):
        built = build(files)
        target = unit(built, name)
        blocked = [issue for issue in target.issues if issue.state is State.BLOCKED]
        self.assertFalse(blocked, blocked)
        return built, target

    def assert_blocked(self, files, code, name='SYSTEM_TITLE'):
        target = unit(build(files), name)
        self.assertTrue(target.issues, 'expected a refusal')
        self.assertIn(code, [issue.code for issue in target.issues])
        self.assertFalse(target.ops)

    # --- array-name: 4 forms / 11 sites ---------------------------------
    def test_private_array_name_forms(self):
        cases = (
            ('ERB/イベント/お出かけイベント.ERB:14', {
                'a.erh': '#DEFINE GO_OUT_MAX_NO 10\n',
                'a.erb': '@SYSTEM_TITLE\n#DIM GO_OUT_EVENT, GO_OUT_MAX_NO\n'
                         'VARSET GO_OUT_EVENT, -1\nRETURN\n',
            }, 'fill', 'GO_OUT_EVENT'),
            ('ERB/COMMON.ERB:2194', {
                'a.erb': '@SYSTEM_TITLE\n#DIMS DYNAMIC TEMP_STR, 1000\n#DIMS TARGET_STR\n'
                         'SPLIT TARGET_STR, "/", TEMP_STR\nRETURN\n',
            }, 'split-text', 'TEMP_STR'),
            ('ERB/_Dictionary.ERB:184', {
                'a.erh': '#DIM CONST _DIC_MAX = 200\n',
                'a.erb': '@SYSTEM_TITLE\n#DIMS _DIC_PAIRS,_DIC_MAX\n#DIMS _DICTIONARY\n'
                         'SPLIT _DICTIONARY, "[", _DIC_PAIRS\nRETURN\n',
            }, 'split-text', '_DIC_PAIRS'),
            ('ERB/_List.ERB:268', {
                'a.erh': '#DIM CONST _LIST_MAX = 100\n#DIMS _LIST_ELEMENT,_LIST_MAX\n',
                'a.erb': '@SYSTEM_TITLE\n#DIMS _LIST\nSPLIT _LIST, ",", _LIST_ELEMENT\nRETURN\n',
            }, 'split-text', '_LIST_ELEMENT'),
            ('ERB/MOVEMENTS/DRAW_COLOREDMAP.ERB:23', {
                'a.erb': '@SYSTEM_TITLE\n#DIMS COLOR, 50\nVARSET COLOR, "0"\nRETURN\n',
            }, 'fill', 'COLOR'),
            ('ERB/AFTERTRA.ERB:862', {
                'a.erh': '#DIM SAVEDATA SHAFFLE_ARRAY, 1000\n',
                'a.erb': '@SYSTEM_TITLE\n#DIM EVENT_DAY, 1000\n'
                         'ARRAYCOPY "SHAFFLE_ARRAY" , "EVENT_DAY"\nRETURN\n',
            }, 'copy-array', 'SHAFFLE_ARRAY'),
        )
        for label, files, kind, bank in cases:
            with self.subTest(label):
                _, target = self.compile(files)
                op = target.ops[0]
                self.assertEqual(op.kind, kind)
                if kind == 'fill':
                    self.assertEqual(op.value.bank, bank)
                elif kind == 'split-text':
                    self.assertEqual(op.value.dest, bank)
                else:
                    self.assertEqual((op.value.source, op.value.dest), (bank, 'EVENT_DAY'))

    # --- fill-range: 5 forms / 5 sites ----------------------------------
    def test_fill_range_forms(self):
        cases = (
            ('ERB/UPDATE.ERB:674', 'SYSTEM_TITLE',
             {'a.erb': '@SYSTEM_TITLE\nVARSET FLAG, 0, 300, 500\nRETURN\n'},
             Slot('FLAG', (0,)), 0, 300, 500),
            ('ERB/強くてニューゲーム.ERB:70', 'SYSTEM_TITLE',
             {'a.erb': '@SYSTEM_TITLE\nVARSET ITEM, 0, 101, 110\nRETURN\n'},
             Slot('ITEM', (0,)), 0, 101, 110),
            ('ERB/M_KOJO_K30_依頼.ERB:1246', 'SYSTEM_TITLE',
             {'a.erb': '@SYSTEM_TITLE\nVARSET RESULT, 1, 1, 23\nRETURN\n'},
             Slot('RESULT', (0,)), 1, 1, 23),
            ('ERB/SYSTEM_LAYER.ERB:77', 'LAYER',
             {'a.erb': '@SYSTEM_TITLE\n@LAYER(ARG)\n#DIMS LAYER_LOG, 50\n'
                      'VARSET LAYER_LOG, "", ARG, ARG:1\nRETURN\n'},
             Slot('LAYER_LOG', (0,)), Literal(''), Slot('ARG', (0,)), Slot('ARG', (1,))),
            ('ERB/M_KOJO_K30_イベント.ERB:245', 'SYSTEM_TITLE',
             {'a.erh': '#DIM CHARADATA SAVEDATA DIARY, 101\n',
              'a.erb': '@SYSTEM_TITLE\nVARSET DIARY:30, 0, 0, 101\nRETURN\n'},
             Slot('DIARY', (Index(Slot('TARGET', (0,))), 30)), 0, 0, 101),
        )
        for label, name, files, dest, value, start, end in cases:
            with self.subTest(label):
                _, target = self.compile(files, name)
                op = target.ops[0]
                self.assertEqual(op.kind, 'fill-row')
                self.assertEqual(op.value.dest, dest)
                self.assertEqual(op.value.value, value)
                self.assertEqual((op.value.start, op.value.end), (start, end))

    def test_fill_range_wire_shape(self):
        built, _ = self.compile({'a.erb': '@SYSTEM_TITLE\nVARSET FLAG, 0, 300, 500\nRETURN\n'})
        payload = json.loads(_pack(built))['units'][0]['ops'][0]
        self.assertEqual(payload['kind'], 'fill-row')
        self.assertEqual((payload['value']['start'], payload['value']['end']), (300, 500))

    # --- fill-target: 4 forms / 7 sites ---------------------------------
    def test_fill_target_forms(self):
        cases = (
            ('ERB/強くてニューゲーム.ERB:65', 'SYSTEM_TITLE',
             {'a.erb': '@SYSTEM_TITLE\nVARSET JUEL\nRETURN\n'},
             'fill-row', Slot('JUEL', ('TARGET', 0))),
            ('ERB/コマンド関連/集合.ERB:90', 'X',
             {'a.erb': '@SYSTEM_TITLE\n#DIM 集合, 5, 3\nCALL X(集合)\nRETURN\n'
                      '@X(集合)\n#DIM REF 集合, , \nVARSET 集合\nRETURN\n'},
             'clear-array', '集合'),
            ('ERB/MOVEMENTS/DRAW_MAP.ERB:16', 'SYSTEM_TITLE',
             {'a.erh': '#DIMS SAVEDATA COLOR, 50\n',
              'a.erb': '@SYSTEM_TITLE\nVARSET COLOR\nRETURN\n'},
             'clear-array', 'COLOR'),
            ('ERB/COMF633.ERB:28', 'SYSTEM_TITLE',
             {'a.erh': '#DIM SAVEDATA STONE_COMBI_CHARA, 5, 32\n',
              'a.erb': '@SYSTEM_TITLE\nVARSET STONE_COMBI_CHARA\nRETURN\n'},
             'clear-array', 'STONE_COMBI_CHARA'),
            ('ERB/隨時操作存檔.ERB:67', 'SYSTEM_TITLE',
             {'a.erb': '@SYSTEM_TITLE\nVARSET RESULT:0\nRETURN\n'},
             'fill', 'RESULT'),
            ('ERB/強くてニューゲーム_特典.ERB:131', 'SYSTEM_TITLE',
             {'a.erh': '#DIM SAVEDATA TalentSet, 200, 160\n',
              'a.erb': '@SYSTEM_TITLE\n#DIM C_ID\nVARSET TalentSet:C_ID:0, 0\nRETURN\n'},
             'clear-array', 'TalentSet'),
        )
        for label, name, files, kind, dest in cases:
            with self.subTest(label):
                _, target = self.compile(files, name)
                op = target.ops[0]
                self.assertEqual(op.kind, kind)
                if kind == 'fill':
                    self.assertEqual(op.value.bank, dest)
                elif kind == 'fill-row':
                    self.assertEqual(op.value.dest, dest)
                else:
                    self.assertEqual(op.value, dest)

    def test_reference_identity_keeps_declared_spelling(self):
        _, target = self.compile({
            'a.erb': '@SYSTEM_TITLE\n#DIM SHUUGOU, 5, 3\nCALL X(SHUUGOU)\nRETURN\n'
                     '@X(SHUUGOU)\n#DIM REF SHUUGOU, , \nVARSET shuugou\nRETURN\n'}, name='X')
        op = target.ops[0]
        self.assertEqual((op.kind, op.value), ('clear-array', 'SHUUGOU'))
        ref, = [item for item in target.private if getattr(item, 'name', None) == 'SHUUGOU']
        self.assertIsInstance(ref, PrivateRef)
        self.assertEqual(ref.rank, 2)

    # --- unstable-index: 6 forms / 8 sites ------------------------------
    def test_plain_set_keeps_one_live_axis(self):
        cases = (
            ('ERB/MOBGIRL_NEWPLAN.ERB:229',
             {'a.erb': '@SYSTEM_TITLE\n#DIM YOGORE, 10\nYOGORE:(FIND_ID()) = 1\nRETURN\n'
                      '@FIND_ID()\n#FUNCTION\nRETURNF 1\n'},
             'YOGORE', Method),
            ('ERB/MOBGIRL_GENERATOR.ERB:209',
             {'CSV/Talent.csv': '2,性別,\n',
              'a.erb': '@SYSTEM_TITLE\n#DIM RATE, 10\nRATE:(GETNUM(TALENT, "性別")) = 1000\nRETURN\n'},
             'RATE', GetNum),
            ('ERB/COMF626.ERB:33',
             {'a.erb': '@SYSTEM_TITLE\n#DIM 重複防止, 10\n'
                      '重複防止:(FIND_MAP(CFLAG:MASTER:0)) = 1\nRETURN\n'
                      '@FIND_MAP(ARG)\n#FUNCTION\nRETURNF ARG\n'},
             '重複防止', Method),
            ('ERB/M_KOJO_K70.ERB:271',
             {'a.erb': '@SYSTEM_TITLE\n#DIM GUEST, 10\n'
                      'TCVAR:70:(GUEST_COLUMN(GUEST:1)) = 1\nRETURN\n'
                      '@GUEST_COLUMN(ARG)\n#FUNCTION\nRETURNF ARG\n'},
             'TCVAR', Method),
        )
        for label, files, bank, term in cases:
            with self.subTest(label):
                built, target = self.compile(files)
                op = target.ops[0]
                self.assertEqual(op.kind, 'store')
                dest = op.value.dest
                self.assertEqual(dest.bank, bank)
                live = [index for index in dest.indices
                        if isinstance(index, Index) and isinstance(index.value, term)]
                self.assertEqual(len(live), 1, dest.indices)
                payload = json.loads(_pack(built))['units'][0]['ops'][0]['value']['dest']
                self.assertIn('Index', json.dumps(payload['indices']))
                self.assertEqual(json.dumps(payload).count(f'"type": "{term.__name__}"'), 1)

    def test_ordered_saved_vector_and_shift_wire(self):
        built, target = self.compile({
            'a.erh': '#DIM SAVEDATA Ledger, 20\n#DIMS Tags, 20\n#DIM Cursor\n',
            'a.erb': '@SYSTEM_TITLE\nledger:(NextCell()) = LOCAL\n'
                     'arrayshift TAGS, 1, LOCALS, cursor-1\nRETURN\n'
                     '@NextCell()\n#FUNCTION\nCursor += 1\nRETURNF Cursor\n'})
        packet = json.loads(_pack(built))
        store, shift = packet['units'][0]['ops'][:2]
        self.assertEqual((store['kind'], store['value']['dest']['bank']), ('store', 'Ledger'))
        axis, = store['value']['dest']['indices']
        self.assertEqual((axis['type'], axis['value']['type']), ('Index', 'Method'))
        self.assertEqual(packet['units'][axis['value']['target']]['name'], 'NextCell')
        self.assertEqual(json.dumps(store).count('"type": "Method"'), 1)
        self.assertTrue(built.symbols.shared['Ledger'].save)
        self.assertEqual(shift['kind'], 'array-shift')
        self.assertEqual([part['bank'] for part in (shift['value'][0], shift['value'][2])], ['Tags', 'LOCALS'])
        self.assertEqual(target.ops[1].value[3], Expr('-', (Slot('Cursor', (0,)), 1)))

    def test_compound_axis_stays_closed(self):
        self.assert_blocked({
            'a.erb': '@SYSTEM_TITLE\nITEM:(FIND_CROP(ARG)) += LOCAL\nRETURN\n'
                     '@FIND_CROP(ARG)\n#FUNCTION\nRETURNF ARG\n',
        }, 'unstable-index')

    # --- array-shift: 3 forms / 3 sites ---------------------------------
    def test_ordered_array_shift_keeps_start(self):
        cases = (
            ('ERB/魔改内容/SUPPORT.ERB:112', {
                'a.erb': '@SYSTEM_TITLE\n#DIM LIST_OF_CHARA_WITH_KOJO, 100\n'
                         'ARRAYSHIFT LIST_OF_CHARA_WITH_KOJO, -1, 0, LOCAL\nRETURN\n',
            }, 'LIST_OF_CHARA_WITH_KOJO', -1, 0, Slot('LOCAL', (0,))),
            ('ERB/SYSTEM_TAGSPLIT.ERB:130', {
                'a.erb': '@SYSTEM_TITLE\n#DIMS TAGSPLIT_TAGBLOCS, 100\n#DIMS TAGSPLIT_STR, 100\n'
                         '#DIM TAGSPLIT_TAGNUM\n'
                         'ARRAYSHIFT TAGSPLIT_TAGBLOCS, 1, TAGSPLIT_STR, TAGSPLIT_TAGNUM-1\nRETURN\n',
            }, 'TAGSPLIT_TAGBLOCS', 1, Slot('TAGSPLIT_STR', (0,)),
                Expr('-', (Slot('TAGSPLIT_TAGNUM', (0,)), 1))),
            ('ERB/SYSTEM_TAGSPLIT.ERB:344', {
                'a.erb': '@SYSTEM_TITLE\n#DIMS TAGSPLIT_TAGBLOCS, 100\n'
                         'ARRAYSHIFT TAGSPLIT_TAGBLOCS, 1, "x", 0\nRETURN\n',
            }, 'TAGSPLIT_TAGBLOCS', 1, Literal('x'), 0),
        )
        for label, files, bank, shift, fill, start in cases:
            with self.subTest(label):
                _, target = self.compile(files)
                op = target.ops[0]
                self.assertEqual(op.kind, 'array-shift')
                self.assertEqual(len(op.value), 4)
                dest, actual_shift, actual_fill, actual_start = op.value
                self.assertEqual(dest, Slot(bank, (0,)))
                self.assertEqual(actual_shift, shift)
                self.assertEqual(actual_fill, fill)
                self.assertEqual(actual_start, start)

    def test_legacy_three_argument_shift_survives(self):
        _, target = self.compile({'a.erb': '@SYSTEM_TITLE\n#DIM LIST_A, 100\n'
                                           'ARRAYSHIFT LIST_A, 1, 0\nRETURN\n'})
        op = target.ops[0]
        self.assertEqual(op.kind, 'array-shift')
        self.assertEqual(op.value, (Slot('LIST_A', (0,)), 1, 0))

    def test_shift_arity_and_reference_stay_closed(self):
        self.assert_blocked({'a.erb': '@SYSTEM_TITLE\n#DIM LIST_A, 100\n'
                                      'ARRAYSHIFT LIST_A, 1, 0, 2, 3\nRETURN\n'}, 'array-shift')
        self.assert_blocked({'a.erb': '@SYSTEM_TITLE\n@X(REFSRC)\n#DIM REF REFSRC\n'
                                      'ARRAYSHIFT REFSRC, 1, 0, 2\nRETURN\n'}, 'array-shift', name='X')

    # --- declaration normalisation --------------------------------------
    def test_empty_reference_dimensions_are_rank_two(self):
        _, target = self.compile({
            'a.erb': '@SYSTEM_TITLE\n#DIM 集合, 5, 3\nCALL X(集合)\nRETURN\n'
                     '@X(集合)\n#DIM REF 集合, , \nVARSET 集合\nRETURN\n'}, name='X')
        ref, = [item for item in target.private if getattr(item, 'name', None) == '集合']
        self.assertIsInstance(ref, PrivateRef)
        self.assertEqual(ref.rank, 2)
        self.assertEqual(target.ops[0].kind, 'clear-array')

    def test_reference_size_declaration_stays_closed(self):
        built = build({'a.erb': '@SYSTEM_TITLE\n@X(R)\n#DIM REF R, 5\nVARSET R\nRETURN\n'})
        self.assertTrue(unit(built, 'X').issues)

    # --- adjacent shapes keep their historic gates ----------------------
    def test_descending_and_empty_ranges_stay_closed(self):
        for body in ('VARSET FLAG, 1, 17, 0', 'VARSET FLAG, 1, 3, 3', 'VARSET TFLAG, ARG, 0, 1'):
            with self.subTest(body):
                self.assert_blocked({'a.erb': '@SYSTEM_TITLE\n' + body + '\nRETURN\n'},
                                    'fill-range')

    def test_matrix_default_only(self):
        self.assert_blocked({
            'a.erh': '#DIM SAVEDATA TalentSet, 200, 160\n',
            'a.erb': '@SYSTEM_TITLE\n#DIM C_ID\nVARSET TalentSet:C_ID:0, 5\nRETURN\n',
        }, 'fill-target')

    def test_unordered_profile_keeps_three_argument_shift(self):
        target = unit(build({'a.erb': '@SYSTEM_TITLE\n#DIM LIST_A, 100\n'
                                      'ARRAYSHIFT LIST_A, 1, 0, 2\nRETURN\n'},
                            Profile.native_rules()))
        self.assertIn('array-shift', [issue.code for issue in target.issues])


if __name__ == '__main__':
    unittest.main()
