"""R2 acceptance: two original inputs, one production loader, real native cold saves.

Run as python -m tools.ci.n01_runtime --upstream .local/host-c --godot <Godot Mono>.
Only --packs-only stops at the compiler boundary. No private game or profile inputs.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from tools import run_player
from tools.n01 import launch
from tools.native_client import NativeClient

ROOT = run_player.ROOT
FIXTURE = ROOT / 'tests/fixtures/n01_runtime'


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def compile_pair(folder: Path) -> list[Path]:
    outputs, programs = [], []
    for kind in ('story', 'erb'):
        output = folder / (kind + '.json')
        source = FIXTURE / kind
        before = (source / ('garden.' + kind)).read_bytes()
        subprocess.run([sys.executable, '-B', '-m', 'tools.n01.pack', str(source), str(output),
                        *(['--drafts'] if kind == 'story' else [])], cwd=ROOT,
                       env=launch.clean_environment(), check=True)
        check((source / ('garden.' + kind)).read_bytes() == before, 'Author input changed')
        raw = output.read_bytes()
        launch._check_pack(raw)
        units = json.loads(raw)['units']
        check([u['name'] for u in units] == ['SYSTEM_TITLE', 'PLANT', 'SYSTEM_LOADEND', 'MORNING'],
              'Missing or reordered scenario labels')
        programs.append([[{k: v for k, v in op.items() if k != 'at'} for op in u['ops']] for u in units])
        outputs.append(output)
    check(programs[0] == programs[1], 'Story and ERB native operations differ')
    check({'save', 'load', 'input-int', 'wait', 'call'} <= {op['kind'] for ops in programs[0] for op in ops},
          'Incomplete exercise')
    return outputs


@contextmanager
def native(project, godot, folder, game, env, watch=None, *, bad_digest=False):
    endpoint, log = folder / 'endpoint.json', folder / 'host.log'
    options = ['--next-control=' + str(endpoint)]
    if watch:
        options.append('--next-watch=' + str(watch))
    command = run_player.host_command(project, godot, game, ['--headless'], options)
    with log.open('xb') as stream:
        process = subprocess.Popen(command, cwd=project, env=env, stdout=stream, stderr=subprocess.STDOUT)
    client = None
    try:
        deadline = time.monotonic() + 30
        while process.poll() is None and not endpoint.exists():
            if time.monotonic() >= deadline:
                raise TimeoutError('No native control endpoint')
            time.sleep(.04)
        if endpoint.exists() and process.poll() is None:
            client = NativeClient(endpoint)
        check(client is not None or bad_digest, 'Native host stopped before control started')
        yield process, client
        if process.poll() is None and client is not None:
            try:
                client.request('close')
            except OSError:
                pass  # Never retry an uncertain delivery; require actual exit below.
        code = process.wait(timeout=20)
        lines = log.read_text(encoding='utf-8', errors='replace').splitlines()
        if bad_digest:
            check(any('n01' in s.lower() and any(x in s.lower() for x in ('hash', 'digest', 'sha256', 'sha-256'))
                      for s in lines) and code != 0, 'Missing explicit native digest rejection')
        else:
            markers = [json.loads(s.split(':PASS ', 1)[1]) for s in lines if s.startswith('ERATW_NATIVE_SHUTDOWN:PASS ')]
            check(code == 0 and len(markers) == 1 and all(markers[0].get(k) is True for k in
                  ('nativeStopped', 'processingStopped', 'readerReleased')), 'Native shutdown failed')
            check(not any(s.lstrip().lower().startswith(('error:', 'script error:', 'unhandled exception'))
                          for s in lines), 'Native host emitted errors')
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=8)


def wait(host, text, function, kind, value=None, previous=None):
    process, client = host
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        check(process.poll() is None, 'Native host exited')
        frame = client.observe().get('frame')
        if frame:
            check(not frame.get('Error') and not frame.get('Ended'), 'Native failure before ' + text)
            if (frame['RequestId'] >= 0 and (previous is None or frame['RequestId'] != previous['RequestId'])
                    and frame['InputType'] == kind and frame['FunctionName'] == function):
                check(sum(text in line for line in frame['Lines']) == 1, 'Missing/duplicate ' + text)
                if value is not None:
                    values = frame['World']['Values']
                    check(len(values) == 1 and values[0]['Available'] and values[0]['Value'] == value,
                          'Unexpected observed FLAG:7 at ' + text)
                if previous:
                    receipt = frame['Receipt']
                    check(receipt and receipt['Outcome'] == 'handled' and all(receipt[k] == previous[k]
                          for k in ('SessionId', 'RequestId', 'Revision')), 'Missing consumption receipt')
                return frame
        time.sleep(.02)
    raise TimeoutError('Did not reach ' + text)


def send(host, frame, value):
    check(host[1].submit(frame, value).get('queued') is True, 'Native input not queued')


def exercise(host, load):
    title = wait(host, 'GARDEN_TITLE', 'SYSTEM_TITLE', 'IntValue', 0)
    send(host, title, '2' if load else '1')
    previous = title
    if not load:
        previous = wait(host, 'PLANTED:1', 'PLANT', 'EnterKey', 1, title)
        check(host[1].submit(title, '1').get('queued') is False, 'Stale input accepted')
        send(host, previous, '')
    ready = wait(host, 'MORNING:1', 'MORNING', 'IntValue', 1, previous)
    marker = 'RESTORED:1' if load else 'RETURNED:7:1'
    check(sum(marker in line for line in ready['Lines']) == 1, 'Wrong branch or return value')
    if load:
        check(not any('PLANTED:' in line for line in ready['Lines']), 'Replayed planting on load')
    send(host, ready, '3')
    after = wait(host, 'SPROUT:2', 'MORNING', 'EnterKey', 2, ready)
    return title['SessionId'], (after['FunctionName'], after['InputType'], after['World']['Values'])


def run(project, godot, folder, outputs):
    # Use only the project's authored non-script fixture, never a user's game.
    base = folder / 'base'
    (base / 'CSV').mkdir(parents=True)
    legacy = project / 'Next/fixture'
    shutil.copyfile(legacy / 'CSV/GAMEBASE.CSV', base / 'CSV/GAMEBASE.CSV')
    watch = folder / 'watch.json'
    watch.write_text('[{"Key":"garden","Variable":"FLAG","Indices":[7]}]', encoding='utf-8')
    store = folder / 'store'
    vaults = []
    sessions = set()
    for output in outputs:
        for load in (False, True):
            with launch.prepare(base, output, store) as selected:
                selected.verify()
                check(not any(p.suffix.lower() in {'.erb', '.erh', '.story'} for p in selected.game.rglob('*')),
                      'Source script inside launch root')
                check(bool(launch._slots(selected.game)) == load, 'Unexpected initial slot set')
                with native(project, godot, selected.game.parent, selected.game, selected.env, watch) as host:
                    identity, result = exercise(host, load)
                    check(identity not in sessions, 'Session reused across processes')
                    sessions.add(identity)
                slots = launch._slots(selected.game)
                check(len(slots) == 1 and Path(next(iter(slots))).name == 'save00.sav', 'Missing native slot 0')
                if load:
                    check(result == expected and slots == saved, 'Cold next action diverged or rewrote slot')
                else:
                    expected, saved = result, slots
                    vaults.append(selected.vault)
                selected.publish()
    check(vaults[0] != vaults[1], 'Different source packs shared a save partition')
    # Copy an actual original-fixture save generation across pack identities.
    wrong = folder / 'wrong'
    with launch.prepare(base, outputs[1], wrong) as target:
        foreign_vault = target.vault
    shutil.copytree(vaults[0], foreign_vault)
    try:
        with launch.prepare(base, outputs[1], wrong):
            raise AssertionError('Foreign native save admitted')
    except ValueError as error:
        check('Foreign' in str(error), 'Unexpected rejection of foreign save')
    with launch.prepare(base, outputs[0], store) as selected:
        env = dict(selected.env, ERATW_N01_SHA256='0' * 64)
        with native(project, godot, selected.game.parent, selected.game, env, watch, bad_digest=True) as host:
            if host[1] is not None:
                host[0].wait(timeout=12)  # A bad digest must not offer a playable session.
    # Independent legacy control. Only these four publicly authored files may enter it.
    old = folder / 'old'
    for name in ('CSV/GAMEBASE.CSV', 'ERB/MAIN.ERB', 'resources/NEXT_DUPLICATES.csv', 'resources/probe.png'):
        (old / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(legacy / name, old / name)
    env = launch.clean_environment()
    for key in ('APPDATA', 'LOCALAPPDATA', 'XDG_DATA_HOME', 'XDG_CONFIG_HOME', 'XDG_CACHE_HOME'):
        (folder / key).mkdir()
        env[key] = str(folder / key)
    with native(project, godot, folder, old, env) as host:
        ready = wait(host, 'NEXT_READY', 'NEXT_MENU', 'IntValue')
        send(host, ready, '10')
        wait(host, 'NEXT_STATE:10:', 'NEXT_MENU', 'IntValue', previous=ready)
    print('N01_RUNTIME:PASS two packs, four fresh sessions, cold restore, foreign save, digest rejection, legacy')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--upstream', type=Path)
    parser.add_argument('--godot', default=os.environ.get('GODOT_BIN'))
    parser.add_argument('--packs-only', action='store_true')
    args = parser.parse_args()
    if not args.packs_only and (not args.upstream or not args.godot or not shutil.which(args.godot)):
        parser.error('Supply --upstream and a trusted Godot Mono via --godot or GODOT_BIN')
    if not (ROOT / 'tools/n01/pack.py').is_file():
        parser.error('N01 native pack compiler is unavailable')
    with tempfile.TemporaryDirectory(prefix='n01-original-') as tmp:
        folder = Path(tmp)
        outputs = compile_pair(folder)
        if args.packs_only:
            print('N01_PACK_PAIR:PASS (no host)')
            return
        project = args.upstream.resolve(strict=True)
        with launch.exclusive(project / '.next-player.lock'):
            run_player.build_host(project, shutil.which(args.godot), 'dotnet', native_pack=True)
            run(project, shutil.which(args.godot), folder, outputs)


if __name__ == '__main__':
    main()
