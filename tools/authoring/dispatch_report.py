"""K07 offline comparison for the original H07/A01 fixture, not a player or editing API.

Run `python -B -m tools.authoring.dispatch_report <original.json> --sha256 <verified-member-digest>`.
Use the independently checked original CI member, never an untrusted game or a live session.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

from tools.ai.context import Slot
from tools.ai.execution import ExecutionSelection, capture_execution
from tools.authoring.document import AuthoringError
from tools.ci.kojo_trace import ROOT, prepare
from tools.content.catalog import Catalog, build


class ArchivedWindow:
    """Read the original sample without renumbering it or exposing a submit operation."""
    def __init__(self, sample):
        self.frame = sample['frame']
        self.rows = sample['records']
        self.first = self.rows[0]['Sequence'] - 1
        if any(row['Sequence'] != position or row['SessionId'] != self.frame['SessionId']
               for position, row in enumerate(self.rows, self.first + 1)):
            raise ValueError('incomplete journal')

    def observe(self):
        return dict(ok=True, frame=self.frame, journalCount=self.first + len(self.rows))

    def request(self, operation, *, first, limit):
        offset = first - self.first
        if operation != 'history' or offset < 0:
            raise ValueError('outside archive')
        return dict(ok=True, session=self.frame['SessionId'], records=self.rows[offset:offset + limit])


def mode_note(execution):
    # Even a reviewed narration suffix on a generic route says nothing about missing writing.
    protection = {'intentional-silence': '保护：明确沉默', 'explicit-refusal': '保护：明确拒绝',
                  'original': '保护：原作优先'}
    coverage = execution.get('coverage')
    routes = set(execution.get('routes') or [])
    if execution.get('unknown_source') is not False or not routes:
        return '未知：来源不全'
    if coverage in protection:
        return protection[coverage]
    if routes & {'native-generic', 'author-generic'}:
        return '通用回退：不计缺稿'
    if coverage == 'supplementable' and 'author-specific' in routes:
        return '仅事件旁白有可补声明；角色槽未知'
    return '未知：未证实意图'


def location(catalog, source):
    if not source:
        return '未知'
    loc = catalog.locate_native(path=source['File'], revision=source['Revision'].lower(),
                                function=source['Function'], definition_line=source['DefinitionLine'],
                                line=source['Line'])
    return f"{loc['function']}#{loc['occurrence']}[{loc['start']}:{loc['end']}]"


def describe(enabled, catalog, profile):
    revision = profile['Files']['ERB/KOJO.ERB']
    speakers = {(a['File'], a['Function'], a['Line']): a['CharacterNumber']
                for a in profile['Kojo']['Annotations'] if a.get('Voice') == 'character'}
    history = ArchivedWindow(enabled['sample'])
    traces = [(row['Sequence'], row['Kojo']) for row in history.rows if row.get('Kojo')]
    root, = [t for _, t in traces if t['Phase'] == 'enter' and t['CallId'] == t['RootId']
             and (t['Event'], t['EventNumber']) == ('COMMAND', 300)]
    selection = ExecutionSelection(history.frame['SessionId'], root['Epoch'], root['RootId'],
                                   root['CommandRequestId'], history.first)
    slot = Slot('ERB/KOJO.ERB', 'KOJO_MESSAGE_SEND', revision)
    context = capture_execution(history, catalog, history.frame, slot, selection, namespace='original-A01-event-only')
    evidence = context.execution
    if not evidence or evidence['unknown_source'] or evidence['settlement_sequence'] != history.rows[-1]['Sequence']:
        raise ValueError('unverified source or incomplete boundary')
    result = ['# K07 原创作者对照（仅此快照；不授予写入或补稿权）',
              f"COMMAND 300 · 根 {selection.root} · 内容代 {selection.epoch} · 结算序号 {evidence['settlement_sequence']}",
              f"执行指纹 `{evidence['identity']}` · {mode_note(evidence)}",
              f"ERB/KOJO.ERB `{revision}`；位置为已核函数 #出现序号[字节起:止]。", '', '## 实际分派与控制落点']
    calls, resolved = {}, {}
    for seq, trace in traces:
        if seq >= evidence['settlement_sequence']:
            break
        if (trace['Epoch'], trace['RootId'], trace['CommandRequestId']) != (selection.epoch, selection.root, selection.command_request):
            continue
        call = trace['CallId']
        author = trace['Author']
        if trace['Phase'] == 'enter':
            calls[call] = trace
            route = trace['Route']
            result.append(f"- {seq} 调用 {trace['ParentCallId'] or '根'} → {call} · {trace['Event']}:{trace['EventNumber']} · "
                          f"{location(catalog, trace['Source'])} · {route}")
        elif trace['Phase'] == 'return':
            if author and author['CallId'] == call:
                if author['Resolver'] != calls[call]['Source'] or author['Result'] != trace['ReturnValue']:
                    raise ValueError('inconsistent author return')
                resolved[call] = (seq, author)
                result.append(f"- {seq} 解析器 {call} 返回 {author['Result']} · "
                              f"{author['DisplayName'] or '未知'} / {author['Prefix'] or '无后缀'}（不是角色署名）")
            result.append(f"- {seq} 调用 {call} 返回 {trace['ReturnValue']} · {location(catalog, trace['Source'])}（非结算）")
        elif trace['Phase'] == 'control':
            if (trace['Boundary'] != 'observed-control-destination' or not trace['Selected']
                    or call not in calls or not trace['Instruction']):
                raise ValueError('control destination not observed')
            result.append(f"- {seq} 调用 {call} · {trace['Instruction']} · {location(catalog, trace['Source'])} → "
                          f"{location(catalog, trace['Selected'])}")
        if trace['Disposition'] != 'unknown':
            result.append(f"- {seq} 调用 {call} · {trace['Phase']} · {trace['Disposition']} · "
                          f"{location(catalog, trace['Source'])}")
    result.extend(['', '## 已审发言片段（未署名不猜角色，转调不推断缺稿）'])
    seen = set()
    for row in history.rows:
        for span in row.get('KojoSpans') or []:
            c = span['Context']
            voice = c['Voice']
            if (c['Epoch'], c['RootId'], c['CommandRequestId']) != (selection.epoch, selection.root, selection.command_request):
                continue
            if voice['Kind'] != 'character':
                continue
            call = calls[c['CallId']]
            source = c['Source']
            if (voice['Evidence'] != 'reviewed-exact-source-statement' or type(voice['CharacterNumber']) is not int
                    or speakers.get((source['File'], source['Function'], source['Line'])) != voice['CharacterNumber']
                    or profile['Files'][source['File']] != source['Revision'].lower()
                    or any(source[k] != call['Source'][k] for k in ('File', 'Function', 'DefinitionLine', 'Revision'))):
                raise ValueError('speaker evidence mismatch')
            key = c['CallId'], c['FragmentId']
            if key in seen:
                continue
            seen.add(key)
            variant = '未知'
            author = c['Author']
            if author and call['Author'] == author and call['Route'] == c['Route'] == 'author-specific':
                seq, match = resolved.get(author['CallId'], (None, None))
                if match == author and seq < row['Sequence'] and author['Prefix']:
                    variant = f"{author['DisplayName']} / {author['Prefix']}（解析返回 {seq}）"
            intent = mode_note({'coverage': c['Disposition'], 'unknown_source': False, 'routes': [c['Route']]})
            result.append(f"- {row['Sequence']} 片段 {key[1]} · NO {voice['CharacterNumber']} × {variant} × "
                          f"{call['Event']}:{call['EventNumber']} · 调用 {key[0]} · {location(catalog, c['Source'])} · {intent}")
    if not seen:
        result.append('角色与角色槽：未知；解析器、目标和无输出均不能替代角色声明。')
    if enabled.get('ai'):
        cases = enabled['ai']['cases']
        if [case['mode'] for case in cases] != list(range(7)) or cases[0]['execution'] != evidence:
            raise ValueError('sample and summaries disagree')
        result.extend(['', '## 同次七种模式的事件摘要（不是角色授权）'])
        roots = set()
        for case in cases:
            item = case['execution']
            key = ExecutionSelection(**item['selection'])
            if (key.session != selection.session or key.epoch != selection.epoch or key.root in roots
                    or key.root != item['call'] or not item['identity'] or item['settlement_sequence'] <= key.first):
                raise ValueError('unbound summary')
            roots.add(key.root)
            result.append(f"- 模式 {case['mode']} · 根 {key.root} · 结算 {item['settlement_sequence']} · "
                          f"{','.join(item['routes'])} · {item['coverage']} · {mode_note(item)}")
    result.append('\n未触发原因：未知。控制落点不证明未走分支的条件值；无完整逐条轨迹的模式不借用其他模式的角色或变体。')
    return '\n'.join(result)


def observed_mode(frame):
    watch, = [v for v in frame['World']['Values'] if v['Key'] == 'fixtureMode']
    if (watch['Variable'] != 'FLAG' or watch['Indices'] != [80] or watch['Available'] is not True
            or watch.get('Error') or type(watch['Value']) is not int):
        raise ValueError('missing fixture condition evidence')
    return watch['Value']


def compare_windows(samples, catalog, profile):
    """Keep each original H07 sample separate, even within one capture session."""
    if len(samples) != 6:
        raise ValueError('require all six windows')
    reports = ['> 原创诊断，非宿主验收。只报告归档中可核的事实；没有写入或角色补稿权限。']
    session = None
    previous_end = 0
    roots = set()
    for mode, sample in enumerate(samples, 1):
        frame, rows = sample['frame'], sample['records']
        state = rows[-1]['State']
        identity = frame['SessionId'], frame['Kojo']['Epoch'], frame['ContentEpoch']
        if session is None:
            session = identity
        if (session != identity or rows[0]['Sequence'] <= previous_end or not state
                or state['RequestId'] != frame['RequestId'] or state['ContentEpoch'] != frame['ContentEpoch']
                or frame['Region']['Action']['FollowingRequestId'] != frame['RequestId']
                or observed_mode(frame) != mode or observed_mode(state) != mode):
            raise ValueError('session, order, condition or settlement mismatch')
        previous_end = rows[-1]['Sequence']
        settlement = rows[-1]['Kojo']
        if settlement['Phase'] != 'settlement' or settlement['RootId'] in roots:
            raise ValueError('duplicate or missing settlement')
        roots.add(settlement['RootId'])
        command = frame['Region']['Action']['RequestId']
        observed = [r['Kojo'] for r in rows if r.get('Kojo')]
        if (not any(t['Phase'] == 'control' for t in observed)
                or any(t['Epoch'] != identity[1] for t in observed)
                or any(t['RootId'] != settlement['RootId'] or t['CommandRequestId'] != command
                       for t in observed if t['Event'] is not None)):
            raise ValueError('inconsistent dispatch window')
        text = describe({'sample': sample}, catalog, profile)
        reports.append(f"## 模式 {mode} · 结算观察 FLAG:80={mode} · 窗口 {rows[0]['Sequence']}–{previous_end}\n\n{text}")
    return '\n\n'.join(reports)


def report(raw, expected, *, windows=False):
    if windows:
        # SHA256 of the ordered member digests, not a synthetic combined journal.
        digest = hashlib.sha256(b''.join(hashlib.sha256(b).digest() for b in raw)).hexdigest()
        if digest != expected:
            raise ValueError('window digest mismatch')
        samples = [json.loads(b) for b in raw]
    else:
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError('artifact digest mismatch')
        archive = json.loads(raw)
        if archive['actualVm'] is not True or archive['parity'] is not True or archive['cloudRequests'] != 0:
            raise ValueError('not an original comparison')
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        shutil.copytree(ROOT/'integrations/gemuera/fixture', folder/'Next/fixture')
        game, _, profile, _ = prepare(folder, folder, True)
        db = folder/'catalog.sqlite'
        build(game, db, {})
        with closing(Catalog(db)) as catalog:
            binding = json.loads(profile.read_bytes())
            if windows:
                return compare_windows(samples, catalog, binding)
            return describe(archive['enabled'], catalog, binding)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('original', type=Path)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--windows', action='store_true', help='Read mode-1.json through mode-6.json from a directory; '
                        'use SHA256 of the six ordered binary SHA256 digests. Diagnostic only.')
    args = parser.parse_args()
    try:
        data = ([(args.original / f'mode-{i}.json').read_bytes() for i in range(1, 7)]
                if args.windows else args.original.read_bytes())
        print(report(data, args.sha256, windows=args.windows))
    except (AuthoringError, KeyError, TypeError, ValueError, IndexError, AttributeError, OSError) as error:
        parser.exit(1, f'未知：归档、来源或执行证据不完整；不可补写。({type(error).__name__})\n')
