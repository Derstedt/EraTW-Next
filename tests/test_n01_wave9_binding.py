"""Wave-9 binding checks for ordered locals, symbols and format graphs."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.n01.batch import Profile, Session
from tools.n01.compiler import Op
from tools.n01.symbols import Symbols


class Wave9BindingTests(unittest.TestCase):
    def make_root(self, files):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        for name, data in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data.encode('utf-8') if isinstance(data, str) else data)
        return root

    def active_build(self, files):
        root = self.make_root(files)
        profile = replace(Profile.native_rules(), load_order='emuera-sorted-v1')
        return Session().build(root, profile, native=True)

    def test_engine_ordered_flag_and_local_draft_words(self):
        self.assertFalse(Symbols().engine_ordered)
        build = self.active_build({
            'a.erb': '@SYSTEM_TITLE\nWAIT\n@Work\nRETURN\n',
        })
        self.assertTrue(build.symbols.engine_ordered)
        unit = [u for u in build.files['a.erb'] if u.name == 'work'][0]
        at = unit.ops[0].at
        changed = replace(unit, ops=(
            Op('local-point', 'TargetName', at),
            Op('local-edge', 'TargetName', at),
            *unit.ops,
        ))
        with self.assertRaisesRegex(ValueError, 'cannot round-trip draft'):
            replace(build, files={**build.files, 'a.erb': (changed,)}).draft('a.erb')
        point, edge, *tail = changed.ops
        waiting = replace(unit, ops=(point, Op('wait', None, at), edge, *tail))
        draft = replace(build, files={**build.files, 'a.erb': (waiting,)}).draft('a.erb')
        self.assertIn('原生定点 TargetName', draft)
        self.assertIn('原生转往 TargetName', draft)
        old_root = self.make_root({'a.erb': '@SYSTEM_TITLE\nWAIT\n'})
        old = Session().build(old_root, Profile.native_rules(), native=True)
        self.assertFalse(old.symbols.engine_ordered)

    def test_fullwidth_punctuation_constant(self):
        build = self.active_build({
            'dims.erh': '#DIM CONST 乐谱入手方法：随机（角色無し） = 1010\n',
            'a.erb': ('@SYSTEM_TITLE\nWAIT\n@Work\n'
                      'IF 1010 == 乐谱入手方法：随机（角色無し）\n'
                      'PRINTL ok\nENDIF\nRETURN\n'),
        })
        unit = [u for u in build.files['a.erb'] if u.name == 'work'][0]
        self.assertFalse(unit.issues)

    def test_two_dimensional_shared_declarations(self):
        build = self.active_build({
            'dims.erh': ('#DIM SAVEDATA MEETTIME, 3, 200\n'
                         '#DIMS 路人子店員画像文字列, 40, 6\n'),
            'a.erb': ('@SYSTEM_TITLE\nWAIT\n@Work\n'
                      'LOCAL = MEETTIME:0:1\n'
                      'LOCALS = %路人子店員画像文字列:1:2%\n'
                      'RETURN\n'),
        })
        unit = [u for u in build.files['a.erb'] if u.name == 'work'][0]
        self.assertFalse(unit.issues)

    def test_saved_variable_and_procedure_do_not_share_a_namespace(self):
        import json
        from tests.n01_proof import declared_line
        from tools.n01.pack import _pack
        build = self.active_build({
            'dims.erh': '#DIM CHARADATA SAVEDATA trait_store, 3\n#DIM SAVEDATA Scores, 4, 6\n',
            'main.erb': '@SYSTEM_TITLE\nCALL TRAIT_STORE\nRETURN\n@TRAIT_STORE\nLOCAL = trait_store:TARGET:0\nRETURN\n',
        })
        packet = json.loads(_pack(build))
        self.assertEqual([(v['name'], v['save']) for v in packet['shared']],
                         [('trait_store', True), ('Scores', True)])
        self.assertEqual(packet['units'][0]['ops'][0]['value']['target'], 1)
        matrix = packet['shared'][1]
        declared_line('#DIM SAVEDATA Scores, 4, 6', matrix, {})
        with self.assertRaises(ValueError):
            declared_line('#DIM Scores, 4, 6', matrix, {})

    def test_format_method_side_effect_graph(self):
        build = self.active_build({
            'a.erb': ('@SYSTEM_TITLE\nWAIT\n@Caller\n'
                      'PRINTFORM %Gem(1, 2), 8, LEFT%\nRETURN\n'
                      '@Gem(ARG, CHARA)\n#FUNCTIONS\n#DIM CHARA\n'
                      'CALLF FlagSet(CHARA)\nRETURNF "ok"\n'
                      '@FlagSet(C_ID)\n#FUNCTION\n#DIM C_ID\n'
                      'CFLAG:C_ID:1 = 1\n'),
        })
        unit = [u for u in build.files['a.erb'] if u.name == 'caller'][0]
        self.assertFalse(unit.issues)


if __name__ == '__main__':
    unittest.main()
