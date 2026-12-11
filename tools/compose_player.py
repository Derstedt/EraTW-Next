#!/usr/bin/env python3
"""Compose a pinned engine and explicit hooks into a disposable developer tree.
No game data is downloaded, rewritten or published. Upstream notices stay intact.
"""
import hashlib
import io
import json
import shutil
import subprocess
import tarfile
from probe_runtime import ROOT, DEST, LOCK, prepare

PLAYER = ROOT / '.local/player'
MARKER = '.eratw-generated'

def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'Upstream hook changed (expected one match, found {text.count(old)}): {old[:90]!r}')
    return text.replace(old, new, 1)

def patch_thread(s):
    s = replace_once(s, 'public class EmueraThread', 'public partial class EmueraThread')
    s = replace_once(s, 'void Work()\n', 'void WorkLegacy()\n')
    s = replace_once(s, 'var worker = new Thread(Work);', 'EraTW.Next.GEmuera.LegacyBridge.Begin();\n\t\t\tvar worker = new Thread(Work);')
    s = replace_once(s, '\t\t\trunning = false;\n\t\t\t// Wake up', '\t\t\trunning = false;\n\t\t\tEraTW.Next.GEmuera.LegacyBridge.Stop();\n\t\t\t// Wake up')
    s = replace_once(s, '\t\tbool accepted = false;', '\t\tif (EraTW.Next.GEmuera.LegacyBridge.SubmitLegacy(c, from_button, skip, mouseButton)) return;\n\t\tbool accepted = false;')
    s = replace_once(s, '\t\tvar random = new System.Random();', '\t\tvar random = new System.Random();\n\t\tEraTW.Next.GEmuera.LegacyBridge.Capture();')
    # Transport errors must escape the timer catch and reach the terminal record.
    s = replace_once(s, '\t\t\twhile((nextInput = TakePendingInput()) == null)\n\t\t\t{', '\t\t\twhile((nextInput = TakePendingInput()) == null)\n\t\t\t{\n\t\t\t\tEraTW.Next.GEmuera.LegacyBridge.Capture();')
    s = replace_once(s, '\t\t\tif(console.IsWaitingInput)', '\t\t\tif (!NextInputMatches(nextInput)) { CompletePendingInput(nextInput); EraTW.Next.GEmuera.LegacyBridge.Capture("stale"); continue; }\n\t\t\tif(console.IsWaitingInput)')
    s = replace_once(s, '\t\tpublic readonly string Value;', '\t\tpublic EraTW.Next.Runtime.InputCommand NextCommand;\n\t\tpublic readonly string Value;')
    s = replace_once(s, '\t\tlock (inputGate)\n\t\t\treturn pendingInput;', '\t\tlock (inputGate)\n\t\t{\n\t\t\tTryTakeNextInput();\n\t\t\treturn pendingInput;\n\t\t}')
    s = replace_once(s, '\tvoid CompletePendingInput(PendingInput completedInput)\n\t{', '\tvoid CompletePendingInput(PendingInput completedInput)\n\t{\n\t\tif (completedInput.NextCommand is not null)\n\t\t\tEraTW.Next.GEmuera.LegacyBridge.Current.CompleteInput(completedInput.NextCommand);')
    s = replace_once(s, '\t\t\t\tCompletePendingInput(nextInput);\n\t\t\t}\n\t\t}', '\t\t\t\tCompletePendingInput(nextInput);\n\t\t\t}\n\t\t\tEraTW.Next.GEmuera.LegacyBridge.Capture("processed");\n\t\t}')
    return s

def patch_main(s):
    start = s.index('\tasync void StartGameDeferred()')
    end = s.index('\n\tpublic override void _Process', start)
    body = s[start:end]
    body = replace_once(body, '\t\tstartupStarted = true;\n', '\t\tstartupStarted = true;\n\t\ttry\n\t\t{\n')
    if body.count('if (!IsInsideTree())') != 4:
        raise ValueError('Deferred startup yield points changed; review cancellation hooks.')
    body = body.replace('if (!IsInsideTree())', 'if (!IsInsideTree() || nextStartupCancelled)')
    body = replace_once(body, '\t\tHideStartupOverlay();\n\t}', '\t\tHideStartupOverlay();\n\t\t}\n\t\tfinally { NextStartupFinished = true; }\n\t}')
    return s[:start] + body + s[end:]

def patch_print(s):
    s = replace_once(s, '\t\tpublic void ClearDisplay()\n\t\t{', '\t\tpublic void ClearDisplay()\n\t\t{\n\t\t\tNextDisplayChanged();')
    s = replace_once(s, '\t\t\t\tdisplayLineList.Add(line);', '\t\t\t\tdisplayLineList.Add(line);\n\t\t\t\tNextDisplayChanged();')
    s = replace_once(s, '\t\tpublic void deleteLine(int argNum)\n\t\t{', '\t\tpublic void deleteLine(int argNum)\n\t\t{\n\t\t\tNextDisplayChanged();')
    return s

def patch_proc(s):
    return replace_once(s, '\t\t\t\t//bool sequential = state.Sequential;', '\t\t\t\tif ((state.lineCount & 255) == 0 && EraTW.Next.GEmuera.LegacyBridge.Checkpoint(console)) return;\n\t\t\t\t//bool sequential = state.Sequential;')

def compose():
    prepare()
    if PLAYER.exists():
        if not (PLAYER / MARKER).is_file(): raise RuntimeError(f'Refusing to replace an unowned directory: {PLAYER}')
        shutil.rmtree(PLAYER)
    PLAYER.mkdir(parents=True)
    (PLAYER / MARKER).write_text('Generated: edit apps/player or integrations/gemuera instead.\n')
    archive = subprocess.check_output(['git', 'archive', LOCK['commit']], cwd=DEST)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar: tar.extractall(PLAYER, filter='data')
    patches = {'Scripts/EmueraThread.cs': patch_thread, 'Scripts/EmueraMain.cs': patch_main,
               'Scripts/Emuera/GameView/EmueraConsole.Print.cs': patch_print,
               'Scripts/Emuera/GameProc/Process.ScriptProc.cs': patch_proc}
    changes = []
    for rel, transform in patches.items():
        path = PLAYER / rel; raw = path.read_bytes()
        output = transform(raw.decode('utf-8-sig').replace('\r\n', '\n'))
        path.write_text('// Modified by EraTW-Next integration; see integrations/gemuera/upstream.json.\n' + output, encoding='utf-8', newline='\n')
        changes.append({'path': rel, 'originalSha256': hashlib.sha256(raw).hexdigest(), 'modifiedSha256': hashlib.sha256(path.read_bytes()).hexdigest()})
    for path in (ROOT / 'integrations/gemuera').glob('*.cs'):
        target = PLAYER / 'next' / path.name
        target.parent.mkdir(exist_ok=True); shutil.copy2(path, target)
    for path in (ROOT / 'apps/player').rglob('*'):
        if path.is_file():
            target = PLAYER / 'next' / path.relative_to(ROOT / 'apps/player')
            target.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(path, target)
    project = PLAYER / LOCK['project']
    reference = (ROOT / 'packages/Runtime/EraTW.Next.Runtime.csproj').as_posix()
    text = replace_once(project.read_text(encoding='utf-8-sig'), '</Project>',
        f'<ItemGroup><ProjectReference Include="{reference}" /></ItemGroup>\n</Project>')
    project.write_text(text, encoding='utf-8')
    (PLAYER / 'next-composition.json').write_text(json.dumps({'upstream': LOCK, 'patches': changes}, indent=2), encoding='utf-8')
    print('Composed player:', PLAYER)
    return PLAYER

if __name__ == '__main__': compose()
