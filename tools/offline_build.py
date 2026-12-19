#!/usr/bin/env python3
"""Build the synthetic player or an isolated pinned native host from trusted local NuGet feeds."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def player_snapshot(work: Path) -> Path:
    # MSBuild resolves Godot.NET.Sdk from the project's ancestors before
    # restore reads --configfile. Keep both projects under the local config.
    target = work / 'player-source'
    tracked = subprocess.check_output(
        ['git', 'ls-files', '-z', '--', 'apps/player', 'packages/runtime',
         'integrations/gemuera/WaitCheckpointStore.cs'], cwd=ROOT)
    for entry in tracked.split(b'\0'):
        if not entry:
            continue
        relative = Path(entry.decode('utf-8'))
        source = ROOT / relative
        if source.is_symlink() or not source.resolve(strict=True).is_relative_to(ROOT):
            raise ValueError(f'Expected local project file: {relative}')
        (target / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target / relative)
    return target / 'apps/player/EraTW.Next.Player.csproj'


def native_snapshot(source: Path, work: Path) -> Path:
    """Take committed inputs only. The source checkout may contain someone's overlay."""
    pin = json.loads((ROOT / 'tools/candidates.lock.json').read_text('utf-8'))['repositories']['gemuera']['commit']
    git = ['git', '-C', str(source)]
    env = dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_NO_REPLACE_OBJECTS='1')
    head, git_dir = subprocess.check_output(
        [*git, 'rev-parse', 'HEAD', '--absolute-git-dir'], env=env, text=True).splitlines()
    if head != pin:
        raise ValueError(f'Expected gEmuera {pin}, got {head}')
    host = work / 'host'
    host.mkdir()
    with tempfile.TemporaryFile(dir=work) as archive:
        subprocess.run([*git, 'archive', '--format=zip', pin], env=env, stdout=archive, check=True)
        with zipfile.ZipFile(archive) as files:
            files.extractall(host)
    # compose reads HEAD and original blobs with git, but writes only into its target.
    # Scope this view to the compose process, never dotnet or the calling shell.
    subprocess.run([sys.executable, str(ROOT / 'tools/compose_gemuera.py'), str(host)],
                   env=dict(env, GIT_DIR=git_dir, GIT_WORK_TREE=str(host)), check=True)
    return host / 'gemuera-c#.csproj'


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', action='append', type=Path, required=True,
                        help='Trusted local NuGet feed or populated packages folder; repeat for additional feeds.')
    parser.add_argument('--upstream', type=Path,
                        help='Read the pinned gEmuera Git checkout instead of building apps/player.')
    parser.add_argument('--dotnet', default='dotnet', help='SDK executable (native: 9, player: 10).')
    args = parser.parse_args()
    executable = shutil.which(args.dotnet)
    if not executable:
        parser.error('dotnet not found; select the required SDK with --dotnet.')
    dotnet = str(Path(executable).absolute())
    config = ET.Element('configuration')
    feeds = ET.SubElement(config, 'packageSources')
    ET.SubElement(feeds, 'clear')
    for index, source in enumerate(args.source):
        if (str(source).startswith(('\\\\', '//')) or not source.is_dir()
                or str(source.resolve()).startswith(('\\\\', '//'))):
            parser.error('--source must be an existing local directory.')
        ET.SubElement(feeds, 'add', key=f'local{index}', value=str(source.resolve()))

    local = ROOT / '.local'
    local.mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix='b05-', dir=local))
    print(f'Build workspace: {work}', flush=True)
    if args.upstream:
        # Same selection as native-integration.yml; do not write global.json to the source.
        sdk = {'version': '9.0.100', 'rollForward': 'latestFeature', 'allowPrerelease': False}
        (work / 'global.json').write_text(json.dumps({'sdk': sdk}), encoding='utf-8')
    else:
        sdk = json.loads((ROOT / 'global.json').read_text('utf-8'))['sdk']
    settings = work / 'NuGet.Config'
    ET.ElementTree(config).write(settings, encoding='utf-8', xml_declaration=True)
    env = dict(os.environ, NUGET_PACKAGES=str(work / 'packages'), DOTNET_CLI_TELEMETRY_OPTOUT='1',
               DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE='true')
    actual = subprocess.check_output([dotnet, '--version'], cwd=work, env=env, text=True).strip()
    if actual.split('.')[:2] != sdk['version'].split('.')[:2]:
        parser.error(f"Expected compatible SDK for {sdk['version']}, got {actual}")
    project = (native_snapshot(args.upstream.resolve(strict=True), work) if args.upstream
               else player_snapshot(work))
    print(f'{project.name}: .NET SDK {actual}, project SDK {ET.parse(project).getroot().get("Sdk")}', flush=True)
    subprocess.run([dotnet, 'restore', str(project), '--configfile', str(settings)],
                   cwd=work, env=env, check=True)
    subprocess.run([dotnet, 'build', str(project), '-c', 'Debug', '--no-restore'],
                   cwd=work, env=env, check=True)
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError, subprocess.CalledProcessError, zipfile.BadZipFile) as error:
        print(f'Offline build failed: {error}', file=sys.stderr)
        raise SystemExit(1)
