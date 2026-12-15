"""Q03 T05 Mock (not ERB): build apps/player Debug, set GODOT_BIN to verified
Godot 4.7 Mono, then run python -B tools/verify_lantern.py. No GUI or capture.
"""
import hashlib
import os
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    project = ROOT / 'apps/player'
    fixture = ROOT / 'tests/fixtures/synthetic/t05-riverside-lantern.md'
    paragraph, = (line[2:] for line in fixture.read_text('utf-8').splitlines() if line.startswith('> '))
    digest = hashlib.sha256(paragraph.encode()).hexdigest()
    command = [os.environ['GODOT_BIN'], '--headless', '--path', str(project)]
    subprocess.run([*command, '--editor', '--import', '--quit'], check=True, timeout=180)
    # Each run waits for process termination, not just the scene's completion signal.
    for phase in ('unanswered', 'listen'):
        run = subprocess.run([*command, '--', '--self-test', '--q03', phase],
                             capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=30)
        print(run.stdout, run.stderr, sep='\n')
        run.check_returncode()
        lines = (run.stdout + '\n' + run.stderr).splitlines()
        if any(line.lstrip().lower().startswith(('error:', 'script error:', 'unhandled exception'))
               or ':FAIL' in line for line in lines):
            raise RuntimeError(f'{phase}: Godot reported an error')
        markers = [line for line in run.stdout.splitlines() if line.startswith('ERATW_Q03:')]
        if markers != [f'ERATW_Q03:{phase} {digest}']:
            raise RuntimeError(f'{phase}: missing, duplicate or mismatched result / original paragraph')
    print('Q03 T05 Mock: M05 layout and M07 two-process restart PASS')


if __name__ == '__main__':
    main()
