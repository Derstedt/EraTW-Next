#!/usr/bin/env python3
"""Install a pinned official Godot Mono release and run genuine headless tests.

Network/download operations run only when explicitly invoking install. Nothing
is executed from an uploaded game package. No fonts or upstream assets published.
"""
from __future__ import annotations
import argparse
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
RELEASE_API = f'https://api.github.com/repos/godotengine/godot-builds/releases/tags/{VERSION}'


def install() -> Path:
    suffix = 'win64' if platform.system() == 'Windows' else 'linux_x86_64'
    name = f'Godot_v{VERSION}_mono_{suffix}.zip'
    request = urllib.request.Request(RELEASE_API, headers={'User-Agent': 'EraTW-Next-CI'})
    with urllib.request.urlopen(request, timeout=60) as response:
        release = json.load(response)
    asset = next(a for a in release['assets'] if a['name'] == name)
    digest = asset.get('digest', '')
    if not digest.startswith('sha256:'):
        raise RuntimeError('Official release has no SHA256 digest; refusing unverified installation.')
    folder = Path(tempfile.mkdtemp(prefix='eratw-godot-'))
    archive = folder / name
    url = asset['browser_download_url']
    expected_prefix = f'https://github.com/godotengine/godot-builds/releases/download/{VERSION}/'
    if not url.startswith(expected_prefix):
        raise RuntimeError('Unexpected official asset URL.')
    with urllib.request.urlopen(url, timeout=120) as response, archive.open('wb') as out:
        while block := response.read(1024 * 1024):
            out.write(block)
    actual = hashlib.file_digest(archive.open('rb'), 'sha256').hexdigest()
    if actual != digest.split(':', 1)[1]:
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


def smoke(project: Path) -> None:
    executable = os.environ.get('GODOT_BIN')
    if not executable:
        raise RuntimeError('Set GODOT_BIN to the verified Mono executable.')
    # Imports are necessary even headless; building C# alone does not import scenes.
    subprocess.run([executable, '--headless', '--path', str(project), '--editor', '--import', '--quit'],
                   check=True, timeout=180)
    result = subprocess.run([executable, '--headless', '--path', str(project), '--', '--self-test'],
                            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=90)
    print(result.stdout)
    print(result.stderr)
    result.check_returncode()
    if 'ERATW_PLAYER_SMOKE:PASS' not in result.stdout:
        raise RuntimeError('Engine exited without the integration-test success marker.')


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
