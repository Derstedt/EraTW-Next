"""Local R2 launch boundary. The host validates and executes IR; this module never does.

Only trusted local data and a private, cooperative save store are supported. Digests
catch foreign/mixed files, not a malicious owner rewriting both files and receipts.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import tempfile

from tools.authoring.document import AuthoringError
from tools.authoring.file_lock import document_lock
from tools.compose_gemuera import PIN


SLOT = re.compile(r'(?:sav/)?save[0-9]{2}\.sav')
DIGEST = re.compile('[0-9a-f]{64}')
# CPython TemporaryDirectory names from this and previous launches. Never descend
# into abandoned workspaces: only a digest partition's current pointer is live.
WORKSPACE = re.compile('session-[a-z0-9_]{8}')


def clean_environment() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if not k.upper().startswith('ERATW_N01_')}


def _local(path: Path) -> Path:
    path = path.absolute()
    if path.drive.startswith('\\\\') or '..' in path.parts:
        raise ValueError('Expected a local path without parent traversal')
    for item in (*reversed(path.parents), path):
        try:
            info = item.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError('Linked N01 paths are not supported')
    return path.resolve()


def _read(path: Path) -> bytes:
    info = _local(path).stat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError('Expected an unlinked regular file')
    return path.read_bytes()


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('Duplicate JSON field')
    return result


def _decode(data: bytes) -> dict:
    value = json.loads(data.decode('utf-8'), object_pairs_hook=_object)
    if not isinstance(value, dict):
        raise ValueError('Expected a JSON object')
    return value


def _hash(data: bytes) -> str:
    return sha256(data).hexdigest()


def _check_pack(raw: bytes) -> list[dict]:
    # Reject wrong envelopes before building. Only the native loader may admit operations.
    package = _decode(raw)
    units = package.get('units')
    sources = package.get('sources')
    if (package.get('format') != 'n01-native-1' or package.get('compiler') != 'n01.77'
            or type(package.get('ir')) is not int or package['ir'] != 66 or not isinstance(package.get('shared'), list)
            or not all(isinstance(d, dict) and type(d.get('chara')) is bool for d in package['shared'])
            or not isinstance(sources, list) or not sources or not isinstance(units, list)
            or not all(isinstance(u, dict) and isinstance(u.get('name'), str) for u in units)
            or sum(u['name'].upper() == 'SYSTEM_TITLE' for u in units) != 1):
        raise ValueError('Expected n01-native-1 / n01.77 / IR 66 with one SYSTEM_TITLE')
    return sources


def _check_tables(sources: list[dict], files: dict[str, bytes]) -> None:
    # Manifest paths are identifiers, never input paths. Compare the exact bytes that
    # will be staged, including BOM and line endings, before allocating a partition.
    tables = {name.casefold(): raw for name, raw in files.items()}
    seen = set()
    for source in sources:
        if not isinstance(source, dict) or not isinstance(source.get('path'), str):
            raise ValueError('Invalid N01 source entry')
        path = source['path']
        if not path.lower().endswith('.csv'):
            continue
        parts = path.split('/')
        if (len(parts) > 1 and parts[0].casefold() in ('resources', 'erb')
                and all(piece and piece not in ('.', '..') and piece.isprintable()
                        and not piece.endswith((' ', '.')) and '\\' not in piece and ':' not in piece
                        for piece in parts)):
            # Provenance for original artwork, never a runtime CSV table.
            # Its source bytes are not copied or opened by the native launcher.
            continue
        name = parts[-1]
        key = '/'.join(parts[1:]).casefold()
        if (not (len(parts) == 2 or len(parts) == 3 and parts[1].casefold() == 'chara')
                or parts[0].casefold() != 'csv'
                or not name.isprintable() or '\\' in name or ':' in name
                or key in seen or key not in tables or source.get('digest') != _hash(tables[key])):
            raise ValueError('Missing, ambiguous or incompatible N01 CSV dependency')
        seen.add(key)


def _csv(root: Path) -> dict[str, bytes]:
    # Only base CSV plus the engine’s standard Chara directory; no scripts or saves.
    entries = list(root.iterdir())
    if len(entries) != 1 or entries[0].name.upper() != 'CSV' or not _local(entries[0]).is_dir():
        raise ValueError('N01 --game must contain only the CSV directory')
    return _tables(entries[0])


def _tables(directory: Path) -> dict[str, bytes]:
    files = {}
    def add(item: Path, prefix: str = '') -> None:
        relative = prefix + item.name
        key = relative.casefold()
        if item.suffix.lower() != '.csv' or ':' in key or key in files:
            raise ValueError('Expected unique CSV files only')
        files[key] = (relative, _read(item))
    seen_chara = False
    for item in sorted(_local(directory).iterdir()):
        if item.name.casefold() == 'chara':
            if seen_chara or not _local(item).is_dir():
                raise ValueError('Expected one ordinary CSV/Chara directory')
            seen_chara = True
            for character in sorted(item.iterdir()):
                add(character, 'Chara/')
        else:
            add(item)
    if 'gamebase.csv' not in files:
        raise ValueError('N01 requires CSV/GAMEBASE.CSV')
    return dict(files.values())


@contextmanager
def exclusive(path: Path):
    try:
        with document_lock(_local(path)):
            yield
    except AuthoringError as error:
        raise ValueError('Native launch is busy or lock path is invalid') from error


def _slots(root: Path) -> dict[str, bytes]:
    result = {}
    for folder in (root, root / 'sav'):
        if _local(folder).is_dir():
            for path in folder.iterdir():
                name = path.relative_to(root).as_posix()
                if SLOT.fullmatch(name):
                    result[name] = _read(path)
                elif path.suffix.lower() in {'.sav', '.erb', '.erh', '.story'}:
                    raise ValueError('Unexpected native output')
    if len({Path(k).name for k in result}) != len(result) or not all(result.values()):
        raise ValueError('Ambiguous or empty native save')
    return result


def _generation(identity: str, slots: dict[str, bytes]) -> str:
    hashes = {name: _hash(raw) for name, raw in slots.items()}
    return _hash(json.dumps([identity, hashes], sort_keys=True).encode())


def _restore(vault: Path) -> dict[str, bytes]:
    if not vault.exists():
        return {}
    if not (vault / 'current').is_file():
        raise ValueError('N01 save partition has no current generation')
    for item in vault.iterdir():
        if item.name != 'current' and not (DIGEST.fullmatch(item.name) and _local(item).is_dir()):
            raise ValueError('Unbound file in N01 save partition')
    generation = _read(vault / 'current').decode('ascii')
    if not DIGEST.fullmatch(generation):
        raise ValueError('Invalid save generation')
    slots = _slots(vault / generation)
    if not slots or _generation(vault.name, slots) != generation:
        raise ValueError('Foreign or damaged N01 save generation')
    return slots


def _write_slots(root: Path, slots: dict[str, bytes]) -> None:
    for name, raw in slots.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as output:
            output.write(raw)


def _identity(digest: str, files: dict[str, bytes]) -> str:
    return _hash(json.dumps([PIN, digest, {k: _hash(v) for k, v in files.items()}], sort_keys=True).encode())


@dataclass(frozen=True)
class Session:
    game: Path
    env: dict[str, str]
    vault: Path

    def verify(self) -> None:
        """Recheck the private snapshot, never reselect the original inputs after build."""
        digest = _hash(_read(Path(self.env['ERATW_N01_PACK'])))
        if (digest != self.env['ERATW_N01_SHA256'] or any(_local(self.game / 'ERB').iterdir())
                or _identity(digest, _tables(self.game / 'CSV')) != self.vault.name):
            raise ValueError('N01 snapshot changed')
        if _slots(self.game) != _restore(self.vault):
            raise ValueError('N01 slots changed before launch')

    def publish(self) -> None:
        """Called only after clean process exit. Never overwrite native slot bytes."""
        if any(_local(self.game / 'ERB').iterdir()):
            raise ValueError('Unexpected scripts in N01 session')
        slots = _slots(self.game)
        if not slots:
            return
        generation = _generation(self.vault.name, slots)
        work = self.game.parent
        if not _local(self.vault).exists():
            # Under the store lock, expose both the first generation and its pointer
            # in one same-volume rename. A crash before it leaves only session debris.
            staged = work / 'vault'
            staged.mkdir()
            _write_slots(staged / generation, slots)
            (staged / 'current').write_text(generation, encoding='ascii')
            staged.rename(self.vault)
            return
        _restore(self.vault)  # Never repair/adopt an unbound partition during publication.
        destination = self.vault / generation
        if not destination.exists():
            _write_slots(work / 'new', slots)
            (work / 'new').rename(destination)
        elif _slots(destination) != slots:
            raise ValueError('Existing save generation was modified')
        pointer = work / 'current'
        pointer.write_text(generation, encoding='ascii')
        pointer.replace(self.vault / 'current')


@contextmanager
def prepare(game: Path, pack: Path, store: Path):
    """Freeze selection before build. Hold the lock through native exit and publication."""
    game, pack, store = map(_local, (game, pack, store))
    if (store.is_relative_to(game) or game.is_relative_to(store) or pack.is_relative_to(store)
            or pack.is_relative_to(game) or pack.suffix.lower() in {'.erb', '.erh', '.story', '.sav'}):
        raise ValueError('Separate game, native pack and N01 save paths required')
    raw = _read(pack)
    sources = _check_pack(raw)
    digest = _hash(raw)
    files = _csv(game)
    _check_tables(sources, files)
    identity = _identity(digest, files)
    store.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Never create a lock inside a pre-existing game, legacy save folder or unrelated directory.
    lock = store / 'session.lock'
    if not lock.exists() and any(store.iterdir()):
        raise ValueError('Expected an empty or previously initialized N01 save store')
    with exclusive(lock):
        for item in store.iterdir():
            if item.name == 'session.lock':
                continue
            if not (DIGEST.fullmatch(item.name) or WORKSPACE.fullmatch(item.name)) or not _local(item).is_dir():
                raise ValueError('Expected a dedicated N01 save store')
        vault = store / identity
        slots = _restore(vault)
        with tempfile.TemporaryDirectory(dir=store, prefix='session-') as tmp:
            work = Path(tmp)
            root = work / 'game'
            (root / 'CSV').mkdir(parents=True)
            # FirstWindow and Program check directory existence before loader selection.
            # Never copy or link an ERB directory, even if the caller offers an empty one.
            (root / 'ERB').mkdir()
            for name, data in files.items():
                csv = root / 'CSV' / name
                csv.parent.mkdir(exist_ok=True)
                csv.write_bytes(data)
            _write_slots(root, slots)
            frozen = work / 'native.json'
            frozen.write_bytes(raw)
            env = clean_environment()
            env.update(ERATW_N01_PACK=str(frozen), ERATW_N01_SHA256=digest)
            for key in ('APPDATA', 'LOCALAPPDATA', 'XDG_DATA_HOME', 'XDG_CONFIG_HOME', 'XDG_CACHE_HOME'):
                (work / key).mkdir()
                env[key] = str(work / key)
            yield Session(root, env, vault)
