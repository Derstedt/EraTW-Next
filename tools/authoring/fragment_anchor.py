"""S01: locate reviewed H07 output in one settled COM300 snapshot, never execute a cue.

Internal inspection only. These values are neither a sidecar format nor persistent IDs.
A caller keeps the original text on AuthoringError. Re-capture after any source change.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256

from tools.ai.context import digest, live_guard
from tools.ai.execution import capture_execution, require
from tools.authoring.document import AuthoringError


@dataclass(frozen=True)
class _Anchor:
    snapshot: str
    path: str
    revision: str
    function: str
    occurrence: int
    source_bytes: tuple[int, int]
    variant: str
    resolver: str
    branch: str
    voice: str
    character: int | None
    literal_sha256: str


@dataclass(frozen=True)
class _Fragment:
    anchor: _Anchor
    # Local references only: journal sequence, UTF-16 start, length, fragment offset.
    spans: tuple[tuple[int, int, int, int], ...]


@dataclass(frozen=True)
class FragmentIndex:
    fragments: tuple[_Fragment, ...]
    skipped: int
    _guard: str
    _catalog: str
    _versions: tuple[tuple[str, str], ...]

    def locate(self, anchor, catalog, frame):
        """Return only a unique exact match, not the first equal string or nearest line."""
        require(_guard(frame) == self._guard and catalog.meta['fingerprint'] == self._catalog,
                'stale', 'The waiting frame or catalog generation has changed.')
        try:
            for path, revision in self._versions:
                catalog.document(path, revision)  # Re-read bytes, including branch dependencies.
        except OSError as exc:
            raise AuthoringError('stale', 'Source unavailable; do not relocate automatically.') from exc
        matches = [item for item in self.fragments if item.anchor == anchor]
        require(matches, 'unbound', 'No exact reviewed anchor in this execution.')
        require(len(matches) == 1, 'ambiguous', 'Repeated fragment; retain the original and review manually.')
        return matches[0]


def _guard(frame):
    require(isinstance(frame, dict) and type(frame.get('RequestId')) is int,
            'stale', 'No current native request.')
    epoch = frame.get('ContentEpoch')
    require(type(epoch) is int and epoch > 0, 'stale', 'Missing content epoch.')
    return digest([live_guard(frame), epoch, frame['RequestId'], frame.get('Revision')])


class _History:
    """Retain the very pages validated by capture_execution; never query a second journal."""
    def __init__(self, native):
        self.native = native
        self.rows = []

    def observe(self):
        observation = self.native.observe()
        self.guard = _guard(observation['frame'])
        return observation

    def request(self, operation, **params):
        require(operation == 'history', 'scope', 'Only observation is allowed.')
        page = self.native.request(operation, **params)
        self.rows.extend(page['records'])
        return page


def _variant(context, entry, entries, returned):
    author = context['Author']
    if not author or context['Route'] != 'author-specific' or entry['Route'] != context['Route']:
        return None
    resolver = returned.get(author['CallId'])
    if (not resolver or entries[author['CallId']]['Source'] != author['Resolver']
            or resolver['Author'] != author or entry['Author'] != author
            or type(author['Result']) is not int or resolver['ReturnValue'] != author['Result']
            or not isinstance(author['Prefix'], str) or not author['Prefix']):
        return None
    return author['Prefix'], digest([author['Resolver'], author['Result'], author['DisplayName']])


def _reviewed(voice):
    number = voice.get('CharacterNumber')
    return (voice.get('Evidence') == 'reviewed-exact-source-statement' and
            ((voice['Kind'] == 'character' and type(number) is int and number >= 0)
             or (voice['Kind'] == 'narrator' and number is None)))


def inspect_fragments(native, catalog, frame, slot, selection, *, namespace):
    """Read an authenticated H07 journal or a separately integrity-checked original archive."""
    history = _History(native)
    try:
        context = capture_execution(history, catalog, frame, slot, selection, namespace=namespace)
        guard = _guard(frame)
        evidence = context.execution
        require(history.guard == guard and evidence['call'] == selection.root,
                'scope', 'Select the exact current dispatch root.')
        require(not evidence['unknown_source'], 'source', 'Incomplete output or source evidence.')
        snapshot = digest([namespace, guard, catalog.meta['fingerprint'], evidence['identity']])
        return _index(history.rows, catalog, context, selection, guard, snapshot)
    except OSError as exc:
        raise AuthoringError('stale', 'Source or journal no longer accessible.') from exc
    except (KeyError, TypeError, IndexError, AttributeError, ValueError) as exc:
        raise AuthoringError('history', 'Malformed native evidence; no automatic binding.') from exc


def _index(rows, catalog, context, selection, guard, snapshot):
    evidence = context.execution
    scope = selection.epoch, selection.root, selection.command_request
    entries, returned, fragments = {}, {}, {}
    controls = []
    skipped = set()
    for row in rows:
        seq = row['Sequence']
        if seq <= evidence['selection']['first']:
            continue
        if seq == evidence['settlement_sequence']:
            state = row['State']
            require(row['Kojo']['RootId'] == selection.root and state['ContentEpoch'] == context.frame['ContentEpoch']
                    and state['RequestId'] == context.frame['RequestId'] == state['Region']['Action']['FollowingRequestId'],
                    'stale', 'Settlement does not belong to this content generation or request.')
            break
        t = row.get('Kojo')
        if t and (t['Epoch'], t['RootId'], t['CommandRequestId']) == scope:
            cid = t['CallId']
            if t['Phase'] == 'enter':
                parent = t['ParentCallId']
                if (cid == selection.root or parent in entries) and (t['Event'], t['EventNumber']) == ('COMMAND', 300):
                    entries[cid] = t
            elif cid in entries and t['Phase'] == 'control':
                require(t['Boundary'] == 'observed-control-destination' and t['Instruction'] and t['Selected'],
                        'branch', 'Unknown control destination.')
                controls.append((t['Source'], t['Instruction'], t['Selected']))
            elif cid in entries and t['Phase'] == 'return':
                returned[cid] = t
        if row['Kind'] != 'append':
            continue
        raw = row['Text'].encode('utf-16-le')
        for span in row.get('KojoSpans') or ():
            c = span['Context']
            if (c['Epoch'], c['RootId'], c['CommandRequestId']) != scope:
                continue
            fid, entry = c['FragmentId'], entries.get(c['CallId'])
            if not entry or not _reviewed(c['Voice']) or c['Disposition'] not in ('original', 'unknown'):
                skipped.add(fid)
                continue
            src = c['Source']
            variant = _variant(c, entry, entries, returned)
            if not variant or not controls or evidence['coverage'] in ('explicit-refusal', 'intentional-silence'):
                skipped.add(fid)
                continue
            require(all(entry['Source'][k] == src[k] for k in ('File', 'Function', 'DefinitionLine', 'Revision')),
                    'source', 'Statement does not belong to its observed call.')
            if fid not in fragments:
                loc = catalog.locate_native(path=src['File'], revision=src['Revision'], function=src['Function'],
                                            definition_line=src['DefinitionLine'], line=src['Line'])
                fragments[fid] = loc, variant, digest(controls), c['Voice'], bytearray(), []
            _, _, _, _, data, pieces = fragments[fid]
            start, size, offset = span['Start'], span['Length'], span['OriginOffset']
            # The existing execution reader already checks range, surrogates, overlap and provenance.
            # Keep only the newly observed suffix of a redraw; never double count an already seen prefix.
            overlap = len(data) // 2 - offset
            if overlap < size:
                data.extend(raw[2*(start+overlap):2*(start+size)])
                pieces.append((seq, start+overlap, size-overlap, offset+overlap))

    found = []
    for fid, (loc, variant, branch, voice, data, pieces) in fragments.items():
        if fid in skipped:
            continue
        literal = sha256(data.decode('utf-16-le').encode('utf-8')).hexdigest()
        anchor = _Anchor(snapshot, loc['path'], loc['revision'], loc['function'], loc['occurrence'],
                         (loc['start'], loc['end']), *variant, branch, voice['Kind'], voice['CharacterNumber'], literal)
        found.append(_Fragment(anchor, tuple(pieces)))
    return FragmentIndex(tuple(found), len(skipped), guard, catalog.meta['fingerprint'], context.source_versions)
