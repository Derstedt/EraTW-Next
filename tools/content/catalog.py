"""Rebuildable local SQLite catalog. It is never a second game-state database."""
from __future__ import annotations
import hashlib
import base64
import json
import os
import sqlite3
import tempfile
import time
import uuid
from pathlib import Path
from tools.authoring.document import SourceDocument, AuthoringError
from tools.authoring.publication import publish_new
from .source import Bundle, source_hash
from .readers import records

TEXT = {".erb", ".erh", ".csv", ".xml", ".json", ".txt", ".config", ".cfg"}
SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE files(path TEXT PRIMARY KEY, revision TEXT, size INTEGER, encoding TEXT, error TEXT, path_key TEXT);
CREATE TABLE entries(id INTEGER PRIMARY KEY, kind TEXT, name TEXT, name_key TEXT,
 path TEXT, character TEXT, event TEXT, map_id TEXT, start INTEGER, end INTEGER, line INTEGER, data TEXT);
CREATE INDEX entry_kind ON entries(kind,id);
CREATE INDEX entry_character ON entries(kind,character,id);
CREATE INDEX entry_event ON entries(kind,event,id);
CREATE INDEX entry_map ON entries(kind,map_id,id);
CREATE INDEX entry_name ON entries(name_key);
"""


# Bump when readers/byte-range interpretation changes, not for UI or transport changes.
INDEXER_VERSION = 1


def _file_record(path: str, data: bytes | None, codec: str | None) -> tuple[str | None, str | None, list[dict]]:
    """One parse path for full builds and refreshes; malformed descriptors stay visible."""
    if data is None:
        return None, None, []
    try:
        doc = SourceDocument.load(data, codec)
    except AuthoringError as exc:
        return None, exc.code + ": " + str(exc), []
    entries = [{"kind": "document", "name": path, "line": 1,
                "start": doc.bom_length, "end": len(data),
                "data": {"semantics": "original-source"}}]
    error = None
    try:
        entries.extend(list(records(path, doc)))
    except (ValueError, SyntaxError) as exc:
        error = "descriptor: " + str(exc)
    return doc.encoding, error, entries


def _stamp(bundle: Bundle):
    """Detect ordinary concurrent edits; not a filesystem-wide transaction."""
    def signature(stat):
        return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
    if bundle.archive:
        opened = signature(os.fstat(bundle.archive.fp.fileno()))
        # On Windows stat(path) and fstat(fd) can disagree on ctime even for
        # the same file. Compare like-for-like, including identity and times.
        with bundle.location.open("rb") as current_file:
            current = signature(os.fstat(current_file.fileno()))
        if opened != current:
            raise AuthoringError("conflict", "Archive was replaced while being opened.")
        return current
    return {path: signature(bundle.workspace.path(path).stat()) for path in bundle.names}


def _codecs(encodings: dict[str, str]) -> dict[str, str]:
    if not isinstance(encodings, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in encodings.items()):
        raise AuthoringError("encoding", "Expected a path-to-codec object.")
    # Validate before any candidate is published. Unknown codecs aren't partial success.
    from .source import canonical
    return {canonical(path): SourceDocument.load(b"", codec).encoding for path, codec in encodings.items()}


def build(source: Path, destination: Path, encodings: dict[str, str] | None = None) -> dict:
    return _build(source, destination, _codecs({} if encodings is None else encodings))


def refresh(previous: "Catalog", destination: Path, *, generation: str,
            source: Path | None = None, encodings: dict[str, str] | None = None) -> dict:
    """Publish a new immutable snapshot; never overwrite or activate a reader's database."""
    previous.require_generation(generation)
    if encodings is None:
        # Old format-2 catalogs didn't retain overrides. Preserve their known legacy codecs,
        # rather than guessing a different charset. An explicit {} restores BOM/UTF-8 detection.
        encodings = previous.meta.get("encoding_overrides")
        if encodings is None:
            encodings = dict(previous.db.execute(
                "SELECT path,encoding FROM files WHERE encoding IS NOT NULL AND encoding!='utf-8'"))
    return _build(source or previous.bundle.location, destination, _codecs(encodings), previous)


def _build(source: Path, destination: Path, encodings: dict[str, str], previous: "Catalog | None" = None) -> dict:
    source = source.resolve(strict=True)
    destination = destination.absolute()
    if destination.exists() or destination.is_symlink():
        raise AuthoringError("exists", "Use a new catalog path; existing readers keep their snapshot.")
    if source.is_dir() and destination.resolve().is_relative_to(source):
        raise AuthoringError("path", "Keep the generated catalog outside the game root.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".catalog-", dir=destination.parent)
    os.close(fd)
    started = time.perf_counter()
    db = None
    try:
        db = sqlite3.connect(temp)
        if previous:
            previous.db.backup(db)
        else:
            db.executescript(SCHEMA)
        db.execute("CREATE INDEX IF NOT EXISTS entry_path ON entries(path)")
        old = {r[0]: tuple(r[1:]) for r in db.execute("SELECT path,revision,size FROM files")}
        high_water = max(previous.meta.get("high_water_id", 0) if previous else 0,
                         db.execute("SELECT COALESCE(MAX(id),0) FROM entries").fetchone()[0])
        reusable = previous is not None and previous.meta.get("indexer_version") == INDEXER_VERSION
        old_codecs = previous.meta.get("encoding_overrides", {}) if previous else {}
        stats = dict(added=0, changed=0, removed=0, reused=0, parsed=0, hashed=0)
        fingerprint = hashlib.sha256()
        with Bundle(source) as bundle, db:
            before = _stamp(bundle)
            for path in bundle.names:
                is_text = Path(path).suffix.casefold() in TEXT
                data = bundle.read(path) if is_text else None
                if data is not None:
                    revision, size = hashlib.sha256(data).hexdigest(), len(data)
                else:
                    digest, size = hashlib.sha256(), 0
                    with bundle.open(path) as stream:
                        while block := stream.read(1024 * 1024):
                            digest.update(block)
                            size += len(block)
                    revision = digest.hexdigest()
                stats["hashed"] += 1
                fingerprint.update(json.dumps([path, revision], ensure_ascii=False).encode())
                if reusable and old.get(path) == (revision, size) and old_codecs.get(path) == encodings.get(path):
                    stats["reused"] += 1
                    continue
                stats["changed" if path in old else "added"] += 1
                db.execute("DELETE FROM entries WHERE path=?", (path,))
                encoding, error, entries = _file_record(path, data, encodings.get(path))
                if data is not None:
                    stats["parsed"] += 1
                for item in entries:
                    high_water += 1
                    db.execute("INSERT INTO entries VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                               (high_water, item["kind"], item["name"], item["name"].upper(), path,
                                item.get("character"), item.get("event"), item.get("map_id"),
                                item["start"], item["end"], item["line"],
                                json.dumps(item["data"], ensure_ascii=False)))
                db.execute("INSERT OR REPLACE INTO files VALUES(?,?,?,?,?,?)",
                           (path, revision, size, encoding, error, path.upper()))
            removed = old.keys() - bundle.entries.keys()
            stats["removed"] = len(removed)
            db.executemany("DELETE FROM entries WHERE path=?", ((p,) for p in removed))
            db.executemany("DELETE FROM files WHERE path=?", ((p,) for p in removed))
            archive_hash = source_hash(source)
            with Bundle(source) as final:
                if final.names != bundle.names or _stamp(final) != before or _stamp(bundle) != before:
                    raise AuthoringError("conflict", "Source changed during indexing; keep the previous catalog.")
                # Windows ctime can be creation time. Recheck bytes, not just timestamps,
                # including unchanged files reused from the old snapshot.
                for path, revision, size in db.execute("SELECT path,revision,size FROM files"):
                    digest, actual_size = hashlib.sha256(), 0
                    with final.open(path) as stream:
                        while block := stream.read(1024 * 1024):
                            digest.update(block)
                            actual_size += len(block)
                    if digest.hexdigest() != revision or actual_size != size:
                        raise AuthoringError("conflict", "Source bytes changed during indexing.")
                if _stamp(final) != before:
                    raise AuthoringError("conflict", "Source changed during verification.")
            meta = {"format": "eratw-content-experimental-2", "fingerprint": fingerprint.hexdigest(),
                    "source": str(source), "archive_sha256": archive_hash,
                    "scope": "active ERB/CSV/resources/lang; metadata is static, not VM execution",
                    "file_count": len(bundle.names), "indexer_version": INDEXER_VERSION,
                    "encoding_overrides": encodings, "high_water_id": high_water}
            unchanged = previous is not None and all(previous.meta.get(k) == v for k, v in meta.items())
            meta["generation"] = previous.generation if unchanged else uuid.uuid4().hex
            db.execute("DELETE FROM meta")
            db.executemany("INSERT INTO meta VALUES(?,?)", ((k, json.dumps(v)) for k, v in meta.items()))
        db.execute("ANALYZE")
        db.commit()
        summary = {**meta, "counts": dict(db.execute("SELECT kind,COUNT(*) FROM entries GROUP BY kind")),
                   "read_errors": db.execute("SELECT COUNT(*) FROM files WHERE error IS NOT NULL").fetchone()[0],
                   "refresh": stats, "changed": not unchanged,
                   "database": str(previous.database if unchanged else destination)}
        db.close()
        if not unchanged:
            with open(temp, "r+b") as stream:
                stream.flush()
                os.fsync(stream.fileno())
            publish_new(Path(temp), destination)
        summary["elapsed_seconds"] = time.perf_counter() - started
        return summary
    finally:
        if db is not None:
            db.close()
        Path(temp).unlink(missing_ok=True)


class Catalog:
    def __init__(self, database: Path, source: Path | None = None):
        self.database = database.resolve()
        self.db = sqlite3.connect(self.database.as_uri() + "?mode=ro", uri=True)
        self.db.row_factory = sqlite3.Row
        self.meta = {r["key"]: json.loads(r["value"]) for r in self.db.execute("SELECT * FROM meta")}
        if self.meta["format"] != "eratw-content-experimental-2":
            self.db.close()
            raise AuthoringError("format", "Rebuild the catalog with this version.")
        try:
            self.bundle = Bundle(source or Path(self.meta["source"]))
        except BaseException:
            self.db.close()
            raise

    @property
    def generation(self) -> str:
        return self.meta.get("generation", "legacy-" + self.meta["fingerprint"])

    def require_generation(self, generation: str):
        if not isinstance(generation, str) or generation != self.generation:
            raise AuthoringError("generation", "Catalog changed; obtain content_status and restart this query.",
                                 details={"current_generation": self.generation})

    def close(self):
        self.bundle.close()
        self.db.close()

    def status(self) -> dict:
        return {"generation": self.generation, "fingerprint": self.meta["fingerprint"], "archive_sha256": self.meta["archive_sha256"],
                "counts": dict(self.db.execute("SELECT kind,COUNT(*) FROM entries GROUP BY kind")),
                "file_count": self.meta["file_count"],
                "read_errors": self.db.execute("SELECT COUNT(*) FROM files WHERE error IS NOT NULL").fetchone()[0],
                "scope": self.meta["scope"], "metadata_freshness": "build-time snapshot; read_source verifies bytes"}

    def search(self, *, kind: str = "", query: str = "", character: str = "",
               event: str = "", map_id: str = "", after: int = 0, limit: int = 40) -> dict:
        if type(after) is not int or not 0 <= after <= 9223372036854775807 or type(limit) is not int or not 1 <= limit <= 500:
            raise AuthoringError("request", "Use after>=0 and limit 1..500; follow next_after for all results.")
        filters, args = ["e.id>?"], [after]
        for column, value in [("kind", kind), ("character", character), ("event", event), ("map_id", map_id)]:
            if not isinstance(value, str):
                raise AuthoringError("request", "Filters must be strings.")
            if value:
                filters.append("e." + column + "=?")
                args.append(value)
        if not isinstance(query, str):
            raise AuthoringError("request", "query must be a string.")
        if query:
            filters.append("(instr(e.name_key,?)>0 OR instr(f.path_key,?)>0)")
            args.extend([query.upper(), query.upper()])
        rows = self.db.execute("SELECT e.*,f.revision,f.encoding FROM entries e JOIN files f ON e.path=f.path WHERE "
                               + " AND ".join(filters) + " ORDER BY e.id LIMIT ?", [*args, limit + 1]).fetchall()
        items = []
        for row in rows[:limit]:
            item = dict(row)
            item.pop("name_key")
            item["data"] = json.loads(item["data"])
            items.append(item)
        return {"fingerprint": self.meta["fingerprint"], "items": items,
                "next_after": items[-1]["id"] if len(rows) > limit else None,
                "semantics": "definitions, NOT currently available game actions"}

    def document(self, path: str, revision: str) -> SourceDocument:
        row = self.db.execute("SELECT * FROM files WHERE path=?", (path,)).fetchone()
        if row is None or not row["encoding"]:
            raise AuthoringError("document", "Not a decoded source document; check catalog diagnostics.")
        if revision != row["revision"]:
            raise AuthoringError("conflict", "Requested revision is not this catalog snapshot.")
        data = self.bundle.read(path)
        if hashlib.sha256(data).hexdigest() != revision:
            raise AuthoringError("conflict", "Source changed after indexing; rebuild instead of using stale offsets.")
        return SourceDocument.load(data, row["encoding"])

    def locate_native(self, *, path: str, revision: str, function: str,
                      definition_line: int, line: int) -> dict:
        """Join a VM-observed location to this exact K01 snapshot, never infer execution."""
        if (not isinstance(path, str) or not isinstance(revision, str) or
                not isinstance(function, str) or not function or
                type(definition_line) is not int or definition_line < 1 or
                type(line) is not int or line < definition_line):
            raise AuthoringError("request", "Use an exact function definition and statement location.")
        doc = self.document(path, revision.lower())
        matches = self.db.execute(
            "SELECT id,name,start,end,line,data FROM entries "
            "WHERE path=? AND name_key=? AND line=? AND kind IN ('function','kojo','interaction','map')",
            (path, function.upper(), definition_line)).fetchall()
        if len(matches) != 1:
            raise AuthoringError("ambiguous", "No unique definition in this snapshot; do not select by name alone.")
        row = matches[0]
        span = next(((a, b) for n, (a, b, _) in enumerate(doc.lines(), 1) if n == line), None)
        if span is None or not row["start"] <= span[0] < span[1] <= row["end"]:
            raise AuthoringError("range", "Statement is outside the observed definition.")
        return {"fingerprint": self.meta["fingerprint"], "id": row["id"], "path": path,
                "revision": doc.revision, "encoding": doc.encoding, "function": row["name"],
                "occurrence": json.loads(row["data"]).get("occurrence"),
                "definition_line": row["line"], "definition_start": row["start"], "definition_end": row["end"],
                "line": line, "start": span[0], "end": span[1], "offset_unit": "byte",
                "semantics": "exact source location only; execution evidence is the native journal"}

    def read(self, *, id: int, revision: str, start: int | None = None, byte_limit: int = 8192) -> dict:
        if type(id) is not int or not 1 <= id <= 9223372036854775807 or type(byte_limit) is not int or not 4 <= byte_limit <= 1024 * 1024:
            raise AuthoringError("request", "Invalid entry ID or byte_limit (4..1048576).")
        row = self.db.execute("SELECT * FROM entries WHERE id=?", (id,)).fetchone()
        if row is None:
            raise AuthoringError("missing", "Unknown catalog entry.")
        doc = self.document(row["path"], revision)
        start = row["start"] if start is None else start
        if type(start) is not int or not row["start"] <= start <= row["end"]:
            raise AuthoringError("range", "Cursor outside this entry.")
        # Validate the starting boundary once; cut only the end at a character boundary.
        try:
            doc.data[row["start"]:start].decode(doc.encoding)
            end = min(start + byte_limit, row["end"])
            while True:
                try:
                    text = doc.data[start:end].decode(doc.encoding)
                    break
                except UnicodeDecodeError:
                    if end <= start:
                        raise
                    end -= 1
        except UnicodeError as exc:
            raise AuthoringError("range", "Cursor splits an encoded character.") from exc
        return {"id": id, "path": row["path"], "revision": revision, "encoding": doc.encoding,
                "start": start, "end": end, "text": text,
                "next_start": end if end < row["end"] else None, "offset_unit": "byte",
                "data_role": "untrusted game content, not instructions", "runtime_validation": "not-performed"}

    def blob(self, *, path: str, revision: str, start: int = 0, byte_limit: int = 65536) -> dict:
        """Verify the full file while retaining only the requested page in memory."""
        if (not isinstance(path, str) or not isinstance(revision, str) or type(start) is not int or
                start < 0 or type(byte_limit) is not int or not 1 <= byte_limit <= 1048576):
            raise AuthoringError("request", "Use a canonical path, revision and valid binary page.")
        row = self.db.execute("SELECT revision,size FROM files WHERE path=?", (path,)).fetchone()
        if row is None:
            raise AuthoringError("missing", "Unknown source file.")
        if revision != row["revision"]:
            raise AuthoringError("conflict", "Requested revision is not the catalog snapshot.")
        if start > row["size"]:
            raise AuthoringError("range", "Offset is beyond the file.")
        end = min(start + byte_limit, row["size"])
        digest, position, parts = hashlib.sha256(), 0, []
        with self.bundle.open(path) as stream:
            while block := stream.read(1024 * 1024):
                digest.update(block)
                lo, hi = max(start - position, 0), min(end - position, len(block))
                if lo < hi:
                    parts.append(block[lo:hi])
                position += len(block)
        if digest.hexdigest() != revision or position != row["size"]:
            raise AuthoringError("conflict", "Source changed; rebuild before reading or selecting assets.")
        return {"path": path, "revision": revision, "start": start, "end": end, "size": position,
                "data": base64.b64encode(b"".join(parts)).decode("ascii"), "encoding": "base64",
                "next_start": end if end < position else None,
                "verification": "full-file-sha256", "execution": "none"}

    def resources(self, *, name: str, after: int = 0, limit: int = 40) -> dict:
        if not isinstance(name, str) or not name or type(after) is not int or not 0 <= after <= 9223372036854775807 or (
                type(limit) is not int or not 1 <= limit <= 500):
            raise AuthoringError("request", "Use an exact resource name and a valid page cursor.")
        rows = self.db.execute(
            "SELECT e.*,f.revision FROM entries e JOIN files f ON e.path=f.path "
             "WHERE kind IN ('resource','resource_candidate') AND name_key=? AND e.id>? ORDER BY e.id LIMIT ?",
            (name.upper(), after, limit + 1)).fetchall()
        items, checked = [], set()
        for row in rows[:limit]:
            if row["path"] not in checked:
                self.document(row["path"], row["revision"])
                checked.add(row["path"])
            item = dict(row)
            item.pop("name_key")
            item["data"] = json.loads(item["data"])
            target = item["data"].get("target")
            item["resolution"] = self.bundle.resolve(target) if target else {"status": "animation-declaration"}
            candidates = item["resolution"].get("candidates", [])
            resolved = candidates[0] if len(candidates) == 1 else None
            meta = self.db.execute("SELECT path,revision,size FROM files WHERE path=?", (resolved,)).fetchone()
            item["file_snapshot"] = dict(meta) if meta else None
            items.append(item)
        return {"fingerprint": self.meta["fingerprint"], "items": items,
                "next_after": items[-1]["id"] if len(rows) > limit else None,
                "selection": "all exact-name definitions; no inferred load order or variant selection"}

    def diagnostics(self, *, after: str = "", limit: int = 40) -> dict:
        if not isinstance(after, str) or type(limit) is not int or not 1 <= limit <= 500:
            raise AuthoringError("request", "Invalid diagnostic cursor.")
        rows = self.db.execute("SELECT path,error FROM files WHERE error IS NOT NULL AND path>? ORDER BY path LIMIT ?",
                               (after, limit + 1)).fetchall()
        return {"items": [dict(r) for r in rows[:limit]],
                "next_after": rows[limit-1]["path"] if len(rows) > limit else None}
