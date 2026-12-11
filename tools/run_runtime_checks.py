#!/usr/bin/env python3
"""Build and execute the real Godot/ERB integration in an isolated synthetic game copy."""
from pathlib import Path
import argparse
import hashlib
import os
import shutil
import subprocess
import urllib.request
import zipfile
from compose_player import compose, PLAYER
from probe_runtime import ROOT, LOCK, run

GODOT_URL = 'https://github.com/godotengine/godot-builds/releases/download/4.7-stable/Godot_v4.7-stable_mono_linux_x86_64.zip'
GODOT_SHA256 = '69e855001e34b108eb8124ff1eae8445026b2a30a83b6e6314f705ae963d0fe1'

def install_ci_godot():
    if not (os.environ.get('CI') and os.name == 'posix'):
        raise RuntimeError('Automatic SDK download is limited to CI Linux; pass --godot on your machine.')
    directory = ROOT / '.local/godot-sdk'
    directory.mkdir(parents=True, exist_ok=True)
    archive = directory / 'godot.zip'
    if not archive.exists():
        urllib.request.urlretrieve(GODOT_URL, archive)
    actual = hashlib.sha256(archive.read_bytes()).hexdigest()
    if actual != GODOT_SHA256:
        raise RuntimeError('Godot SDK digest mismatch; do not execute it.')
    with zipfile.ZipFile(archive) as package:
        package.extractall(directory)
    executable = directory / 'Godot_v4.7-stable_mono_linux_x86_64/Godot_v4.7-stable_mono_linux.x86_64'
    executable.chmod(0o755)
    return executable

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--godot', type=Path)
    parser.add_argument('--build-only', action='store_true')
    args = parser.parse_args()
    compose()
    tests = PLAYER / 'next/tests'
    shutil.copytree(ROOT / 'tests/godot', tests, dirs_exist_ok=True)
    run('dotnet', 'build', PLAYER / LOCK['project'], '-c', 'Debug', '-v', 'minimal')
    if not args.build_only:
        godot = args.godot or install_ci_godot()
        run(godot, '--version')
        subprocess.run([str(godot), '--headless', '--path', str(PLAYER), '--editor', '--import'], check=True, timeout=120)
        # Keep fixture writes/saves out of the source tree. The test restarts within this sandbox.
        fixture = ROOT / '.local/runtime-game'
        if fixture.exists(): shutil.rmtree(fixture)
        shutil.copytree(ROOT / 'tests/fixtures/runtime-game', fixture)
        (fixture / 'resources').mkdir(exist_ok=True)
        reports = ROOT / 'artifacts/runtime'
        reports.mkdir(parents=True, exist_ok=True)
        command = [str(godot), '--headless', '--path', str(PLAYER), '--scene', 'res://next/tests/NextScenario.tscn', '--',
            '--next-game=' + str(fixture), '--next-profile=snake', '--next-report=' + str(reports / 'scenario.json')]
        print('+', *command, flush=True)
        completed = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
        print(completed.stdout)
        (reports / 'godot.log').write_text(completed.stdout, encoding='utf-8')
        if completed.returncode != 0 or 'NEXT_SCENARIO_PASSED' not in completed.stdout:
            raise SystemExit('Real runtime scenario failed; inspect artifacts/runtime/godot.log.')
