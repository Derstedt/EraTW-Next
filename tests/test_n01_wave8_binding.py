"""Wave-8 binding checks for ordered dynamic dispatch and native forms."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.n01.batch import Profile, Session
from tools.n01.terms import Index, Slot


class Wave8BindingTests(unittest.TestCase):
    def make_root(self, files):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        for name, data in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data.encode('utf-8') if isinstance(data, str) else data)
        return root

    def build(self, files):
        root = self.make_root(files)
        profile = replace(Profile.native_rules(), load_order='emuera-sorted-v1')
        return Session().build(root, profile, native=True)

    def test_item_result_binding(self):
        build = self.build({
            'a.erb': ('@SYSTEM_TITLE\nWAIT\n@Work\n$LOOP\nITEM:RESULT --\n'
                      'SIF ARG\nGOTO DONE\nSIF COUNT\nGOTO LOOP\n$DONE\nRETURN\n'),
        })
        unit = [u for u in build.files['a.erb'] if u.name == 'work'][0]
        self.assertFalse(unit.issues)
        self.assertTrue(unit.ops)
        store = next(op.value for op in unit.ops if op.kind == 'store')
        self.assertEqual(store.dest, Slot('ITEM', (Index(Slot('RESULT', (0,))),)))

    def test_com_and_com_able_live_shared_axis(self):
        build = self.build({
            'dims.erh': '#DIM SAVEDATA SHAFFLE_ARRAY, 1000\n',
            'a.erb': ('@SYSTEM_TITLE\nWAIT\n@Probe\n#DIM CHECK = 0, 60, 61\n'
                      'LOCAL = 1\nCALLFORM COM{LOCAL}\n'
                      'FOR COUNT, 0, 3\n'
                      '  CALLFORM COM_ABLE{CHECK:(SHAFFLE_ARRAY:COUNT)}\nNEXT\n'
                      'RETURN\n'),
            'b.erb': ('@COM1\nRETURN 0\n@COM_ABLE0\nRETURN 0\n'
                      '@COM_ABLE60\nRETURN 0\n@COM_ABLE61\nRETURN 0\n'),
        })
        unit = [u for u in build.files['a.erb'] if u.name == 'probe'][0]
        self.assertFalse(unit.issues)
        self.assertEqual([op.kind for op in unit.ops].count('call-form'), 2)

    def test_dynamic_image_and_kojo_duplicate_order(self):
        build = self.build({
            'a.erb': ('@SYSTEM_TITLE\nWAIT\n@Probe(CHARA)\n#DIM CHARA\n'
                      'TRYCALLFORM IMAGE_I{CHARA}_差分(CHARA)\n'
                      'RESULTS = "X"\n'
                      'TRYCALLFORM M_KOJO%RESULTS%_ENCOUNTER_K{NO:TARGET}\n'
                      'RETURN\n'),
            'z/dup.erb': ('@IMAGE_I1_差分(CHARA)\n#DIM CHARA\nRETURN 1\n'
                          '@M_KOJO_X_ENCOUNTER_K1\nRETURN 1\n'),
            'root.erb': ('@IMAGE_I1_差分(CHARA)\n#DIM CHARA\nRETURN 2\n'
                         '@M_KOJO_X_ENCOUNTER_K1\nRETURN 2\n'),
        })
        unit = [u for u in build.files['a.erb'] if u.name == 'probe'][0]
        self.assertFalse(unit.issues)
        self.assertEqual(build.ordered_labels,
                         frozenset({'image_i1_差分', 'm_kojo_x_encounter_k1'}))

    def test_duplicate_message_and_clothes_jump(self):
        build = self.build({
            'a.erb': ('@SYSTEM_TITLE\nWAIT\n@Caller\n'
                      'CALL M_KOJO_OwO_MESSAGE_COM_K97_351\n'
                      'JUMP CTRL_CLOTHES_SET(1, "x", 2)\nRETURN\n'),
            'z/dup.erb': ('@M_KOJO_OwO_MESSAGE_COM_K97_351\nRETURN 1\n'
                          '@CTRL_CLOTHES_SET(C_ID, TYPE, ARG, ARGS)\n'
                          '#DIM C_ID\n#DIMS TYPE\nRETURN\n'),
            'root.erb': ('@M_KOJO_OwO_MESSAGE_COM_K97_351\nRETURN 2\n'
                         '@CTRL_CLOTHES_SET(C_ID, TYPE, ARG, ARGS)\n'
                         '#DIM C_ID\n#DIMS TYPE\nRETURN\n'),
        })
        unit = [u for u in build.files['a.erb'] if u.name == 'caller'][0]
        self.assertFalse(unit.issues)
        self.assertIn('m_kojo_owo_message_com_k97_351', build.ordered_labels)
        self.assertIn('ctrl_clothes_set', build.ordered_labels)


if __name__ == '__main__':
    unittest.main()
