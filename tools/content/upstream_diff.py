"""Compare two frozen local ERA roots or ZIPs. Static evidence, not a patch or VM replay."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import os
from pathlib import Path
import zipfile
import zlib

from tools.authoring.document import AuthoringError, SourceDocument
from .readers import records
from .source import Bundle, active


def _check_listing(bundle: Bundle):
    # Bundle's general-purpose walk skips unreadable subtrees. A diff cannot
    # interpret them as deletions. Verify names only, never re-read image bytes.
    def fail(error):
        raise error

    names = set()
    for folder, dirs, files in os.walk(bundle.location, onerror=fail):
        root = Path(folder)
        dirs[:] = [d for d in dirs if d not in {'.git', '.eratw-next'}
                   and (root != bundle.location or active(d + '/'))]
        for name in files:
            path = (root / name).relative_to(bundle.location).as_posix()
            if active(path):
                names.add(path)
    if names != bundle.entries.keys():
        raise AuthoringError('conflict', 'Incomplete directory listing.')


def _inventory(bundle: Bundle) -> tuple[dict, dict]:
    if bundle.workspace:
        _check_listing(bundle)
    # Match catalog.build's active fingerprint, not ZIP compression or timestamps.
    fingerprint = hashlib.sha256()
    revisions = {}
    for path in bundle.names:
        with bundle.open(path) as stream:
            revision = hashlib.file_digest(stream, 'sha256').hexdigest()
        revisions[path] = revision
        fingerprint.update(json.dumps([path, revision], ensure_ascii=False).encode())
    return {'files': len(revisions), 'fingerprint': fingerprint.hexdigest()}, revisions


def _groups(bundle: Bundle, path: str, revision: str | None) -> dict:
    if revision is None:
        return {}
    doc = SourceDocument.load(bundle.read(path))
    if doc.revision != revision:
        raise AuthoringError('conflict', 'Source changed during comparison.')
    groups = defaultdict(list)
    lower = path.casefold()
    if lower.startswith('resources/') and lower.endswith('.csv'):
        # The navigation reader skips incomplete rows. Do not infer a removal.
        for _, _, line in doc.lines():
            if line.strip() and not line.lstrip().startswith(';'):
                fields = line.split(',', 2)
                if len(fields) < 2 or not all(s.strip() for s in fields[:2]):
                    raise ValueError('Incomplete resource row')
    for item in records(path, doc):
        kind, data = item['kind'], item['data']
        key = item['name']
        if kind == 'interaction' and lower.endswith('.csv'):
            key = item['event']  # The translated label is not the command ID.
        elif kind == 'character':
            # Do not treat the reader's first declaration as authoritative.
            fields = data['fields']
            if item['character'] is None:
                raise ValueError('Missing character ID')
            if fields[0] != '番号':
                continue
            if groups or len(fields) < 2 or not fields[1].isdecimal():
                raise ValueError('Unresolved character ID')
            groups[(kind, item['character'])] = [(item['line'], revision)]
            continue
        if data.get('format') == 'xml':
            # XML spans cover the entire document. Compare parsed descriptors instead.
            value = data
        else:
            value = doc.data[item['start']:item['end']]
        groups[(kind, key)].append((item['line'], value))
    return groups


def _status(old, new) -> str:
    return 'added' if not old else 'removed' if not new else 'modified'


def _record_changes(before: dict, after: dict):
    for kind, key in sorted(before.keys() | after.keys()):
        old, new = before.get((kind, key), []), after.get((kind, key), [])
        if old == new:
            continue
        if len(old) > 1 or len(new) > 1:
            status = 'ambiguous'
        elif old and new and old[0][1] == new[0][1]:
            status = 'relocated'
        else:
            status = _status(old, new)
        yield {'kind': kind, 'id': key, 'status': status,
               'before': [line for line, _ in old], 'after': [line for line, _ in new]}


def _inspect(path: str, old: Bundle, new: Bundle, left: str | None, right: str | None) -> dict:
    change = {'path': path, 'status': _status(left, right), 'before': left, 'after': right,
              'records': [], 'review': []}
    for side, bundle in [('before', old), ('after', new)]:
        if len(bundle.folded.get(path.casefold(), [])) > 1:
            change['review'].append(side + ':case_ambiguous')
    if not path.casefold().endswith(('.erb', '.erh', '.csv', '.xml')):
        return change
    sides = []
    for side, bundle, revision in [('before', old, left), ('after', new, right)]:
        try:
            sides.append(_groups(bundle, path, revision))
        except AuthoringError as exc:
            if exc.code != 'encoding':
                raise
            change['review'].append(side + ':encoding')
        except (ValueError, SyntaxError):
            change['review'].append(side + ':descriptor')
    # An unreadable side is not an empty set of definitions.
    if len(sides) == 2:
        change['records'] = list(_record_changes(*sides))
        if any(item['status'] == 'ambiguous' for item in change['records']):
            change['review'].append('ambiguous')
    return change


def compare(before: Path, after: Path, *, details: bool = False) -> dict:
    report = {'files': dict.fromkeys(('added', 'removed', 'modified', 'unchanged'), 0),
              'impacts': Counter(), 'review_files': 0}
    if details:
        report['changes'] = []
    with Bundle(before) as old, Bundle(after) as new:
        report['before'], left = _inventory(old)
        report['after'], right = _inventory(new)
        for path in sorted(left.keys() | right.keys()):
            if left.get(path) == right.get(path):
                report['files']['unchanged'] += 1
                continue
            change = _inspect(path, old, new, left.get(path), right.get(path))
            report['files'][change['status']] += 1
            report['review_files'] += bool(change['review'])
            report['impacts'].update(item['kind'] for item in change['records'])
            if path.casefold().startswith('resources/'):
                report['impacts']['resource_file'] += 1
            if details:
                report['changes'].append(change)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before', type=Path)
    parser.add_argument('after', type=Path)
    parser.add_argument('--details', action='store_true', help='Private paths and IDs; never publish this report.')
    args = parser.parse_args()
    try:
        report = compare(args.before, args.after, details=args.details)
    except (AuthoringError, OSError, zipfile.BadZipFile, EOFError, RuntimeError, zlib.error, UnicodeError) as exc:
        reason = exc.code if isinstance(exc, AuthoringError) else type(exc).__name__
        parser.error(f'Cannot compare snapshots ({reason}). Check both ERA roots and ZIP integrity.')
    print(json.dumps(report, sort_keys=True))


if __name__ == '__main__':
    main()
