#!/usr/bin/env python3
"""Run the compiled native integration, not a mocked interpreter."""
from __future__ import annotations
import argparse
import os
from pathlib import Path
import subprocess


def run(project: Path) -> None:
    executable = os.environ['GODOT_BIN']
    project = project.resolve()
    subprocess.run([executable, '--headless', '--path', str(project), '--editor', '--import', '--quit'],
                   cwd=project, check=True, timeout=240)
    result = subprocess.run([
        executable, '--headless', '--path', str(project), 'res://Next/NextWorkbench.tscn',
        '--', '--next-self-test', '--game-root=' + str(project / 'Next/fixture')
    ], cwd=project, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=150)
    print(result.stdout)
    print(result.stderr)
    result.check_returncode()
    if 'ERATW_NATIVE_SMOKE:PASS' not in result.stdout:
        raise RuntimeError('Native engine did not report successful integration.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path)
    run(parser.parse_args().project)
