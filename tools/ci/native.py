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


def execute(executable: str, project: Path, game: Path, expected: str) -> dict:
    result = subprocess.run([
        executable, '--headless', '--path', str(project), 'res://Next/NextWorkbench.tscn',
        '--', '--next-self-test', '--game-root=' + str(game), '--expected-welcome=' + expected
    ], cwd=project, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=150)
    print(result.stdout)
    print(result.stderr)
    return validate_run(result)


def run(project: Path) -> None:
    executable = os.environ['GODOT_BIN']
    project = project.resolve()
    subprocess.run([executable, '--headless', '--path', str(project), '--editor', '--import', '--quit'],
                   cwd=project, check=True, timeout=240)
    # Each run gets a separate game directory. Saves/config cannot escape into a
    # user's installation or pollute the following preview's starting state.
    with tempfile.TemporaryDirectory(prefix='eratw-native-preview-') as temporary:
        baseline = Path(temporary) / 'baseline'
        edited = Path(temporary) / 'edited'
        fixture = project / 'Next/fixture'
        shutil.copytree(fixture, baseline)
        shutil.copytree(fixture, edited)
        results = [execute(executable, project, baseline, 'NEXT_READY')]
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
        results.append(execute(executable, project, edited, replacement))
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
        results.append(execute(executable, project, edited, replacement))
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
