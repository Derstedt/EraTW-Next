"""Local upgrade checks; only original fixtures, never a game installation."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

from tools.content.catalog import build


class UpstreamDiffTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.old = self.root / 'base.zip'
        self.new = self.root / 'candidate'
        self.files = {'ERB/口上/test.erb': b'@ASK\n;private text\n@SAME\n',
                      'CSV/Train.csv': b'17,Walk\n', 'resources/a.bin': b'abc'}
        with zipfile.ZipFile(self.old, 'w') as archive:
            for name, data in self.files.items():
                archive.writestr('release/' + name, data)
                path = self.new / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            archive.writestr('release/history/ERB/old.erb', b'@OLD')

    def cli(self, *args, code=0):
        result = subprocess.run([sys.executable, '-m', 'tools.content.upstream_diff',
                                 self.old, self.new, *args], capture_output=True)
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stdout

    def test_repack_matches_catalog(self):
        expected = build(self.old, self.root / 'index.db')['fingerprint']
        report = json.loads(self.cli('--details'))
        self.assertEqual(report['before'], report['after'])
        self.assertEqual(report['before'], {'files': 3, 'fingerprint': expected})
        self.assertEqual(report['changes'], [])

    def test_file_and_identity_changes_are_distinct_and_summary_is_private(self):
        (self.new / 'ERB/口上/test.erb').write_bytes(b'@ASK\n;changed text\n@SAME\n')
        (self.new / 'CSV/Train.csv').write_bytes(b'17,Rest\n')
        (self.new / 'resources/a.bin').rename(self.new / 'resources/b.bin')
        (self.new / 'ERB/movements').mkdir()
        (self.new / 'ERB/movements/a.erb').write_bytes(b'@EXIT\n')
        summary = json.loads(self.cli())
        self.assertEqual(summary['files'], {'added': 2, 'removed': 1, 'modified': 2, 'unchanged': 0})
        self.assertNotIn('changes', summary)
        self.assertNotIn('test.erb', str(summary))
        report = json.loads(self.cli('--details'))
        self.assertNotIn('changed text', str(report))
        self.assertEqual(report['impacts'], {'interaction': 1, 'kojo': 1, 'map': 1, 'resource_file': 2})
        self.assertEqual([(i['kind'], i['id'], i['status']) for f in report['changes'] for i in f['records']],
                         [('interaction', '17', 'modified'), ('map', 'EXIT', 'added'), ('kojo', 'ASK', 'modified')])

    def test_case_collision_keeps_file_change_but_not_record_identity(self):
        candidate = self.root / 'case-collision.zip'
        with zipfile.ZipFile(candidate, 'w') as archive:
            for name, data in self.files.items():
                archive.writestr('release/' + name, data)
            archive.writestr('release/CSV/TRAIN.csv', b'17,Alternate\n')
        from tools.content.upstream_diff import compare

        report = compare(self.old, candidate, details=True)
        self.assertEqual(report['files']['added'], 1)
        self.assertEqual(report['review_files'], 1)
        self.assertNotIn('interaction', report['impacts'])
        self.assertEqual(report['changes'][0]['review'], ['after:case_ambiguous'])
        self.assertEqual(report['changes'][0]['records'], [])

    def test_missing_access_does_not_mean_resource_deleted(self):
        import os
        from unittest.mock import patch
        from tools.content.upstream_diff import compare

        scan = os.scandir

        def denied(path):
            if Path(path).name == 'resources':
                raise PermissionError
            return scan(path)

        with patch('os.scandir', denied), self.assertRaises(PermissionError):
            compare(self.old, self.new)

    def test_incomplete_csv_is_not_evidence_of_identity_changes(self):
        (self.new / 'CSV/Chara1.csv').write_text('番号,1\n番号,2', encoding='utf8')
        (self.new / 'resources/a.csv').write_bytes(b'A,\n')
        (self.new / 'CSV/Train.csv').write_bytes(b',Walk\n')
        report = json.loads(self.cli('--details'))
        self.assertEqual(report['review_files'], 3)
        self.assertTrue(all(not f['records'] for f in report['changes']))

    def test_unresolved_is_not_silent_and_corrupt_zip_has_no_report(self):
        (self.new / 'ERB/口上/test.erb').write_bytes(b'@ASK\n@ASK\n')
        (self.new / 'resources/art.xml').write_bytes(b'<sprites><i name="partial" src="x"/><bad/></sprites>')
        (self.new / 'ERB/legacy.erb').write_bytes(b'@A\n;\x81')
        report = json.loads(self.cli('--details'))
        self.assertEqual(report['review_files'], 3)
        self.assertIn('ambiguous', str(report['changes']))
        self.assertNotIn('partial', str(report))
        self.old.write_bytes(self.old.read_bytes().replace(b'private text', b'altered text'))
        self.assertEqual(self.cli(code=2), b'')
