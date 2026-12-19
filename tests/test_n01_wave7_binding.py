"""Wave-7 engine ordering, duplicate procedures and dynamic dispatch tests."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.n01.batch import Profile, Session
from tools.n01.pack import compile_pack


class Wave7BindingTests(unittest.TestCase):
    def make_root(self, files):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        for name, data in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return root

    def profile(self, order):
        return replace(Profile.native_rules(), load_order=order)

    def test_sorted_engine_order_metadata_and_old_packet(self):
        root = self.make_root({
            'root_z.erb': b'@SYSTEM_TITLE\nWAIT\n',
            'root_a.erb': b'@A\nWAIT\n',
            'subB/b.erb': b'@B\nWAIT\n',
            'subA/a.erb': b'@C\nWAIT\n',
            'empty.erb': b'',
        })
        profile = self.profile('emuera-sorted-v1')
        build = Session().build(root, profile)
        self.assertEqual(build.engine_order,
                         ('subA/a.erb', 'subB/b.erb', 'empty.erb', 'root_a.erb', 'root_z.erb'))
        self.assertEqual(build.manifest[0].path, 'empty.erb')
        packet = json.loads(compile_pack(root, profile=profile))
        by_path = {s['path']: i for i, s in enumerate(packet['sources'])}
        self.assertEqual(packet['engineOrder'],
                         {'sorted': True,
                          'files': [by_path[p] for p in build.engine_order]})
        old_root = self.make_root({'one.erb': b'@SYSTEM_TITLE\nWAIT\n'})
        old = json.loads(compile_pack(old_root))
        self.assertNotIn('engineOrder', old)

    def test_duplicate_procedure_engine_priority_and_packet(self):
        root = self.make_root({
            'root.erb': (b'@SYSTEM_TITLE\nWAIT\n@Leaf\nRETURN 1\n'
                         b'@Entry\nCALL Leaf\nRETURN 0\n'),
            'z/deep.erb': b'@Leaf\nRETURN 2\n',
        })
        profile = self.profile('emuera-sorted-v1')
        build = Session().build(root, profile)
        self.assertEqual(build.ordered_labels, frozenset({'leaf'}))
        self.assertEqual(build.files['z/deep.erb'][0].ops[0].value, 2)
        packet = json.loads(compile_pack(root, profile=profile))
        leaves = [(i, u) for i, u in enumerate(packet['units']) if u['name'] == 'Leaf']
        self.assertEqual(len(leaves), 2)
        self.assertTrue(all(not u['origins'] for _, u in leaves))
        winner = [i for i, u in leaves if u['source'] == 1][0]
        entry = [u for u in packet['units'] if u['name'] == 'Entry'][0]
        self.assertEqual(entry['ops'][0]['value']['target'], winner)

    def test_first_failed_duplicate_does_not_fall_back(self):
        root = self.make_root({
            'a.erb': b'@SYSTEM_TITLE\nWAIT\n@Entry\nCALL Leaf\nRETURN 0\n',
            'z/b.erb': b'@Leaf\nUNKNOWN\n',
            'root.erb': b'@Leaf\nRETURN 2\n',
        })
        profile = self.profile('emuera-sorted-v1')
        build = Session().build(root, profile)
        entry = [u for u in build.files['a.erb'] if u.name == 'entry'][0]
        self.assertEqual(entry.issues[0].code, 'callee')
        root_leaf = [u for u in build.files['root.erb'] if u.name == 'leaf'][0]
        self.assertFalse(root_leaf.issues)
        self.assertTrue(root_leaf.ops)

    def test_dynamic_duplicate_and_com_callform(self):
        root = self.make_root({
            'a.erb': (b'@SYSTEM_TITLE\nWAIT\n@ZEntry(\xe5\x88\xa4\xe5\xae\x9a\xe5\x80\xa4)\n#DIM \xe5\x88\xa4\xe5\xae\x9a\xe5\x80\xa4\n'
                      b'LOCAL = \xe5\x88\xa4\xe5\xae\x9a\xe5\x80\xa4\n'
                      b'CALLFORM Leaf{LOCAL}\nCALLFORM COM{LOCAL}\nRETURN 0\n'),
            'z/b.erb': b'@Leaf1\nRETURN 1\n@COM1\nRETURN 0\n',
            'root.erb': b'@Leaf1\nRETURN 2\n@COM1\nRETURN 0\n',
        })
        profile = self.profile('emuera-sorted-v1')
        build = Session().build(root, profile)
        entry = [u for u in build.files['a.erb'] if u.name == 'zentry'][0]
        self.assertFalse(entry.issues)
        self.assertEqual(build.ordered_labels, frozenset({'leaf1', 'com1'}))
        packet = json.loads(compile_pack(root, profile=profile))
        self.assertEqual(len([u for u in packet['units'] if u['name'] == 'Leaf1']), 2)

    def test_duplicate_events_preserved_and_dependencies_reach_all(self):
        root = self.make_root({
            'a.erb': b'@SYSTEM_TITLE\nWAIT\n@EVENTFIRST\nRETURN 1\n@BrokenCaller\nCALL Missing\n',
            'z/b.erb': b'@EVENTFIRST\nRETURN 2\n@Other\nCALL Missing\n',
        })
        profile = self.profile('emuera-sorted-v1')
        build = Session().build(root, profile)
        events = [u for path in build.files.values() for u in path if u.name == 'eventfirst']
        self.assertEqual(len(events), 2)
        self.assertTrue(all(not u.issues for u in events))
        self.assertIn('eventfirst', build.ordered_labels)

    def test_unknown_profile_stays_legacy(self):
        root = self.make_root({
            'a.erb': b'@SYSTEM_TITLE\nWAIT\n@Entry\nCALL Leaf\n@Leaf\nRETURN 1\n',
            'b.erb': b'@Leaf\nRETURN 2\n',
        })
        profile = Profile.native_rules()
        build = Session().build(root, profile)
        self.assertEqual(build.engine_order, ())
        self.assertEqual(build.ordered_labels, frozenset())
        entry = [u for u in build.files['a.erb'] if u.name == 'entry'][0]
        self.assertEqual(entry.issues[0].code, 'unresolved-call')


if __name__ == '__main__':
    unittest.main()
