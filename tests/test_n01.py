"""Original N01 front-end fixtures; not VM or compatibility tests."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.n01.batch import Profile, Session
from tools.n01.compiler import State


class NarrativeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.session = Session()

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(text.encode() if isinstance(text, str) else text)
        return path

    def test_editable_copy_and_byte_map(self):
        raw = ('\ufeff; 不改注释\r\n@雨后\r\nIF FLAG:7\r\nPRINTW 伞还在这里。\r\n'
               'ELSE\r\nPRINTL 早安。\r\nENDIF\r\nRETURN 1').encode()
        src = self.write('a.erb', raw)
        profile = Profile(aliases=(('借用中', 7),))
        first = self.session.build(self.root, profile)
        unit, = first.files['a.erb']
        self.assertEqual([(op.kind, op.value) for op in unit.ops], [
            ('if-flag', 7), ('text', '伞还在这里。'), ('newline', None), ('wait', None),
            ('else', None), ('text', '早安。'), ('newline', None), ('end', None), ('return', 1)])
        line, start, end = unit.ops[3].at
        self.assertEqual((line, raw[start:end]), (4, 'PRINTW 伞还在这里。'.encode()))
        self.assertEqual(first.provenance()['sources'][0]['encoding'], 'utf-8-sig')
        draft = first.draft('a.erb')
        self.assertIn('若 借用中\n说 伞还在这里。\n等候', draft)
        path = self.write('copy/a.story', draft.replace('早安。', '你好。'))
        second = self.session.build(path.parent, profile, drafts=True)
        revised, = second.files['a.story']
        self.assertEqual(revised.ops[5].value, '你好。')
        self.assertEqual(second.summary()['inventory']['erb'], 0)
        self.assertEqual(src.read_bytes(), raw)
        missing = self.session.build(path.parent, drafts=True)
        self.assertEqual(missing.files['a.story'][0].issues[0].code, 'condition')

    def test_one_vote_per_source_and_no_partial_unit(self):
        self.write('ERB/whole.ERB', '@A\nPRINTL private\n@B\nWAIT')
        self.write('ERB/mix.erb', '@C\nWAIT\n@D\nCALLFORM %target%')
        self.write('ERB/failed.erb', '@E\nPRINTL hello\nUNKNOWN\n@F\nPRINTFORML {RAND:2}')
        self.write('ERB/bad.erb', b'\xef\xbb\xbf@G\n\xff')
        self.write('orphan.erb', 'WAIT\n@H\nRETURN 0')
        self.write('ERB/setup.erh', '; header')
        self.write('data.CSV', '1,example')
        result = self.session.build(self.root)
        report = result.summary()
        self.assertNotIn('private', json.dumps(report))
        self.assertNotIn('mix.erb', json.dumps(report))
        self.assertEqual(report['erb_subtree']['erb'], 4)
        self.assertEqual(report['inventory']['files'], {'GENERATED': 1, 'LEGACY': 1, 'BLOCKED': 3})
        self.assertEqual(report['inventory']['units'], {'GENERATED': 4, 'LEGACY': 2, 'BLOCKED': 3})
        self.assertEqual(result.files['ERB/bad.erb'][0].issues[0].at, (2, 6, 7))
        self.assertFalse(result.files['ERB/failed.erb'][0].ops)
        with self.assertRaises(ValueError):
            result.draft('ERB/mix.erb')

    def test_relink_and_invalidation(self):
        self.write('entry.erb', '@Entry\nCALL NEXT')
        self.write('next.erb', '@next\nRETURN 0')
        self.write('shared.erh', '; v1')
        cold = self.session.build(self.root)
        self.assertEqual(cold.summary()['inventory']['files']['GENERATED'], 2)
        self.assertEqual(self.session.build(self.root).reused, 2)
        self.write('next.erb', '@next\nCALL Entry\nCALL Absent')
        changed = self.session.build(self.root)
        self.assertEqual(changed.reused, 1)
        self.assertEqual(changed.files, Session().build(self.root).files)
        self.assertEqual(changed.files['entry.erb'][0].state, State.BLOCKED)
        self.write('shared.erh', '; v2')
        self.assertEqual(self.session.build(self.root).reused, 0)
        self.assertEqual(self.session.build(self.root, Profile(config='new')).reused, 0)
        self.write('duplicate.erb', '@NEXT\nWAIT')
        self.assertEqual(self.session.build(self.root).summary()['inventory']['files']['BLOCKED'], 3)

    def test_fail_closed(self):
        self.write('bad.erb', '@test\nIF FLAG:1\nWAIT')
        self.write('empty.erb', '; comment')
        self.write('other.erb', '@other\nWAIT')
        result = self.session.build(self.root)
        self.assertEqual(result.files['bad.erb'][0].issues[0].code, 'unclosed-if')
        self.assertEqual(result.files['empty.erb'][0].state, State.BLOCKED)
        with patch.object(Path, 'read_bytes', side_effect=OSError):
            failed = self.session.build(self.root)
        self.assertEqual(failed.summary()['inventory']['files']['BLOCKED'], 3)
        with patch.object(Path, 'iterdir', side_effect=OSError), self.assertRaises(OSError):
            self.session.build(self.root)
