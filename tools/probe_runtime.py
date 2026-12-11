#!/usr/bin/env python3
"""Read/build the pinned public runtime; never run user-uploaded executables."""
from pathlib import Path
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
LOCK = json.loads((ROOT / 'integrations/gemuera/upstream.json').read_text(encoding='utf-8'))
DEST = ROOT / '.local/upstream/gemuera'


def run(*args, cwd=ROOT):
    print('+', *map(str, args), flush=True)
    subprocess.run(list(map(str, args)), cwd=cwd, check=True)


def prepare():
    if not DEST.exists():
        DEST.mkdir(parents=True)
        run('git', 'init', DEST)
        run('git', 'fetch', '--depth=1', LOCK['repository'], LOCK['commit'], cwd=DEST)
        run('git', 'checkout', '--detach', 'FETCH_HEAD', cwd=DEST)
    actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=DEST, text=True).strip()
    if actual != LOCK['commit']:
        raise RuntimeError('Unexpected upstream checkout: ' + actual)
    return DEST


def context(path, needle, before=8, after=80):
    if not path.exists():
        print('ABSENT', path.relative_to(DEST)); return
    lines = path.read_text(encoding='utf-8-sig').splitlines()
    for i, line in enumerate(lines):
        if needle in line:
            print('\nSOURCE', path.relative_to(DEST), 'at', i+1, flush=True)
            for j in range(max(0, i-before), min(len(lines), i+after)):
                print(f'{j+1}: {lines[j]}')
            break


if __name__ == '__main__':
    prepare()
    print('NOTICE PATHS', [str(p.relative_to(DEST)) for p in DEST.rglob('*') if p.is_file() and ('licens' in p.name.lower())][:70])
    for rel, needle, after in [
        ('Scripts/Emuera/GameView/EmueraConsole.cs', 'public void WaitInput', 130),
        ('Scripts/Emuera/GameView/EmueraConsole.cs', 'GetDisplayLines', 60),
        ('Scripts/EmueraMain.cs', 'override void _Ready', 100),
        ('Scripts/EmueraMain.cs', 'override void _ExitTree', 45),
        ('Scripts/FirstWindow.cs', 'legacy-runner', 80),
        ('Scripts/EmueraThread.cs', 'while(running)', 100),
    ]:
        context(DEST/rel, needle, after=after)
    print('FIXTURE PATHS', [str(p.relative_to(DEST)) for p in (DEST/'Fixtures').rglob('*') if p.is_file()][:100])
    print('RUNNER PATHS', [str(p.relative_to(DEST)) for p in DEST.rglob('*') if p.is_file() and ('LegacyRunner' in str(p) or 'legacy-runner' in str(p))][:100])
    if '--build' in sys.argv:
        run('dotnet', 'build', DEST/LOCK['project'], '-c', 'Debug', '-v', 'minimal', '-p:WarningLevel=0')
