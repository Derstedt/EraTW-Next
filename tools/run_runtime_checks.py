#!/usr/bin/env python3
"""Real Godot/ERB execution, enhancement-off comparison and busy/full-queue stop."""
from pathlib import Path
import argparse
import hashlib
import json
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
    directory = ROOT / '.local/godot-sdk'; directory.mkdir(parents=True, exist_ok=True)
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
        output += '\nPROCESS_TIMEOUT\n'; code = 124
    (REPORTS / name).write_text(output, encoding='utf-8')
    selected = [line for line in output.splitlines() if any(key in line for key in ('NEXT_', 'ERROR:', 'Exception', 'PROCESS_TIMEOUT'))]
    print('\n'.join(selected[-80:]))
    return code, output

def scenario(godot, name, fixture_name, scene, marker, extra=()):
    fixture = ROOT / '.local' / ('test-' + name)
    if fixture.exists(): shutil.rmtree(fixture)
    shutil.copytree(ROOT / 'tests/fixtures' / fixture_name, fixture)
    (fixture / 'resources').mkdir(exist_ok=True)
    command = [godot, '--headless', '--path', PLAYER, '--scene', 'res://next/tests/' + scene, '--',
        '--next-game=' + str(fixture), '--next-profile=snake', '--next-report=' + str(REPORTS / (name + '.json')), *extra]
    code, output = capture(command, name + '.log', 90)
    # Only our synthetic test game is eligible for public log artifacts.
    for log in fixture.rglob('*.log'):
        shutil.copy2(log, REPORTS / (name + '-' + log.name))
        if code: print('GAME_LOG', log.name, log.read_text(encoding='utf-8', errors='replace')[-6000:])
    if code or marker not in output:
        raise RuntimeError(name + ' failed; inspect artifacts/runtime/' + name + '.log')
    return json.loads((REPORTS / (name + '.json')).read_text(encoding='utf-8'))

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
        run(godot, '--version')
        code, _ = capture([godot, '--headless', '--path', PLAYER, '--editor', '--import'], 'import.log', 120)
        if code: raise SystemExit('Godot import failed; see import.log')
        enhanced = scenario(godot, 'enhanced', 'runtime-game', 'NextScenario.tscn', 'NEXT_SCENARIO_PASSED')
        reference = scenario(godot, 'reference', 'runtime-game', 'NextScenario.tscn', 'NEXT_SCENARIO_PASSED', ['--next-reference=true'])
        if len(reference['markers'][0]) != 7 or any(markers != reference['markers'][0] for markers in enhanced['markers']):
            raise SystemExit('Enhancement-on/off semantic marker comparison failed.')
        comparison = {'result': 'passed', 'comparedMarkers': reference['markers'][0],
            'scope': 'same pinned legacy engine, enhancement on versus off; not an independent Skia oracle'}
        (REPORTS / 'comparison.json').write_text(json.dumps(comparison, ensure_ascii=False, indent=2), encoding='utf-8')
        print('NEXT_COMPARISON_PASSED', json.dumps(comparison, ensure_ascii=False))
        scenario(godot, 'stress', 'runtime-stress', 'NextStress.tscn', 'NEXT_STRESS_PASSED')
