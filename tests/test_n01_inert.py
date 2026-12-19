"""Original byte fixtures for the standalone ERB classifier."""
import unittest
from codecs import BOM_UTF8

from tools.n01.inert import inert_reason


class InertTests(unittest.TestCase):
    def test_evidence(self):
        self.assertEqual(inert_reason(b''), 'blank')
        self.assertEqual(inert_reason(BOM_UTF8 + b' \t\r\n\r'), 'blank')
        self.assertEqual(inert_reason('\ufeff\t; 海　风\r; @name\n;[SKIPSTART]'.encode()), 'comments')
        self.assertEqual(inert_reason(b'; intro\r [SKIPSTART] ; off\r\n@Quiet\n{\nWAIT\n[SKIPEND]\n'
                                      b'\t[SKIPSTART]\n[SKIPEND]; done\n; tail'), 'disabled')

    def test_archive_uses_original_file_ordinals(self):
        from dataclasses import replace
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from tools.n01.batch import Profile, Session
        from tools.n01.review import archive, input_id

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for path, raw in (('0.erh', b'; declarations'), ('a.erb', b''), ('b.erb', b'; note'),
                              ('c.erb', b'[SKIPSTART]\n@Hidden\n[SKIPEND]'),
                              ('d.erb', b'@Live\nRETURN 3'), ('e.erb', b'[SKIPSTART]')):
                (root / path).write_bytes(raw)
            session = Session()
            legacy = session.build(root)
            pin = input_id(legacy.manifest)
            self.assertNotIn('INERT', archive(legacy, pin)['queues'])
            profile = Profile.native_rules()
            build = session.build(root, profile)
            report = archive(build, pin, profile)
            self.assertEqual(report['queues']['INERT'], [
                {'id': i, 'reason': reason, 'issues': []}
                for i, reason in enumerate(('blank', 'comments', 'disabled'), 1)])
            self.assertEqual(report['inventory']['files']['INERT'], 3)
            self.assertNotIn('INERT', report['inventory']['units'])
            self.assertEqual([r['id'] for r in report['queues']['GENERATED']], [4])
            self.assertEqual([r['id'] for r in report['queues']['BLOCKED']], [5])
            for evidence in ({}, build.inert | {'a.erb': 'unknown'},
                             build.inert | {'d.erb': 'blank'}, build.inert | {'0.erh': 'comments'}):
                with self.assertRaises(ValueError):
                    archive(replace(build, inert=evidence), pin, profile)
            with self.assertRaises(ValueError):
                archive(replace(build, profile=legacy.profile), pin)
            (root / 'b.erb').write_bytes(b'; edited')
            with self.assertRaises(ValueError):
                archive(session.build(root, profile), pin, profile)

            # Masking an entire competing method is not evidence about the original.
            for name, value in (('d.erb', 1), ('e.erb', 2)):
                (root / name).write_bytes(f'@Tide\n#FUNCTION\nRETURNF {value}'.encode())
            selected = session.build(root, profile, method_source='d.erb')
            report = archive(selected, input_id(selected.manifest), selected.profile)
            self.assertEqual([r['id'] for r in report['queues']['INERT']], [1, 2, 3])

    def test_no_proof(self):
        block = b'[SKIPSTART]\n@Hidden\n[SKIPEND]'
        for raw in (b'@Empty\n; note', b'#DIM x', b'; note\rWAIT', b'WAIT\n' + block, block + b'\n@Live',
                    b'[SKIPSTART]', b'[SKIPEND]', b'[IF_DEBUG]\n[ENDIF]', b'[SKIPSTART] extra\n[SKIPEND]',
                    b';!; @Live', b';#; WAIT', b';[[marker]] WAIT', b';\xff', b'\xff\xfe;\x00',
                    b';\x00', b';\x0b', b';' + BOM_UTF8, '\u3000; note'.encode(), ';\u2028WAIT'.encode()):
            with self.subTest(raw=raw):
                self.assertIsNone(inert_reason(raw))
        for body in (block, b'[IF_DEBUG]', b'[OTHER]', b'[[end]]\nWAIT', b';!; [SKIPEND]',
                     b';#; [SKIPEND]', b';\x1b', '\u3000[SKIPEND]'.encode()):
            with self.subTest(body=body):
                self.assertIsNone(inert_reason(b'[SKIPSTART]\n' + body + b'\n[SKIPEND]'))
