"""Private post-link archive. No filesystem writes, retries, or diagnostic repairs."""
from collections import Counter, defaultdict
from dataclasses import asdict
from hashlib import sha256

from .batch import Build, Profile, Source
from .compiler import COMPILER, IR_VERSION, State


def input_id(manifest: tuple[Source, ...]) -> str:
    """B01:N01:v1 in frozen POSIX path order. Never export the path table."""
    digest = sha256(b'B01:N01:v1\0')
    seen = set()
    previous = ''
    for src in manifest:
        if (src.kind not in ('erb', 'erh', 'csv') or src.path <= previous or src.path.casefold() in seen
                or not src.digest or len(src.digest) != 64 or bytes.fromhex(src.digest).hex() != src.digest):
            raise ValueError('invalid inventory')
        seen.add(src.path.casefold())
        previous = src.path
        name = src.path.encode()
        digest.update(len(name).to_bytes(4, 'big') + name + bytes.fromhex(src.digest))
    return digest.hexdigest()


def archive(build: Build, expected: str, profile: Profile = Profile()) -> dict:
    """Consume a finished ERB-only build and an independently pinned input identity."""
    if (input_id(build.manifest) != expected or build.profile != profile
            or build.compiler != COMPILER or build.ir_version != IR_VERSION):
        raise ValueError('build identity mismatch')
    ids = {s.path: i for i, s in enumerate(build.manifest) if s.kind == 'erb'}
    if not ids or ids.keys() != build.files.keys():
        raise ValueError('incomplete build')
    # Session classifies the original bytes before variant masking. Reject
    # malformed records before summary() checks exact empty-group membership,
    # native ERB provenance and the allowed reasons via Build.check_inert().
    inert = build.inert
    if (not isinstance(inert, dict) or any(type(reason) is not str for reason in inert.values())
            or any(not isinstance(group, tuple) for group in build.files.values())):
        raise ValueError('invalid inert evidence')
    inventory = build.summary()['inventory']
    queues = {state.name: [] for state in State}
    queues['DRAFT_FAILED'] = []
    if inert:
        queues['INERT'] = []
    if build.inactive is not None:
        queues['INACTIVE'] = []
    for path, ordinal in ids.items():
        if build.inactive is not None and path == build.inactive.source.path:
            queues['INACTIVE'].append({'id': ordinal, 'reason': 'method-source', 'issues': []})
            continue
        if path in inert:
            queues['INERT'].append({'id': ordinal, 'reason': inert[path], 'issues': []})
            continue
        group = build.files[path]
        state = max(u.state for u in group)
        bucket = state.name
        record = {'id': ordinal, 'issues': []}
        if state == State.GENERATED:
            try:
                record['draft'] = build.draft(path)  # Includes author lowering and operation comparison.
            except ValueError:
                bucket = 'DRAFT_FAILED'
                record['issues'].append({'code': 'draft-roundtrip'})
            record['source'] = [{'header': u.header, 'method': u.method, 'private': [d.at for d in u.private],
                                 'ops': [op.at for op in u.ops]} for u in group]
        else:
            for slot, unit in enumerate(group):
                for issue in unit.issues:
                    entry = {'unit': slot, 'at': issue.at, 'code': issue.code, 'state': issue.state.name}
                    if issue.code == 'callee' and issue.via is None:
                        raise ValueError('missing callee dependency')
                    if issue.via is not None:
                        target, index = issue.via
                        if target not in ids or not 0 <= index < len(build.files[target]):
                            raise ValueError('invalid diagnostic dependency')
                        if issue.code == 'callee':
                            # Later propagation may have raised the target's severity.
                            final = build.files[target][index].state
                            if final == State.GENERATED or final < issue.state:
                                raise ValueError('inconsistent callee dependency')
                        entry['via'] = (ids[target], index)
                    record['issues'].append(entry)
        queues[bucket].append(record)

    # Validate membership as well as totals before building any cross-file work lists.
    votes = Counter(row['id'] for rows in queues.values() for row in rows)
    totals = {key: len(rows) for key, rows in queues.items()}
    totals['GENERATED'] += totals.pop('DRAFT_FAILED')
    if votes != Counter(ids.values()) or totals != inventory['files']:
        raise ValueError('unreconciled archive')
    reasons = {}
    for bucket, rows in queues.items():
        index = defaultdict(list)
        for row in rows:
            for code in sorted({issue['code'] for issue in row['issues']}):
                index[code].append(row['id'])
        reasons[bucket] = dict(index)
    return {'inputSha256': expected, 'compiler': COMPILER, 'ir': IR_VERSION, 'profile': asdict(profile),
            'shared': [asdict(d) for d in build.symbols.shared.values()],
            'inventory': inventory, 'queues': queues, 'by_reason': reasons}
