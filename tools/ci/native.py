#!/usr/bin/env python3
"""Execute the native interpreter before and after editing through the public authoring CLI.

Only the repository's original neutral fixture is copied and edited here. This
is an end-to-end integration test, not a general untrusted-code sandbox.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import struct
import zlib

if __package__:
    from .godot import import_environment
else:  # python tools/ci/native.py
    from godot import import_environment

OWN_ROOT = Path(__file__).resolve().parents[2]


def author(workspace: Path, request: dict, *, write: bool = False) -> dict:
    command = [sys.executable, '-m', 'tools.authoring', '--workspace', str(workspace)]
    if write:
        command.append('--allow-write')
    response = subprocess.run(command, input=json.dumps(request, ensure_ascii=False),
                              cwd=OWN_ROOT, capture_output=True, text=True, encoding='utf-8', timeout=30)
    response.check_returncode()
    parsed = json.loads(response.stdout)
    if not parsed['ok']:
        raise RuntimeError(parsed['error'])
    return parsed['result']


def validate_run(result: subprocess.CompletedProcess[str]) -> dict:
    """Require successful execution AND clean shutdown, including late errors."""
    result.check_returncode()
    lines = (result.stdout + "\n" + result.stderr).splitlines()
    for line in lines:
        diagnostic = line.lstrip().lower()
        if (diagnostic.startswith(("error:", "script error:", "unhandled exception")) or
                (line.startswith("ERATW_") and ":FAIL" in line)):
            raise RuntimeError("Native runtime reported an error: " + line)

    records = {}
    for stage in ("JOURNAL", "SMOKE", "SHUTDOWN"):
        prefix = f"ERATW_NATIVE_{stage}:PASS "
        matches = [line[len(prefix):] for line in result.stdout.splitlines() if line.startswith(prefix)]
        if len(matches) != 1:
            raise RuntimeError(f"Expected exactly one {stage} success marker, got {len(matches)}.")
        record = json.loads(matches[0])
        if not isinstance(record, dict):
            raise RuntimeError(f"{stage} success payload must be an object.")
        records[stage] = record
    if any(records["SHUTDOWN"].get(key) is not True
           for key in ("nativeStopped", "processingStopped", "readerReleased")):
        raise RuntimeError("Native shutdown did not release all owned resources.")
    return records["SMOKE"]


def write_backdrop_probe(root: Path) -> tuple[Path, Path]:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    for name, color, size in (("a.png", bytes.fromhex("c0382c"), (160, 120)),
                              ("b.png", bytes.fromhex("245ca0"), (64, 192))):
        width, height = size
        scanlines = (b"\x00" + color * width) * height
        (root / name).write_bytes(b"\x89PNG\r\n\x1a\n" +
                                  chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) +
                                  chunk(b"IDAT", zlib.compress(scanlines)) + chunk(b"IEND", b""))
    profile = root / "backdrops.json"
    profile.write_text(json.dumps({"observation": "fixture_scene", "scenes": {"0": "a.png", "10": "b.png", "30": "missing.png"}}),
                       encoding="utf-8")
    watch = root / "watch.json"
    watch.write_text(json.dumps([{"Key": "master", "Variable": "MASTER", "Indices": [0]},
                                 {"Key": "fixture_scene", "Variable": "FLAG", "Indices": [0]}]), encoding="utf-8")
    return profile, watch


def execute(executable: str, project: Path, game: Path, expected: str,
            appearance: Path, appearance_mode: str) -> dict:
    with tempfile.TemporaryDirectory(prefix="eratw-backdrop-probe-") as assets:
        profile, watch = write_backdrop_probe(Path(assets))
        result = subprocess.run([
            executable, '--headless', '--path', str(project), 'res://Next/NextWorkbench.tscn',
            '--', '--next-self-test', '--game-root=' + str(game), '--expected-welcome=' + expected,
            '--next-watch=' + str(watch), '--next-background-map=' + str(profile),
            '--next-appearance-test-file=' + str(appearance), '--next-appearance-test-mode=' + appearance_mode
        ], cwd=project, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=150)
    print(result.stdout)
    print(result.stderr)
    smoke = validate_run(result)
    marker = f'ERATW_APPEARANCE_DEFAULT:PASS mode={appearance_mode} sameVM=true'
    if result.stdout.splitlines().count(marker) != 1:
        raise RuntimeError(f'Missing appearance acceptance evidence for {appearance_mode}.')
    if result.stdout.splitlines().count(
            'ERATW_APPEARANCE_KEYS:PASS compact=true forward=true reverse=true escape=true sameVM=true') != 1:
        raise RuntimeError('Missing keyboard-only appearance acceptance evidence.')
    if result.stdout.splitlines().count(
            'ERATW_SHORT_READING:PASS passage=true action=true input=true reflow=true sameVM=true') != 1:
        raise RuntimeError('Missing short-window reading acceptance evidence.')
    if sum(line.startswith('ERATW_SHORT_WIDE_READING:PASS ') for line in result.stdout.splitlines()) != 1:
        raise RuntimeError('Missing short-wide reading acceptance evidence.')
    if result.stdout.splitlines().count(
            'ERATW_READING_TOOLBAR:PASS order=true compact=true sameVM=true') != 1:
        raise RuntimeError('Missing compact reading toolbar acceptance evidence.')
    if result.stdout.splitlines().count(
            'ERATW_SHORT_APPEARANCE:PASS sample=true actions=true theme=true sameVM=true') != 1:
        raise RuntimeError('Missing short-window appearance preview acceptance evidence.')
    if result.stdout.splitlines().count(
            'ERATW_ACTION_PAGING:PASS scroll=true focus=true sameWait=true selected=117') != 1:
        raise RuntimeError('Missing paged action keyboard acceptance evidence.')
    if result.stdout.splitlines().count(
            'ERATW_ACTION_CONTINUATION:PASS fullLabel=true sameValues=true nativeLines=true selected=131') != 1:
        raise RuntimeError('Missing native choice continuation acceptance evidence.')
    if result.stdout.splitlines().count(
            'ERATW_WIDE_MEASURE:PASS normal=true large=true restore=true sameVM=true') != 1:
        raise RuntimeError('Missing wide reading measure acceptance evidence.')
    for size in (23, 36):
        marker = f'ERATW_TALL_CHOICE_KEYS:PASS px={size} scroll=true focus=true sameVM=true'
        if result.stdout.splitlines().count(marker) != 1:
            raise RuntimeError(f'Missing keyboard reading of a tall choice at {size} px.')
        story = f'ERATW_STORY_KEYS:PASS px={size} tab=true scroll=true sameVM=true'
        if result.stdout.splitlines().count(story) != 1:
            raise RuntimeError(f'Missing current passage keyboard reading at {size} px.')
    if result.stdout.splitlines().count(
            'ERATW_TIMED_CUE:PASS visible=true hidden=true sameVM=true nativeFallback=true') != 1:
        raise RuntimeError('Missing timed input cue acceptance evidence.')
    if result.stdout.splitlines().count(
            'ERATW_COMPACT_HISTORY:PASS fits=true escape=true return=true sameVM=true') != 1:
        raise RuntimeError('Missing compact history acceptance evidence.')
    if result.stdout.splitlines().count(
            'ERATW_CONTROLLER_RETURN:PASS history=true appearance=true sameVM=true') != 1:
        raise RuntimeError('Missing controller return from reading panels.')
    if result.stdout.splitlines().count(
            'ERATW_HISTORY_VIEWS:PASS narrative=true fullTrace=true samePage=true sameVM=true') != 1:
        raise RuntimeError('Missing history view acceptance evidence.')
    if result.stdout.splitlines().count(
            'ERATW_HISTORY_LATEST:PASS recent=true previous=true stable=true sameVM=true') != 1:
        raise RuntimeError('Missing history latest-page acceptance evidence.')
    for portrait in ("false", "true"):
        marker = f'ERATW_BACKDROP_COMPOSITION:PASS portrait={portrait} sameVM=true'
        if result.stdout.splitlines().count(marker) != 1:
            raise RuntimeError('Missing backdrop aspect-ratio acceptance evidence.')
    if result.stdout.splitlines().count(
            'ERATW_STAGE_CAPTION:PASS separate=true compact=true sameVM=true') != 1:
        raise RuntimeError('Missing stage caption layout acceptance evidence.')
    if result.stdout.splitlines().count(
            'ERATW_FALLBACK_ART:PASS compact=true ordinary=true sameVM=true') != 1:
        raise RuntimeError('Missing responsive fallback art acceptance evidence.')
    if result.stdout.splitlines().count(
            'ERATW_BACKDROP_STATUS:PASS short=true detail=true sameVM=true') != 1:
        raise RuntimeError('Missing concise backdrop status acceptance evidence.')
    if result.stdout.splitlines().count(
            'ERATW_INPUT_CONTEXT:PASS continue=true text=true number=true sameVM=true') != 1:
        raise RuntimeError('Missing current input context acceptance evidence.')
    return smoke


def exercise_startup_recovery(executable: str, project: Path, fixture: Path) -> None:
    """Rejected startup is inert; only unscoped launches can reselect a game."""
    with tempfile.TemporaryDirectory(prefix="eratw-startup-") as name:
        root = Path(name)
        invalid = root / "not-a-game"
        invalid.mkdir()
        reviewed_fixture = root / "original-fixture"
        shutil.copytree(fixture, reviewed_fixture)
        entry = [executable, "--headless", "--path", str(project), "res://Next/NextWorkbench.tscn",
                 "--", "--game-root=" + str(invalid)]
        def run_args(*options):
            return subprocess.run([*entry, *options], cwd=project, capture_output=True,
                                  text=True, encoding="utf-8", errors="replace", timeout=30)
        normal = run_args()
        if normal.returncode != 2 or "invalid_era_game_directory" not in normal.stderr:
            raise RuntimeError("Bare headless startup no longer returns the expected failure.")
        probe = "--next-startup-recovery-test=" + str(reviewed_fixture)
        recovery = run_args(probe)
        if recovery.returncode or "ERATW_STARTUP_RECOVERY:PASS invalidStillBlocked=true originalStarted=true" not in recovery.stdout:
            raise RuntimeError("The Godot directory-selection recovery did not reach the original VM.\n" +
                               recovery.stdout[-5000:] + recovery.stderr[-5000:])
        endpoint = root / "must-not-open.json"
        scoped = run_args(probe, "--next-control=" + str(endpoint))
        if scoped.returncode != 2 or endpoint.exists() or "ERATW_STARTUP_SCOPED:PASS noReselect=true noHost=true" not in scoped.stdout:
            raise RuntimeError("A scoped failed launch was allowed to carry configuration to another game.\n" +
                               scoped.stdout[-5000:] + scoped.stderr[-5000:])
        print("ERATW_STARTUP:PASS headlessFailure=true reselectOriginal=true scopedBlocked=true")


def run(project: Path) -> None:
    executable = os.environ['GODOT_BIN']
    project = project.resolve()
    with import_environment() as env:
        subprocess.run([executable, '--headless', '--path', str(project), '--editor', '--import', '--quit'],
                       cwd=project, check=True, timeout=240, env=env)
    # Each run gets a separate game directory. Saves/config cannot escape into a
    # user's installation or pollute the following preview's starting state.
    with tempfile.TemporaryDirectory(prefix='eratw-native-preview-') as temporary:
        baseline = Path(temporary) / 'baseline'
        edited = Path(temporary) / 'edited'
        fixture = project / 'Next/fixture'
        exercise_startup_recovery(executable, project, fixture)
        shutil.copytree(fixture, baseline)
        shutil.copytree(fixture, edited)
        appearance = Path(temporary) / 'preferences' / 'appearance.json'
        results = [execute(executable, project, baseline, 'NEXT_READY', appearance, 'write')]
        relative = 'ERB/MAIN.ERB'
        source = edited / relative
        original = source.read_bytes()
        document = author(edited, {'operation': 'read', 'path': relative})
        old = 'NEXT_READY'
        replacement = 'NEXT_READY_AUTHOR_早安🙂'
        start = original.index(old.encode('utf-8'))
        request = {'operation': 'propose', 'path': relative,
                   'expected_revision': document['revision'],
                   'edits': [{'start': start, 'end': start + len(old),
                              'expected': old, 'replacement': replacement}]}
        proposal = author(edited, request)
        if not proposal['changed'] or replacement not in proposal['diff']:
            raise AssertionError('Authoring proposal did not contain the reviewed edit.')
        request['operation'] = 'apply'
        applied = author(edited, request, write=True)
        if applied['revision'] != proposal['revision']:
            raise AssertionError('Applied source differs from the reviewed proposal.')
        results.append(execute(executable, project, edited, replacement, appearance, 'read'))
        author(edited, {'operation': 'restore', 'path': relative,
                       'expected_revision': applied['revision'],
                       'backup_revision': document['revision']}, write=True)
        if source.read_bytes() != original:
            raise AssertionError('Native preview source did not restore byte-for-byte.')
        records = author(edited, {'operation': 'recoveries', 'path': relative})
        if records['errors']:
            raise AssertionError('Recovery record enumeration failed: ' + str(records['errors']))
        record = next(item for item in records['records'] if item['recovery_id'] == applied['recovery_id'])
        if record['status'] != 'committed':
            raise AssertionError('Normal author write was not recorded as committed.')
        materials = {item['name']: item for item in record['materials']}
        selected = materials['proposal.bin']
        recovery_request = {'path': relative, 'recovery_id': record['recovery_id'],
                            'material': selected['name'], 'material_revision': selected['revision']}
        recovered_text = author(edited, {'operation': 'read_recovery', **recovery_request})
        if replacement not in recovered_text['text']:
            raise AssertionError('Reviewed recovery proposal lost the edited text.')
        recovered = author(edited, {'operation': 'recover', 'expected_revision': document['revision'],
                                    **recovery_request}, write=True)
        unsupported = Path(temporary) / 'unknown-appearance.json'
        unsupported.write_text('{"version":99,"palette":"future"}', encoding='utf-8')
        results.append(execute(executable, project, edited, replacement, unsupported, 'unknown'))
        legacy = Path(temporary) / 'legacy-appearance.json'
        legacy.write_text('{"version":1,"palette":"blue-hour"}', encoding='utf-8')
        results.append(execute(executable, project, edited, replacement, legacy, 'legacy'))
        malformed = Path(temporary) / 'malformed-appearance.json'
        malformed.write_text('{"version":2,"palette":"blue-hour","typeface":"cjk-serif",'
                             '"accent":null,"accent":"#222F3D"}', encoding='utf-8')
        results.append(execute(executable, project, edited, replacement, malformed, 'malformed'))
        displaced = materials[record['displaced']]
        author(edited, {'operation': 'recover', 'path': relative,
                       'expected_revision': recovered['revision'], 'recovery_id': record['recovery_id'],
                       'material': displaced['name'], 'material_revision': displaced['revision']}, write=True)
        if source.read_bytes() != original:
            raise AssertionError('Actual displaced source did not recover byte-for-byte.')
        print('ERATW_AUTHOR_NATIVE:PASS ' + json.dumps({
            'stages': ['read', 'propose', 'apply', 'real-VM-preview', 'restore',
                       'recoveries', 'read_recovery', 'recover-proposal',
                       'real-VM-recovered-preview', 'recover-displaced'],
            'sourceSha256': hashlib.sha256(original).hexdigest(), 'runs': results,
            'scope': 'original neutral fixture; not full private-game compatibility'
        }, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path)
    run(parser.parse_args().project)
