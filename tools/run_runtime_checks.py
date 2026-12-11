#!/usr/bin/env python3
"""Build/execute the actual Godot/ERB host with an isolated, original test game."""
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
REPORTS = ROOT / 'artifacts/runtime'

def install_ci_godot():
    if not (os.environ.get('CI') and os.name == 'posix'):
        raise RuntimeError('Automatic SDK download is limited to CI Linux; pass --godot locally.')
    directory = ROOT / '.local/godot-sdk'
    directory.mkdir(parents=True, exist_ok=True)
    archive = directory / 'godot.zip'
    if not archive.exists(): urllib.request.urlretrieve(GODOT_URL, archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != GODOT_SHA256:
        raise RuntimeError('Godot SDK digest mismatch; do not execute it.')
    with zipfile.ZipFile(archive) as package: package.extractall(directory)
    executable = directory / 'Godot_v4.7-stable_mono_linux_x86_64/Godot_v4.7-stable_mono_linux.x86_64'
    executable.chmod(0o755)
    return executable

def capture(command, name, timeout):
    print('+', *map(str, command), flush=True)
    try:
        result = subprocess.run(list(map(str, command)), text=True, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, timeout=timeout)
        output, code = result.stdout, result.returncode
    except subprocess.TimeoutExpired as error:
        raw = error.stdout or b''
        output = raw.decode('utf-8', errors='replace') if isinstance(raw, bytes) else raw
        output += '\nPROCESS_TIMEOUT\n'
        code = 124
    (REPORTS / name).write_text(output, encoding='utf-8')
    if name == 'godot.log':
        print('\n'.join(line for line in output.splitlines() if any(key in line for key in ('NEXT_', 'ERROR:', 'Exception', '[LOAD]', 'LEGACY_'))))
    else:
        print('\n'.join(output.splitlines()[-12:]))
    return code, output

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--godot', type=Path)
    parser.add_argument('--build-only', action='store_true')
    args = parser.parse_args()
    compose()
    shutil.copytree(ROOT / 'tests/godot', PLAYER / 'next/tests', dirs_exist_ok=True)
    run('dotnet', 'build', PLAYER / LOCK['project'], '-c', 'Debug', '-v', 'minimal')
    if not args.build_only:
        godot = args.godot or install_ci_godot()
        REPORTS.mkdir(parents=True, exist_ok=True)
        config = PLAYER / 'config.toml'
        settings = config.read_text(encoding='utf-8')
        config.write_text(settings.replace('level = "warn"', 'level = "info"').replace('file_sink = false', 'file_sink = true'), encoding='utf-8')
        run(godot, '--version')
        code, _ = capture([godot, '--headless', '--path', PLAYER, '--editor', '--import'], 'import.log', 120)
        if code: raise SystemExit('Godot import failed; see import.log')
        fixture = ROOT / '.local/runtime-game'
        if fixture.exists(): shutil.rmtree(fixture)
        shutil.copytree(ROOT / 'tests/fixtures/runtime-game', fixture)
        (fixture / 'resources').mkdir(exist_ok=True)
        code, output = capture([godot, '--headless', '--path', PLAYER, '--scene', 'res://next/tests/NextScenario.tscn', '--',
            '--next-game=' + str(fixture), '--next-profile=snake', '--next-report=' + str(REPORTS / 'scenario.json')], 'godot.log', 90)
        for log in fixture.rglob('*.log'):
            text = log.read_text(encoding='utf-8', errors='replace')
            print('GAME_LOG', log.name, '\n', text[-10000:])
        data = Path.home() / '.local/share/godot/app_userdata'
        if data.exists():
            for log in data.rglob('gemuera_runtime_*.log'):
                print('RUNTIME_LOG', log.name, '\n', log.read_text(encoding='utf-8', errors='replace')[-16000:])
        if code != 0 or 'NEXT_SCENARIO_PASSED' not in output:
            raise SystemExit('Real runtime scenario failed; inspect artifacts/runtime/godot.log.')
