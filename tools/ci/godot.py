#!/usr/bin/env python3
"""Install a pinned official Godot Mono release and run genuine headless tests.

Network/download operations run only when explicitly invoking install. Nothing
is executed from an uploaded game package. No fonts or upstream assets published.
"""
from __future__ import annotations
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import tempfile
import urllib.request
import zipfile

VERSION = '4.7-stable'
# Official release assets 451178653 / 451178184, verified 2026-12-12.
# Update these pins deliberately when upgrading; do not fetch a moving digest
# on every CI job (unauthenticated metadata calls hit shared-runner rate limits).
DIGESTS = {
    'win64': '73087f2ef4940be2c0bff358280053912182aca82b85891d6e42d9ebc5c26880',
    'linux_x86_64': '69e855001e34b108eb8124ff1eae8445026b2a30a83b6e6314f705ae963d0fe1',
}


def install() -> Path:
    suffix = 'win64' if platform.system() == 'Windows' else 'linux_x86_64'
    name = f'Godot_v{VERSION}_mono_{suffix}.zip'
    expected = DIGESTS[suffix]
    folder = Path(tempfile.mkdtemp(prefix='eratw-godot-'))
    archive = folder / name
    url = f'https://github.com/godotengine/godot-builds/releases/download/{VERSION}/{name}'
    with urllib.request.urlopen(url, timeout=120) as response, archive.open('wb') as out:
        while block := response.read(1024 * 1024):
            out.write(block)
    with archive.open('rb') as stream:
        actual = hashlib.file_digest(stream, 'sha256').hexdigest()
    if actual != expected:
        raise RuntimeError('Godot release checksum mismatch.')
    with zipfile.ZipFile(archive) as source:
        for member in source.infolist():
            target = (folder / member.filename).resolve()
            if not target.is_relative_to(folder.resolve()):
                raise RuntimeError('Asset archive contains a traversal path.')
        source.extractall(folder)
    pattern = '*_console.exe' if suffix == 'win64' else f'Godot_v{VERSION}_mono_linux.x86_64'
    candidates = list(folder.rglob(pattern))
    if len(candidates) != 1:
        raise RuntimeError(f'Expected one executable, got {[str(p) for p in candidates]}')
    executable = candidates[0]
    if suffix != 'win64':
        executable.chmod(0o755)
    print(json.dumps({'asset': name, 'sha256': actual, 'executable': str(executable)}))
    subprocess.run([str(executable), '--version'], check=True, timeout=30)
    if environment := os.environ.get('GITHUB_ENV'):
        with open(environment, 'a', encoding='utf-8') as out:
            out.write(f'GODOT_BIN={executable}\n')
    return executable


@contextmanager
def import_environment():
    # The upstream Android preset makes Godot poll `adb devices` even during
    # a desktop import. A spawned server can retain the project directory and
    # keep the Windows console job alive. Isolate only this editor child;
    # preserve the wrapper's full exit/cleanup checks and the normal game env.
    if os.name != 'nt':
        yield None
        return
    with tempfile.TemporaryDirectory(prefix='godot-desktop-import-') as empty_sdk:
        print('GODOT_IMPORT: isolated Android SDK discovery for Windows desktop', flush=True)
        yield dict(os.environ, ANDROID_HOME=empty_sdk, ANDROID_SDK_ROOT=empty_sdk)


def validate_smoke(result: subprocess.CompletedProcess[str]) -> None:
    result.check_returncode()
    lines = (result.stdout + "\n" + result.stderr).splitlines()
    for line in lines:
        message = line.lstrip().lower()
        if (message.startswith(("error:", "script error:", "unhandled exception")) or
                (line.startswith("ERATW_") and ":FAIL" in line)):
            raise RuntimeError("Godot test reported an error: " + line)
    if sum(line.startswith("ERATW_PLAYER_SMOKE:PASS ") for line in result.stdout.splitlines()) != 1:
        raise RuntimeError("Expected exactly one player success marker.")


def smoke(project: Path) -> None:
    executable = os.environ.get('GODOT_BIN')
    if not executable:
        raise RuntimeError('Set GODOT_BIN to the verified Mono executable.')
    # Imports are necessary even headless; building C# alone does not import scenes.
    with import_environment() as env:
        subprocess.run([executable, '--headless', '--path', str(project), '--editor', '--import', '--quit'],
                       check=True, timeout=180, env=env)
    result = subprocess.run([executable, '--headless', '--path', str(project), '--', '--self-test'],
                            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=90)
    print(result.stdout)
    print(result.stderr)
    validate_smoke(result)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['install', 'smoke'])
    parser.add_argument('--project', type=Path, default=Path('apps/player'))
    args = parser.parse_args()
    if args.command == 'install':
        install()
    else:
        smoke(args.project)


if __name__ == '__main__':
    main()
