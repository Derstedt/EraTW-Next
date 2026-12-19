"""04-K06: actual export/filesystem tests, with original neutral data only.

Process-death injection is not a power-loss or Windows/native-game test.
"""
from __future__ import annotations

import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

from tools.authoring import pack_preview as pp
from tools.authoring.document import AuthoringError
from tools.authoring.file_lock import document_lock
from tools.authoring.workspace import Workspace

BASELINE = "pro04-original-neutral-baseline-1"
SCENE = "ERB/灯亭/问候.erb"
V1 = b"\xef\xbb\xbf" + "@GREETING\r\nPRINTL 灯已经点亮。\r\n".encode()
V2 = b"\xef\xbb\xbf" + "@GREETING\r\nPRINTL 灯已经点亮，欢迎回来🙂。\r\n".encode()
KEEP = b"\xff\xfe" + "; original neutral unknown syntax is opaque\r\n#LOCALSIZE 4\r\n".encode("utf-16-le")
ROOT = Path(__file__).resolve().parents[1]
WRITE_PLATFORMS = os.name == "nt" or sys.platform.startswith("linux")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def export_original(root: Path, version: int, baseline: str = BASELINE) -> Path:
    """A real Workspace.export producer, not a hand-authored success fixture."""
    author = root / f"原创作者 副本 {version}"
    author.mkdir()
    files = {SCENE: V1 if version == 1 else V2, "ERB/保持.erb": KEEP,
             ("notes/旧说明.txt" if version == 1 else "notes/新说明.txt"): b"Original neutral notes.\n"}
    for name, data in files.items():
        path = author / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    destination = root / f"作品 {version}.zip"
    Workspace(author).export({name: sha(data) for name, data in files.items()}, destination,
                             author="PRO04 original fixture author", license_id="CC0-1.0", baseline=baseline)
    return destination


def snapshot(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


class PackPreviewTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="pro04-test-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.v1 = export_original(self.root, 1)
        self.v2 = export_original(self.root, 2)
        self.p1 = pp.load_package(self.v1)
        self.p2 = pp.load_package(self.v2)

    def lab(self) -> tuple[Path, dict]:
        result = pp.create_lab(self.v1, BASELINE, self.p1.sha256, experimental_write=True)
        lab = Path(result["lab"])
        self.addCleanup(shutil.rmtree, lab)
        return lab, result

    def upgrade(self, lab: Path, revision: str | None = None):
        return pp.upgrade(lab, self.v2, BASELINE,
                          revision or pp.status(lab, BASELINE)["expected_revision"], self.p2.sha256,
                          experimental_write=True)

    def altered(self, entries=None, manifest=None) -> Path:
        """Malformed derivatives are synthetic negative fixtures, never producer evidence."""
        members = list(entries if entries is not None else self.p2.members.items())
        if manifest is not None:
            data = manifest if isinstance(manifest, bytes) else json.dumps(manifest).encode()
            members = [(n, d) for n, d in members if n != "manifest.json"] + [("manifest.json", data)]
        destination = self.root / "negative.zip"
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)  # Deliberate duplicate member, not skipped validation.
            with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for name, data in members:
                    archive.writestr(name, data)
        return destination

    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", "-m", "tools.authoring.pack_preview", *map(str, args)],
                              cwd=ROOT, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
                              text=True, encoding="utf-8", capture_output=True, timeout=15)

    def context_file(self, package, revision=None, *, peers=None, requires=None, version="1"):
        """Caller-authored local facts, not draft metadata or real installation evidence."""
        path = self.root / "local-context.json"
        facts = {"package_sha256": pp.load_package(package).sha256,
                 "expected_revision": revision,
                 "candidate": {"id": "practice.lantern", "version": version,
                               "requires": requires or {}, "conflicts": []},
                 "peers": peers or []}
        path.write_text(json.dumps(facts, ensure_ascii=True), encoding="utf-8")
        return path

    def peer(self, *, name="ERB/library.erb", identity="practice.library", version="1"):
        folder = self.root / ("peer-" + str(len(list(self.root.glob("peer-*")))))
        folder.mkdir()
        item = folder / name
        item.parent.mkdir(parents=True, exist_ok=True)
        item.write_bytes(b"; original peer fixture, never executed\r\n")
        archive = folder.with_suffix(".zip")
        Workspace(folder).export({name: sha(item.read_bytes())}, archive,
                                 baseline=BASELINE, author="Original practice", license_id="CC0-1.0")
        return {"archive": archive.name, "package_sha256": pp.load_package(archive).sha256,
                "id": identity, "version": version, "requires": {}, "conflicts": []}

    @unittest.skipUnless(WRITE_PLATFORMS, "existing publication adapter requires Linux/Windows")
    def test_context_cli_practice_roundtrip_and_reopen(self):
        """Separate processes, real export and disk snapshots at every selection."""
        library = self.peer()
        context = self.context_file(self.v1, peers=[library], requires={library['id']: '1'})

        def invoke(*args, code=0):
            command = self.cli(*args)
            self.assertEqual(code, command.returncode, command.stdout + command.stderr)
            self.assertEqual('', command.stderr)
            return json.loads(command.stdout)

        original = snapshot(self.root)
        first = invoke('preview', self.v1, '--baseline', BASELINE, '--context', context)['result']
        self.assertEqual(original, snapshot(self.root))
        self.assertEqual('satisfied', first['preflight']['status'])
        created = invoke('create', self.v1, '--baseline', BASELINE, '--context', context,
                         '--expected-context', first['preflight']['context_sha256'],
                         '--expected-package', first['package_sha256'], '--experimental-write')['result']
        lab = Path(created['lab'])
        self.addCleanup(shutil.rmtree, lab)
        self.assertTrue(created['context_required'])
        first_tree = snapshot(Path(created['content']))
        context = self.context_file(self.v2, created['expected_revision'], peers=[library],
                                    requires={library['id']: '1'}, version='2')
        reviewed = invoke('preview', self.v2, '--lab', lab, '--baseline', BASELINE,
                          '--context', context)['result']
        self.assertTrue(reviewed['preflight']['same_work_replacement'])
        no_context = invoke('preview', self.v2, '--lab', lab, '--baseline', BASELINE, code=1)['result']
        self.assertEqual('unknown', no_context['preflight']['status'])
        before = snapshot(lab / 'versions')
        refused = invoke('upgrade', lab, self.v2, '--baseline', BASELINE,
                         '--expected-package', self.p2.sha256, '--expected-revision', created['expected_revision'],
                         '--experimental-write', code=2)
        self.assertEqual('context_required', refused['error']['code'])
        self.assertEqual(before, snapshot(lab / 'versions'))
        updated = invoke('upgrade', lab, self.v2, '--baseline', BASELINE, '--context', context,
                         '--expected-context', reviewed['preflight']['context_sha256'],
                         '--expected-package', self.p2.sha256, '--expected-revision', created['expected_revision'],
                         '--experimental-write')['result']
        self.assertEqual(V2, (Path(updated['content']) / SCENE).read_bytes())
        self.assertEqual('satisfied', updated['preflight']['status'])
        versions = snapshot(lab / 'versions')
        context = self.context_file(self.v1, updated['expected_revision'], peers=[library],
                                    requires={library['id']: '1'})
        reviewed = invoke('preview', self.v1, '--lab', lab, '--baseline', BASELINE, '--context', context)['result']
        stale = invoke('rollback', lab, '--to', self.p1.sha256, '--baseline', BASELINE,
                       '--context', context, '--expected-context', reviewed['preflight']['context_sha256'],
                       '--expected-revision', created['expected_revision'], '--experimental-write', code=2)
        self.assertEqual('conflict', stale['error']['code'])
        self.assertEqual(updated['expected_revision'], pp.status(lab, BASELINE)['expected_revision'])
        restored = invoke('rollback', lab, '--to', self.p1.sha256, '--baseline', BASELINE,
                          '--context', context, '--expected-context', reviewed['preflight']['context_sha256'],
                          '--expected-revision', updated['expected_revision'], '--experimental-write')['result']
        reopened = invoke('status', lab, '--baseline', BASELINE)['result']
        self.assertEqual(restored['expected_revision'], reopened['expected_revision'])
        self.assertEqual(self.p1.sha256, reopened['active'])
        self.assertEqual('practice.lantern', reopened['work_id'])
        self.assertEqual(first_tree, snapshot(Path(reopened['content'])))
        self.assertEqual(versions, snapshot(lab / 'versions'))
        original.pop(context.name)
        after = snapshot(self.root)
        after.pop(context.name)
        self.assertEqual(original, after)  # No archive, peer or author's original was written.

    @unittest.skipUnless(WRITE_PLATFORMS, "existing publication adapter requires Linux/Windows")
    def test_context_diagnostics_and_rejections_preserve_selection_and_content(self):
        context = self.context_file(self.v1)
        created = pp.create_lab(self.v1, BASELINE, self.p1.sha256, experimental_write=True,
                                context=context, expected_context=sha(context.read_bytes()))
        lab = Path(created['lab'])
        self.addCleanup(shutil.rmtree, lab)
        cases = [
            ('missing_dependency', lambda c: c['candidate']['requires'].update({'missing.work': '1'})),
            ('dependency_version', lambda c: (c['peers'].append(self.peer(version='2')),
                                              c['candidate']['requires'].update({'practice.library': '1'}))),
            ('mutually_exclusive', lambda c: (c['peers'].append(self.peer()),
                                              c['candidate']['conflicts'].append('practice.library'))),
            ('mutually_exclusive', lambda c: c['peers'].append({**self.peer(), 'conflicts': ['practice.lantern']})),
            ('facts_unknown', lambda c: c['candidate'].pop('requires')),
            ('selection_changed', lambda c: c.update(expected_revision='0' * 64)),
            ('package_changed', lambda c: c.update(package_sha256=self.p1.sha256)),
            ('different_work', lambda c: c['candidate'].update(id='another.work')),
            ('peer_changed', lambda c: c['peers'].append({**self.peer(), 'package_sha256': '0' * 64})),
            ('duplicate_archive', lambda c: c['peers'].append({**self.peer(), 'archive': self.v2.name,
                                                             'package_sha256': self.p2.sha256})),
            ('path_conflict', lambda c: c['peers'].append(self.peer(name=SCENE))),
            ('path_conflict', lambda c: c['peers'].append(self.peer(name=SCENE.replace('ERB/', 'erb/')))),
            ('path_conflict', lambda c: c['peers'].append(self.peer(name='ERB'))),
            ('path_conflict', lambda c: c['peers'].extend([self.peer(name='notes/é.txt', identity='one.work'),
                                                         self.peer(name='notes/e\u0301.txt', identity='two.work')])),
        ]
        for expected, mutate in cases:
            with self.subTest(expected=expected):
                context = self.context_file(self.v2, created['expected_revision'], version='2')
                facts = json.loads(context.read_bytes())
                mutate(facts)
                context.write_text(json.dumps(facts), encoding='utf-8')
                before = snapshot(lab / 'versions')
                selection = (lab / pp.SELECTION).read_bytes()
                source = snapshot(self.root)
                review = pp.preview(self.v2, BASELINE, lab=lab, context=context)
                self.assertFalse(review['applicable_to_experiment'])
                codes = [d['code'] for d in review['preflight']['diagnostics']]
                self.assertIn(expected, codes)
                self.assertEqual(source, snapshot(self.root))
                if expected == 'path_conflict':
                    diagnostic = next(d for d in review['preflight']['diagnostics'] if d['code'] == expected)
                    self.assertTrue(diagnostic['path'])
                    self.assertTrue(diagnostic['other_path'])
                    self.assertTrue(pp._is_digest(diagnostic['other_package_sha256']))
                with self.assertRaises(AuthoringError) as caught:
                    pp.upgrade(lab, self.v2, BASELINE, created['expected_revision'], self.p2.sha256,
                               context=context, expected_context=sha(context.read_bytes()), experimental_write=True)
                self.assertEqual('preflight', caught.exception.code)
                self.assertEqual(selection, (lab / pp.SELECTION).read_bytes())
                self.assertEqual(before, snapshot(lab / 'versions'))
                self.assertFalse((lab / 'versions' / self.p2.sha256).exists())
        for name in ('../outside.zip', '/absolute.zip', 'C:/outside.zip', 'bad\x00.zip', 'bad\ud800.zip'):
            with self.subTest(unsafe_peer=name):
                context = self.context_file(self.v2, created['expected_revision'], peers=[{**self.peer(), 'archive': name}])
                with self.assertRaises(AuthoringError):
                    pp.preview(self.v2, BASELINE, lab=lab, context=context)
                command = self.cli('preview', self.v2, '--lab', lab, '--baseline', BASELINE, '--context', context)
                self.assertEqual(2, command.returncode)
                self.assertEqual('', command.stderr)
                self.assertEqual(created['expected_revision'], pp.status(lab, BASELINE)['expected_revision'])
        # Missing context fields fail before any new root is created.
        context.write_text('{}')
        with patch.object(pp.tempfile, 'mkdtemp', side_effect=AssertionError('must reject first')):
            with self.assertRaises(AuthoringError):
                pp.create_lab(self.v1, BASELINE, self.p1.sha256, context=context,
                              expected_context=sha(context.read_bytes()), experimental_write=True)

    @unittest.skipUnless(WRITE_PLATFORMS, "existing publication adapter requires Linux/Windows")
    def test_context_rechecks_before_selection_and_cannot_silently_change_review(self):
        for kind in ('context', 'candidate', 'peer'):
            with self.subTest(kind=kind):
                self.v2.write_bytes(self.p2.archive)
                library = self.peer()
                context = self.context_file(self.v1, peers=[library])
                created = pp.create_lab(self.v1, BASELINE, self.p1.sha256, experimental_write=True,
                                        context=context, expected_context=sha(context.read_bytes()))
                lab = Path(created['lab'])
                self.addCleanup(shutil.rmtree, lab)
                context = self.context_file(self.v2, created['expected_revision'], peers=[library], version='2')
                digest = sha(context.read_bytes())
                before = snapshot(lab / 'versions' / self.p1.sha256)
                real_stage = pp._stage

                def stage_and_change(root, pack):
                    real_stage(root, pack)
                    if kind == 'context':
                        context.write_bytes(context.read_bytes() + b'\n')
                    elif kind == 'candidate':
                        self.v2.write_bytes(self.p1.archive)
                    else:
                        (context.parent / library['archive']).write_bytes(self.p1.archive)

                with patch.object(pp, '_stage', side_effect=stage_and_change), self.assertRaises(AuthoringError) as caught:
                    pp.upgrade(lab, self.v2, BASELINE, created['expected_revision'], self.p2.sha256,
                               context=context, expected_context=digest, experimental_write=True)
                self.assertEqual('preflight' if kind == 'peer' else 'conflict', caught.exception.code)
                observed = pp.status(lab, BASELINE)
                self.assertEqual(created['expected_revision'], observed['expected_revision'])
                self.assertEqual(self.p1.sha256, observed['active'])
                self.assertEqual(before, snapshot(lab / 'versions' / self.p1.sha256))
                # A complete unselected version may remain for inspection, never a partial activation.
                self.assertEqual(self.p2.archive, pp._stored(lab, self.p2.sha256).archive)
        self.v2.write_bytes(self.p2.archive)

    def test_actual_export_preview_and_all_change_categories_without_writes(self):
        original = snapshot(self.root)
        with patch.object(pp, "publish_new", side_effect=AssertionError("preview writes")), \
             patch.object(pp, "document_lock", side_effect=AssertionError("preview locks")), \
             patch.object(Workspace, "apply", side_effect=AssertionError("preview applies")), \
             patch.object(pp.tempfile, "mkdtemp", side_effect=AssertionError("preview mkdir")):
            result = pp.preview(self.v2, BASELINE, against=self.v1)
        self.assertTrue(result["applicable_to_experiment"])
        self.assertFalse(result["write_performed"])
        self.assertEqual([SCENE], [x["path"] for x in result["changes"]["modified"]])
        self.assertEqual(["notes/新说明.txt"], [x["path"] for x in result["changes"]["added"]])
        self.assertEqual(["notes/旧说明.txt"], [x["path"] for x in result["changes"]["removed"]])
        self.assertEqual(["ERB/保持.erb"], [x["path"] for x in result["changes"]["unchanged"]])
        self.assertEqual(self.p2.sha256, result["package_sha256"])
        self.assertEqual(pp.FORMAT, result["declarations"]["format"])
        self.assertTrue(all(v.startswith("unknown:") for v in result["unknown"].values()))
        self.assertEqual(original, snapshot(self.root))
        self.assertFalse(pp.preview(self.v2, "different", against=self.v1)["applicable_to_experiment"])

    def test_cli_default_preview_help_codes_and_no_absolute_error_path(self):
        original = snapshot(self.root)
        for args, code in [(('--help',), 0),
                           ((self.v2, '--baseline', BASELINE, '--against', self.v1), 0),
                           (('preview', self.v2, '--baseline', 'wrong'), 1),
                           (('preview', self.root / 'missing.zip', '--baseline', BASELINE), 2),
                           (('create', self.v1, '--baseline', BASELINE, '--expected-package', self.p1.sha256), 2)]:
            with self.subTest(args=args):
                result = self.cli(*args)
                self.assertEqual(code, result.returncode, result.stdout + result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                if "missing.zip" in str(args):
                    self.assertNotIn(str(self.root), result.stdout)
                if args[0] != '--help':
                    json.loads(result.stdout)
        self.assertEqual(original, snapshot(self.root))

    @unittest.skipUnless(WRITE_PLATFORMS, "existing retained-publication adapter requires Linux/Windows")
    def test_roundtrip_uses_existing_service_and_preserves_sources_and_versions(self):
        original = snapshot(self.root)
        lab, created = self.lab()
        v1_tree = snapshot(lab / 'versions' / self.p1.sha256)
        lab_before = snapshot(lab)
        review = pp.preview(self.v2, BASELINE, lab=lab)
        self.assertEqual(lab_before, snapshot(lab))
        self.assertEqual(created['expected_revision'], review['expected_revision'])
        updated = self.upgrade(lab, review['expected_revision'])
        self.assertIn('recovery_id', updated['author_recovery'])
        self.assertEqual(V2, (Path(updated['content']) / SCENE).read_bytes())
        v2_tree = snapshot(lab / 'versions' / self.p2.sha256)
        restored = pp.rollback(lab, self.p1.sha256, BASELINE, updated['expected_revision'], experimental_write=True)
        self.assertEqual(self.p1.sha256, restored['active'])
        self.assertEqual(V1, (Path(restored['content']) / SCENE).read_bytes())
        self.assertEqual(KEEP, (Path(restored['content']) / 'ERB/保持.erb').read_bytes())
        self.assertEqual(v1_tree, snapshot(lab / 'versions' / self.p1.sha256))
        self.assertEqual(v2_tree, snapshot(lab / 'versions' / self.p2.sha256))
        self.assertEqual(original, snapshot(self.root))
        self.assertEqual(2, len(Workspace(lab).recoveries(pp.SELECTION)['records']))
        self.assertNotEqual(created['expected_revision'], restored['expected_revision'])  # ABA rejected.
        with self.assertRaises(AuthoringError) as caught:
            pp.rollback(lab, self.p2.sha256, BASELINE, created['expected_revision'], experimental_write=True)
        self.assertEqual('conflict', caught.exception.code)
        self.assertEqual(restored['expected_revision'], pp.status(lab, BASELINE)['expected_revision'])

    @unittest.skipUnless(WRITE_PLATFORMS, "existing retained-publication adapter requires Linux/Windows")
    def test_cli_export_preview_upgrade_and_rollback_in_separate_processes(self):
        original = snapshot(self.root)

        def invoke(*args, code=0):
            command = self.cli(*args)
            self.assertEqual(code, command.returncode, command.stdout + command.stderr)
            self.assertNotIn("Traceback", command.stderr)
            return json.loads(command.stdout)

        first = invoke(self.v1, '--baseline', BASELINE)['result']
        created = invoke('create', self.v1, '--baseline', BASELINE,
                         '--expected-package', first['package_sha256'], '--experimental-write')['result']
        lab = Path(created['lab'])
        self.addCleanup(shutil.rmtree, lab)
        before = snapshot(lab)
        reviewed = invoke(self.v2, '--lab', lab, '--baseline', BASELINE)['result']
        self.assertEqual(before, snapshot(lab))
        self.assertEqual([1, 1, 1, 1], [len(reviewed['changes'][key])
                         for key in ('added', 'removed', 'modified', 'unchanged')])
        refused = invoke('upgrade', lab, self.v2, '--baseline', 'wrong',
                         '--expected-revision', reviewed['expected_revision'],
                         '--expected-package', reviewed['package_sha256'], '--experimental-write', code=1)
        self.assertEqual('baseline', refused['error']['code'])
        self.assertEqual(before, snapshot(lab))
        updated = invoke('upgrade', lab, self.v2, '--baseline', BASELINE,
                         '--expected-revision', reviewed['expected_revision'],
                         '--expected-package', reviewed['package_sha256'], '--experimental-write')['result']
        self.assertEqual(V2, (Path(updated['content']) / SCENE).read_bytes())
        versions = snapshot(lab / 'versions')
        stale = invoke('rollback', lab, '--to', self.p1.sha256, '--baseline', BASELINE,
                       '--expected-revision', reviewed['expected_revision'], '--experimental-write', code=2)
        self.assertEqual('conflict', stale['error']['code'])
        restored = invoke('rollback', lab, '--to', self.p1.sha256, '--baseline', BASELINE,
                          '--expected-revision', updated['expected_revision'], '--experimental-write')['result']
        observed = invoke('status', lab, '--baseline', BASELINE)['result']
        self.assertEqual(restored['expected_revision'], observed['expected_revision'])
        self.assertEqual(self.p1.sha256, observed['active'])
        self.assertEqual(V1, (Path(observed['content']) / SCENE).read_bytes())
        self.assertEqual(KEEP, (Path(observed['content']) / 'ERB/保持.erb').read_bytes())
        self.assertEqual(versions, snapshot(lab / 'versions'))
        self.assertEqual(original, snapshot(self.root))

    @unittest.skipUnless(WRITE_PLATFORMS, "existing retained-publication adapter requires Linux/Windows")
    def test_opt_in_baseline_package_revision_and_stale_selection_gates(self):
        lab, created = self.lab()
        with self.assertRaises(AuthoringError) as caught:
            pp.upgrade(lab, self.v2, BASELINE, created['expected_revision'], self.p2.sha256)
        self.assertEqual('read_only', caught.exception.code)
        for baseline, revision, digest, code in [
            ('wrong', created['expected_revision'], self.p2.sha256, 'baseline'),
            (BASELINE, '0' * 64, self.p2.sha256, 'conflict'),
            (BASELINE, created['expected_revision'], self.p1.sha256, 'conflict')]:
            with self.subTest(code=code), self.assertRaises(AuthoringError) as caught:
                pp.upgrade(lab, self.v2, baseline, revision, digest, experimental_write=True)
            self.assertEqual(code, caught.exception.code)
            self.assertEqual(created['expected_revision'], pp.status(lab, BASELINE)['expected_revision'])
            self.assertFalse((lab / 'versions' / self.p2.sha256).exists())
        with patch.object(pp.tempfile, 'mkdtemp', side_effect=AssertionError('must validate first')):
            with self.assertRaises(AuthoringError):
                pp.create_lab(self.v1, 'wrong', self.p1.sha256, experimental_write=True)

    def test_incomplete_extra_hash_and_manifest_errors_reject_entire_package(self):
        manifest = self.p2.manifest
        variants = [
            ([(n, b) for n, b in self.p2.members.items() if n != SCENE], None),
            ([*self.p2.members.items(), ('extra.erb', b'UNDECLARED')], None),
            ([(n, b'changed' if n == SCENE else b) for n, b in self.p2.members.items()], None),
            (None, {**manifest, 'files': {}}),
            (None, {**manifest, 'format': 'future-format'}),
            (None, {**manifest, 'dependencies': []}),
            (None, {**manifest, 'author': ''}),
            (None, {**manifest, 'license': None}),
            (None, {**manifest, 'files': {SCENE: 'bad-hash'}}),
            (None, b'{"format":1,"format":2}'),
            (None, b'\xff\xfe'),
            (None, b'[]'),
        ]
        for entries, doc in variants:
            with self.subTest(doc=doc), self.assertRaises(AuthoringError):
                pp.load_package(self.altered(entries, doc))
        truncated = self.root / 'truncated.zip'
        truncated.write_bytes(self.v2.read_bytes()[:-30])
        with self.assertRaises(AuthoringError):
            pp.load_package(truncated)

    def test_archive_path_and_alias_conflicts_are_rejected(self):
        bad_names = ['../escape.erb', '/absolute.erb', 'C:/x.erb', 'a\\b.erb', 'a//b',
                     '.eratw-next/x', '.git/x', 'CON.txt', 'dir./x', 'dir /x', 'a\x01b',
                     'x:y', 'file?/x', 'dir/../x', 'MANIFEST.JSON']
        for name in bad_names:
            entries = [('manifest.json', self.p2.members['manifest.json']), (name, b'x')]
            with self.subTest(name=name), self.assertRaises(AuthoringError):
                pp.load_package(self.altered(entries))
        groups = [['a', 'a'], ['ERB/a', 'erb/b'], ['é/a', 'e\u0301/b'], ['a', 'a/b']]
        for names in groups:
            with self.subTest(names=names), self.assertRaises(AuthoringError):
                pp.load_package(self.altered([('manifest.json', self.p2.members['manifest.json']),
                                             *((n, b'x') for n in names)]))
        with self.assertRaises(AuthoringError):
            pp._names(['\ud800'])

    def test_special_members_crc_and_local_budget_refuse_without_extraction(self):
        for mode in (stat.S_IFLNK | 0o777, stat.S_IFIFO | 0o600):
            info = zipfile.ZipInfo('special')
            info.create_system = 3
            info.external_attr = mode << 16
            with self.subTest(mode=mode), self.assertRaises(AuthoringError):
                pp.load_package(self.altered([('manifest.json', self.p2.members['manifest.json']), (info, b'x')]))
        with self.assertRaises(AuthoringError):
            pp.load_package(self.altered([('folder/', b'')]))
        for setting, limit in [('MAX_BYTES', 1), ('MAX_MANIFEST', 1), ('MAX_MEMBERS', 1)]:
            with self.subTest(setting=setting), patch.object(pp, setting, limit), self.assertRaises(AuthoringError):
                pp.load_package(self.v2)
        # Corrupt the actual stored payload while leaving central CRC unchanged.
        path = self.root / 'crc.zip'
        with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_STORED) as archive:
            for name, data in self.p2.members.items():
                archive.writestr(name, data)
        raw = path.read_bytes()
        self.assertIn(V2, raw)
        path.write_bytes(raw.replace(V2, b'X' + V2[1:], 1))
        with self.assertRaises(AuthoringError):
            pp.load_package(path)
        # A malformed UTF-8 filename can fail before ZipFile yields any members,
        # or later when reading a local header. Both must be controlled refusals.
        for signature, name_offset, flags_offset in [(b'PK\x01\x02', 46, 8), (b'PK\x03\x04', 30, 6)]:
            damaged = bytearray(self.p2.archive)
            start = damaged.index(signature)
            self.assertTrue(int.from_bytes(damaged[start + flags_offset:start + flags_offset + 2], 'little') & 0x800)
            damaged[start + name_offset] = 0xff
            path.write_bytes(damaged)
            with self.subTest(header=signature), self.assertRaises(AuthoringError):
                pp.load_package(path)
            result = self.cli('preview', path, '--baseline', BASELINE)
            self.assertEqual(2, result.returncode, result.stdout + result.stderr)
            self.assertEqual('archive', json.loads(result.stdout)['error']['code'])
            self.assertNotIn('Traceback', result.stderr)
        self.assertFalse((self.root / 'escape.erb').exists())

    @unittest.skipUnless(WRITE_PLATFORMS, "existing retained-publication adapter requires Linux/Windows")
    def test_bad_candidate_and_existing_target_leave_old_complete_version_selected(self):
        lab, created = self.lab()
        bad = self.altered([(n, b) for n, b in self.p2.members.items() if n != SCENE])
        with self.assertRaises(AuthoringError):
            pp.upgrade(lab, bad, BASELINE, created['expected_revision'], sha(bad.read_bytes()), experimental_write=True)
        target = lab / 'versions' / self.p2.sha256
        target.mkdir()
        (target / 'keep').write_bytes(b'existing target must survive')
        with self.assertRaises(AuthoringError) as caught:
            self.upgrade(lab)
        self.assertEqual('exists', caught.exception.code)
        self.assertEqual(b'existing target must survive', (target / 'keep').read_bytes())
        self.assertEqual(created['expected_revision'], pp.status(lab, BASELINE)['expected_revision'])
        self.assertEqual(V1, (Path(created['content']) / SCENE).read_bytes())

    @unittest.skipUnless(WRITE_PLATFORMS, "existing retained-publication adapter requires Linux/Windows")
    def test_staging_publication_failure_and_late_target_race_never_activate(self):
        for failure in ('disk-full', 'permission', 'late-target'):
            with self.subTest(failure=failure):
                lab, created = self.lab()
                real = pp.publish_new
                target = lab / 'versions' / self.p2.sha256
                def publish(source, destination):
                    if failure == 'late-target':
                        destination.mkdir()
                        (destination / 'keep').write_bytes(b'competitor')
                        return real(source, destination)
                    raise OSError(errno.ENOSPC if failure == 'disk-full' else errno.EACCES, failure)
                with patch.object(pp, 'publish_new', side_effect=publish), self.assertRaises(OSError):
                    self.upgrade(lab)
                self.assertEqual(created['expected_revision'], pp.status(lab, BASELINE)['expected_revision'])
                self.assertEqual([], list((lab / 'versions').glob('.staging-*')))
                if failure == 'late-target':
                    self.assertEqual(b'competitor', (target / 'keep').read_bytes())

    @unittest.skipUnless(WRITE_PLATFORMS, "existing retained-publication adapter requires Linux/Windows")
    def test_retained_tampering_and_unknown_target_block_rollback(self):
        for kind in ('content', 'archive', 'extra', 'missing', 'unknown'):
            with self.subTest(kind=kind):
                lab, _ = self.lab()
                current = self.upgrade(lab)
                old = lab / 'versions' / self.p1.sha256
                if kind == 'content':
                    (old / 'content' / SCENE).write_bytes(b'changed')
                elif kind == 'archive':
                    (old / 'package.zip').write_bytes(self.p2.archive)
                elif kind == 'extra':
                    (old / 'extra').write_bytes(b'undeclared')
                elif kind == 'missing':
                    (old / 'content' / SCENE).unlink()
                with self.assertRaises((AuthoringError, OSError)):
                    pp.rollback(lab, '0' * 64 if kind == 'unknown' else self.p1.sha256, BASELINE,
                                current['expected_revision'], experimental_write=True)
                self.assertEqual(current['expected_revision'], pp.status(lab, BASELINE)['expected_revision'])

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux link primitives; Windows reparse/ACL validation remains manual")
    def test_links_and_retained_baseline_mismatch_are_not_activated(self):
        lab, created = self.lab()
        alias = self.root / 'alias.zip'
        alias.symlink_to(self.v2)
        with self.assertRaises(AuthoringError):
            pp.load_package(alias)
        alias.unlink()
        original = self.p2.members[SCENE]
        pp._stage(lab, self.p2)
        staged = lab / 'versions' / self.p2.sha256 / 'content' / SCENE
        for kind in ('symlink', 'hardlink'):
            with self.subTest(kind=kind):
                staged.unlink()
                if kind == 'symlink':
                    staged.symlink_to(self.root / 'outside.erb')
                else:
                    (self.root / 'outside.erb').write_bytes(original)
                    os.link(self.root / 'outside.erb', staged)
                with self.assertRaises(AuthoringError):
                    pp.rollback(lab, self.p2.sha256, BASELINE, created['expected_revision'], experimental_write=True)
                staged.unlink()
                staged.write_bytes(original)
        foreign = pp.load_package(export_original(self.root, 3, baseline='different-baseline'))
        pp._stage(lab, foreign)  # Deliberately prepare a complete but incompatible retained version.
        with self.assertRaises(AuthoringError) as caught:
            pp.rollback(lab, foreign.sha256, BASELINE, created['expected_revision'], experimental_write=True)
        self.assertEqual('baseline', caught.exception.code)
        self.assertEqual(created['expected_revision'], pp.status(lab, BASELINE)['expected_revision'])

    @unittest.skipUnless(WRITE_PLATFORMS, "existing retained-publication adapter requires Linux/Windows")
    def test_pointer_failure_is_reported_uncertain_and_retains_both_versions(self):
        lab, created = self.lab()
        with patch('tools.authoring.recovery.replace_preserving', side_effect=OSError(errno.EIO, 'injected')):
            with self.assertRaises(AuthoringError) as caught:
                self.upgrade(lab)
        self.assertEqual('write_uncertain', caught.exception.code)
        self.assertEqual(created['expected_revision'], pp.status(lab, BASELINE)['expected_revision'])
        self.assertEqual(V2, pp._stored(lab, self.p2.sha256).members[SCENE])
        records = Workspace(lab).recoveries(pp.SELECTION)
        self.assertEqual('uncertain', records['records'][0]['status'])
        self.assertEqual([], records['errors'])
        # Explicit selection, not implicit retry, works without deleting recovery materials.
        result = pp.rollback(lab, self.p2.sha256, BASELINE, created['expected_revision'], experimental_write=True)
        self.assertEqual(self.p2.sha256, result['active'])

    @unittest.skipUnless(WRITE_PLATFORMS, "existing retained-publication adapter requires Linux/Windows")
    def test_busy_switch_and_unowned_root_are_rejected(self):
        lab, created = self.lab()
        with document_lock(lab / '.pro04-switch.lock'):
            result = self.cli('upgrade', lab, self.v2, '--baseline', BASELINE,
                              '--expected-package', self.p2.sha256, '--expected-revision', created['expected_revision'],
                              '--experimental-write')
        self.assertEqual(2, result.returncode, result.stderr)
        self.assertEqual('busy', json.loads(result.stdout)['error']['code'])
        self.assertEqual(created['expected_revision'], pp.status(lab, BASELINE)['expected_revision'])
        before = snapshot(self.root)
        with self.assertRaises(AuthoringError):
            pp.rollback(self.root, self.p1.sha256, BASELINE, created['expected_revision'], experimental_write=True)
        self.assertEqual(before, snapshot(self.root))

    @unittest.skipUnless(WRITE_PLATFORMS, "existing retained-publication adapter requires Linux/Windows")
    def test_real_process_death_at_three_boundaries_and_normal_recovery(self):
        child = r'''
import os, sys
from pathlib import Path
from tools.authoring import pack_preview as p, recovery
stage, lab, package, baseline, revision, digest = sys.argv[1:]
if stage == 'during-staging':
    original = p._write_bytes
    def fail(path, data):
        original(path, data)
        if path.name == 'package.zip': os._exit(73)
    p._write_bytes = fail
elif stage == 'after-directory':
    original = p.publish_new
    def fail(source, destination):
        original(source, destination)
        if destination.parent.name == 'versions': os._exit(74)
    p.publish_new = fail
else:
    original = recovery.replace_preserving
    def fail(source, destination, previous):
        original(source, destination, previous)
        os._exit(75)
    recovery.replace_preserving = fail
p.upgrade(Path(lab), Path(package), baseline, revision, digest, experimental_write=True)
raise RuntimeError('fault point not reached')
'''
        for stage, code, active in [('during-staging', 73, self.p1.sha256),
                                     ('after-directory', 74, self.p1.sha256),
                                     ('after-selector', 75, self.p2.sha256)]:
            with self.subTest(stage=stage):
                lab, created = self.lab()
                original = snapshot(lab / 'versions' / self.p1.sha256)
                result = subprocess.run([sys.executable, '-B', '-c', child, stage, str(lab), str(self.v2),
                                         BASELINE, created['expected_revision'], self.p2.sha256], cwd=ROOT,
                                        env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'}, capture_output=True,
                                        text=True, timeout=15)
                self.assertEqual(code, result.returncode, result.stdout + result.stderr)
                observed = pp.status(lab, BASELINE)
                self.assertEqual(active, observed['active'])
                self.assertEqual(original, snapshot(lab / 'versions' / self.p1.sha256))
                self.assertEqual(stage == 'during-staging', observed['unfinished_staging'] > 0)
                # No manual lock deletion. A complete retained version is selectable
                # even when the previous process died after publication but before its receipt.
                restored = pp.rollback(lab, self.p1.sha256, BASELINE, observed['expected_revision'], experimental_write=True)
                self.assertEqual(self.p1.sha256, restored['active'])
                self.assertEqual(V1, (Path(restored['content']) / SCENE).read_bytes())


if __name__ == '__main__':
    unittest.main()
