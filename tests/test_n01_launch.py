"""Launcher boundary only. Real packs, native saves and VM runs: tools.ci.n01_runtime."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from tools.n01 import launch
from tools.run_player import ROOT, host_command


class LaunchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.game, self.pack, self.store = (self.root / name for name in ('base', 'pack.json', 'saves'))
        self.base = self.game / 'CSV/GAMEBASE.CSV'
        self.base.parent.mkdir(parents=True)
        self.base.write_bytes(b'original')
        self.envelope = dict(format='n01-native-1', ir=66, compiler='n01.77', shared=[],
                             sources=[{'path': 'garden.story', 'digest': '0' * 64, 'encoding': 'utf-8'}],
                             units=[{'name': 'SYSTEM_TITLE'}])
        self.pack.write_text(json.dumps(self.envelope), encoding='utf-8')

    def select(self):
        return launch.prepare(self.game, self.pack, self.store)

    def test_cli_requires_explicit_choice_and_base(self):
        for args, reason in ((['--n01-pack', str(self.pack)], 'CSV-only'),
                             (['--n01-save-root', str(self.store)], 'requires --n01-pack')):
            run = subprocess.run([sys.executable, '-B', 'tools/run_player.py', '--upstream', str(self.root), *args],
                                 cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(run.returncode, 2)
            self.assertIn(reason, run.stderr)
        self.assertFalse(self.store.exists())

    def test_child_only_selection_and_frozen_inputs(self):
        before = self.pack.read_bytes()
        probe = ('import os,json; print(json.dumps({k:v for k,v in os.environ.items() '
                 'if k.upper().startswith("ERATW_N01_")}))')
        def read_child(env):
            return json.loads(subprocess.check_output([sys.executable, '-I', '-B', '-c', probe], env=env))
        prior = os.environ.copy()
        try:
            os.environ.update(ERATW_N01_PACK='old', ERATW_N01_SHA256='stale', eratw_n01_other='junk')
            self.assertEqual(read_child(launch.clean_environment()), {})
            with self.select() as session:
                selected = Path(session.env['ERATW_N01_PACK'])
                self.assertTrue(selected.is_absolute())
                self.assertEqual(read_child(session.env), {'ERATW_N01_PACK': str(selected),
                                                          'ERATW_N01_SHA256': sha256(before).hexdigest()})
                self.assertEqual(os.environ['ERATW_N01_PACK'], 'old')
                self.assertFalse(selected.is_relative_to(session.game))
                self.assertNotIn(str(self.pack), host_command(self.root, 'godot', session.game, [], []))
                self.pack.write_bytes(b'replaced')
                self.base.write_bytes(b'changed')
                self.assertEqual(selected.read_bytes(), before)
                self.assertEqual((session.game / 'CSV/GAMEBASE.CSV').read_bytes(), b'original')
                session.verify()
                selected.write_bytes(b'changed during build')
                with self.assertRaisesRegex(ValueError, 'snapshot'):
                    session.verify()
            self.assertFalse(selected.exists())
        finally:
            for key in ('ERATW_N01_PACK', 'ERATW_N01_SHA256', 'eratw_n01_other'):
                if key in prior:
                    os.environ[key] = prior[key]
                else:
                    os.environ.pop(key, None)

    def test_no_scripts_saves_or_links_in_base(self):
        for name in ('ERB', 'CSV/injected.ErH', 'CSV/old.ERB', 'CSV/input.story', 'save00.sav'):
            bad = self.game / name
            bad.write_bytes(b'not data')
            with self.subTest(name=name), self.assertRaises(ValueError), self.select():
                self.fail('Unexpected file accepted')
            bad.unlink()
        os.link(self.base, self.root / 'other.csv')
        with self.assertRaises(ValueError), self.select():
            self.fail('Hardlink accepted')
        self.assertFalse(self.store.exists())

    def test_csv_bound_slot_requires_exact_runtime_table(self):
        from tools.n01.pack import compile_pack
        author = self.root / 'author'
        (author / 'CSV').mkdir(parents=True)
        table = b'7,GardenSeed\r\n'
        (author / 'CSV/FLAG.CSV').write_bytes(table)
        (author / 'garden.erb').write_bytes(b'@SYSTEM_TITLE\nFLAG:GardenSeed = 1\nRETURN 0\n')
        self.pack.write_bytes(compile_pack(author))
        op = json.loads(self.pack.read_bytes())['units'][0]['ops'][0]
        self.assertEqual(op['value']['dest']['indices'], [7])
        runtime = self.base.with_name('flag.csv')
        for data in (None, b'8,GardenSeed\r\n', b'7,GardenSeed\n'):
            if data is not None:
                runtime.write_bytes(data)
            with self.subTest(data=data), self.assertRaisesRegex(ValueError, 'CSV dependency'), self.select():
                self.fail('Missing or different FLAG table admitted')
            self.assertFalse(self.store.exists())
        runtime.write_bytes(table)
        with self.select() as session:
            session.verify()

    def test_csv_manifest_must_map_one_to_one_without_flattening(self):
        entry = dict(path='CSV/GAMEBASE.CSV', digest=sha256(self.base.read_bytes()).hexdigest(), encoding='utf-8')
        for names in (['CSV/gamebase.csv', 'csv/GAMEBASE.CSV'], ['other/GAMEBASE.CSV'],
                      ['GAMEBASE.CSV'], ['CSV/sub/GAMEBASE.CSV'], ['CSV/../GAMEBASE.CSV']):
            manifest = self.envelope['sources'] + [dict(entry, path=name) for name in names]
            self.pack.write_text(json.dumps(dict(self.envelope, sources=manifest)), encoding='utf-8')
            with self.subTest(names=names), self.assertRaisesRegex(ValueError, 'CSV dependency'), self.select():
                self.fail('Invalid CSV manifest admitted')
        self.assertFalse(self.store.exists())

    def test_preserves_native_chara_subdirectory_and_snapshot(self):
        chara = self.game / 'CSV/Chara/Chara0.csv'
        chara.parent.mkdir()
        chara.write_bytes(b'NO,0\r\n')
        manifest = self.envelope['sources'] + [dict(path='CSV/Chara/Chara0.csv',
            digest=sha256(chara.read_bytes()).hexdigest(), encoding='utf-8'),
            dict(path='resources/portrait/Face.csv', digest='1'*64, encoding='utf-8'),
            dict(path='ERB/author/Face.csv', digest='2'*64, encoding='utf-8')]
        self.pack.write_text(json.dumps(dict(self.envelope, sources=manifest)), encoding='utf-8')
        with self.select() as session:
            self.assertEqual((session.game / 'CSV/Chara/Chara0.csv').read_bytes(), b'NO,0\r\n')
            session.verify()
        (chara.parent / 'unwanted.ERB').write_bytes(b'no')
        with self.assertRaisesRegex(ValueError, 'CSV files only'), self.select():
            self.fail('An ERB inside CSV/Chara was admitted')

    def test_never_adopt_loose_legacy_slots(self):
        self.store.mkdir()
        old = self.store / 'save00.sav'
        old.write_bytes(b'not a managed slot')
        with self.assertRaisesRegex(ValueError, 'save store'), self.select():
            self.fail('Legacy slot admitted')
        self.assertEqual(list(self.store.iterdir()), [old])
        self.assertEqual(old.read_bytes(), b'not a managed slot')

    def test_bad_version_or_ambiguous_title(self):
        for changes in ({'ir': 65}, {'ir': 66.0}, {'compiler': 'n01.76'}, {'shared': None},
                        {'shared': [{}]}, {'shared': [{'chara': 1}]}, {'format': 'unknown'},
                        {'units': []}, {'units': self.envelope['units'] * 2}):
            self.pack.write_text(json.dumps(self.envelope | changes), encoding='utf-8')
            with self.subTest(changes=changes), self.assertRaises(ValueError), self.select():
                self.fail('Invalid envelope accepted')
        self.pack.write_bytes(b'{"ir":65,"ir":66}')
        with self.assertRaisesRegex(ValueError, 'Duplicate'), self.select():
            self.fail('Duplicate field accepted')
        self.assertFalse(self.store.exists())

    def test_locked_until_exit_and_unpublished_writes_are_not_restored(self):
        with self.select() as session:
            (session.game / 'save00.sav').write_bytes(b'unpublished')
            command = ('from pathlib import Path; from tools.n01.launch import exclusive; import sys\n'
                       'try:\n with exclusive(Path(sys.argv[1])): sys.exit(1)\n'
                       'except ValueError as e: sys.exit(0 if "busy" in str(e) else 2)')
            subprocess.run([sys.executable, '-B', '-c', command, str(self.store / 'session.lock')],
                           cwd=ROOT, check=True)
        with self.select() as session:
            self.assertFalse((session.game / 'save00.sav').exists())

    def test_first_publish_interrupted_before_rename_then_retried(self):
        from unittest.mock import patch
        with self.select() as session:
            (session.game / 'save00.sav').write_bytes(b'first')
            with patch.object(Path, 'rename', autospec=True, side_effect=OSError('interrupted')) as rename:
                with self.assertRaisesRegex(OSError, 'interrupted'):
                    session.publish()
            rename.assert_called_once()
            staged, destination = rename.call_args.args
            self.assertEqual(destination, session.vault)
            self.assertFalse(destination.exists())
            generation = (staged / 'current').read_text(encoding='ascii')
            self.assertEqual((staged / generation / 'save00.sav').read_bytes(), b'first')
        with self.select() as retry:
            self.assertFalse((retry.game / 'save00.sav').exists())
            (retry.game / 'save00.sav').write_bytes(b'retry')
            retry.publish()
        with self.select() as reopened:
            self.assertEqual((reopened.game / 'save00.sav').read_bytes(), b'retry')

    def test_first_publish_never_adopts_a_partition_without_current(self):
        with self.select() as session:
            (session.game / 'save00.sav').write_bytes(b'first')
            session.vault.mkdir()
            with self.assertRaisesRegex(ValueError, 'no current'):
                session.publish()
        with self.assertRaisesRegex(ValueError, 'no current'), self.select():
            self.fail('Unknown partition admitted')
        self.assertEqual(list(session.vault.iterdir()), [])

    def test_interrupted_session_cannot_block_or_publish_over_current(self):
        with self.select() as session:
            (session.game / 'save00.sav').write_bytes(b'published')
            session.publish()
            pointer = session.vault / 'current'
            original = pointer.read_bytes()
        # Exit only our disposable child without unwinding the temporary directory.
        command = ('import os, sys\nfrom pathlib import Path\nfrom tools.n01.launch import prepare\n'
                   'with prepare(*map(Path, sys.argv[1:])) as session:\n'
                   ' (session.game / "save00.sav").write_bytes(b"unpublished")\n'
                   ' os._exit(17)')
        proc = subprocess.run([sys.executable, '-B', '-c', command, self.game, self.pack, self.store], cwd=ROOT)
        self.assertEqual(proc.returncode, 17)
        abandoned, = self.store.glob('session-*')
        with self.select() as fresh:
            self.assertNotEqual(fresh.game.parent, abandoned)
            fresh.verify()
            self.assertEqual((fresh.game / 'save00.sav').read_bytes(), b'published')
            fresh.publish()
        self.assertEqual(pointer.read_bytes(), original)
        self.assertEqual((abandoned / 'game/save00.sav').read_bytes(), b'unpublished')
        impostor = self.store / 'session-12345678'
        impostor.write_bytes(b'not a directory')
        with self.assertRaisesRegex(ValueError, 'save store'), self.select():
            self.fail('Unexpected file accepted as workspace')

    def test_generation_ledger_rejects_copy_and_preserves_previous_slot(self):
        # Opaque bytes exercise the store; no attempt to interpret them as a native save.
        with self.select() as session:
            vault = session.vault
            (session.game / 'sav').mkdir()
            (session.game / 'sav/save00.sav').write_bytes(b'first')
            session.publish()
        with self.select() as session:
            slot = session.game / 'sav/save00.sav'
            self.assertEqual(slot.read_bytes(), b'first')
            slot.write_bytes(b'second')
            session.publish()
        self.assertEqual({p.read_bytes() for p in vault.rglob('*.sav')}, {b'first', b'second'})
        self.base.write_bytes(b'another game')
        with self.select() as session:
            self.assertNotEqual(vault, session.vault)
            self.assertFalse(list(session.game.rglob('*.sav')))
        self.base.write_bytes(b'original')
        self.pack.write_bytes(self.pack.read_bytes() + b'\n')
        with self.select() as session:
            self.assertNotEqual(vault, session.vault)
            other = session.vault
        shutil.copytree(vault, other)
        with self.assertRaisesRegex(ValueError, 'Foreign'), self.select():
            self.fail('Foreign generation accepted')
        self.pack.write_bytes(self.pack.read_bytes().rstrip())
        active = vault / (vault / 'current').read_text(encoding='ascii')
        (active / 'sav/save00.sav').write_bytes(b'substituted')
        with self.assertRaisesRegex(ValueError, 'Foreign'), self.select():
            self.fail('Substituted slot accepted')


if __name__ == '__main__':
    unittest.main()
