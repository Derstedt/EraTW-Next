"""Versioned sprite definitions and pixels from existing ERA/PCK resource tables.

This is an offline asset reader, not a character-state evaluator or native renderer.
"""
from __future__ import annotations
import hashlib
import json
from pathlib import PurePosixPath
from tools.authoring.document import AuthoringError, SourceDocument
from .pck import Pck
from .readers import resource_records
from .raster import image_module, load_asset
from .source import canonical

DEFAULT_PIXELS = 64_000_000


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def identity(value) -> str:
    return digest(json.dumps(value, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":")).encode("utf-8"))


def tables(source, *, query: str = "", after: str = "", limit: int = 40) -> dict:
    if (not isinstance(query, str) or not isinstance(after, str) or
            type(limit) is not int or not 1 <= limit <= 500):
        raise AuthoringError("request", "Use string query/after and limit 1..500.")
    paths = [n for n in source.names if n > after and query.casefold() in n.casefold()
             and PurePosixPath(n).suffix.casefold() in {".csv", ".xml"}
             and (isinstance(source, Pck) or n.casefold().startswith("resources/"))]
    return {"paths": paths[:limit], "next_after": paths[limit-1] if len(paths) > limit else None,
            "semantics": "descriptor candidates; inspect before selecting"}


def definitions(source, descriptor: str, encoding: str | None = None) -> dict:
    """Preserve duplicates and optional definitions, grouping only declared frames."""
    canonical(descriptor)
    if PurePosixPath(descriptor).suffix.casefold() not in {".csv", ".xml"}:
        raise AuthoringError("descriptor", "Select a CSV/XML resource descriptor.")
    data = source.read(descriptor)
    doc = SourceDocument.load(data, encoding)
    try:
        rows = list(resource_records(descriptor, doc))
    except (ValueError, SyntaxError) as exc:
        raise AuthoringError("descriptor", str(exc)) from exc
    items, current = [], {}
    for row in rows:
        optional = row["kind"] == "resource_candidate"
        role = row["data"]["role"]
        if role == "frame":
            owner = current.get(optional)
            if owner is None or owner["name"].upper() != row["name"].upper():
                raise AuthoringError("descriptor", "Frame has no unambiguous animation declaration.")
            owner["frames"].append(row)
        else:
            item = {"entry": len(items), "name": row["name"], "optional": optional,
                    "record": row, "frames": [] if role == "animation" else [row]}
            items.append(item)
            current[optional] = item if role == "animation" else None
    return {"descriptor": descriptor, "descriptor_revision": digest(data),
            "encoding": doc.encoding, "items": items}


def page(value: dict, *, after: int = 0, limit: int = 40,
         expected_revision: str | None = None) -> dict:
    if type(after) is not int or after < 0 or type(limit) is not int or not 1 <= limit <= 500:
        raise AuthoringError("request", "Use after>=0 and limit 1..500.")
    if after and expected_revision is None:
        raise AuthoringError("request", "Continue with the descriptor_revision from the first page.")
    if expected_revision is not None and expected_revision != value["descriptor_revision"]:
        raise AuthoringError("conflict", "Descriptor changed between pages; start a new listing.")
    items = value["items"][after:after + limit]
    return {**value, "items": items,
            "next_after": after + limit if after + limit < len(value["items"]) else None,
            "semantics": "explicit definitions, not selected character state or runtime load order"}


def integers(values: list, count: int) -> list[int] | None:
    if len(values) < count:
        return None
    try:
        # Match the fixed loader's decimal Int32 fields, not Python's permissive underscores.
        if any(not isinstance(v, str) or not v.strip().lstrip("+-").isascii() or
               not v.strip().lstrip("+-").isdigit() for v in values[:count]):
            return None
        result = [int(v) for v in values[:count]]
        return result if all(-2147483648 <= v <= 2147483647 for v in result) else None
    except ValueError:
        return None


def geometry(row: dict, size: tuple[int, int], animated: bool) -> dict:
    """Model documented numeric CSV fields; report defaults and uninterpreted data."""
    params = row["data"]["parameters"]
    notes = []
    rect = [0, 0, *size]
    parsed = integers(params, 4)
    if parsed is not None:
        rect = parsed
    elif params and any(params):
        notes.append("rectangle-defaulted-to-whole-image-by-fixed-csv-loader")
    if min(rect[2:]) <= 0:
        raise AuthoringError("geometry", "Sprite width and height must be positive.")
    offset = integers(params[4:], 2) if len(params) >= 6 else None
    if offset is None:
        offset = [0, 0]
        if len(params) > 4:
            notes.append("offset-defaulted-to-zero-by-fixed-csv-loader")
    delay = 1000
    if len(params) >= 7:
        value = integers(params[6:], 1)
        if value is None:
            if animated:
                raise AuthoringError("geometry", "Invalid animation delay; native behavior is not guessed.")
            # TryParse failure does not reject a static sprite in the fixed loader.
            # Its unused delay field is frequently empty after a trailing comma.
            notes.append("unparsed-delay-field-unused-by-static-sprite")
        elif value[0] <= 0:
            raise AuthoringError("geometry", "Frame delay must be positive in the fixed CSV loader.")
        else:
            delay = value[0]
    dest = integers(params[7:], 2) if len(params) >= 9 else None
    if dest is None or min(dest) <= 0:
        dest = rect[2:]
        if len(params) > 7:
            notes.append("destination-size-defaulted-to-region-by-fixed-csv-loader")
    if animated and dest != rect[2:]:
        notes.append("destination-size-not-used-by-fixed-animation-loader")
        dest = rect[2:]
    if len(params) > 9:
        notes.append("uninterpreted-trailing-fields-preserved")
    return {"rect": rect, "offset": offset, "destination_size": dest,
            "duration_ms": delay if animated else None,
            "parameters": params, "notes": notes}


def checked_area(size, maximum: int):
    if type(maximum) is not int or maximum < 1:
        raise AuthoringError("request", "max_pixels must be a positive allocation budget.")
    if len(size) != 2 or any(type(v) is not int or v <= 0 for v in size):
        raise AuthoringError("geometry", "Image dimensions must be positive integers.")
    if size[0] * size[1] > maximum:
        raise AuthoringError("budget", "Image exceeds max_pixels; choose an explicit larger offline allocation budget.")


class SpriteReader:
    """One operation, one decoded atlas cache; no persistent cache or background IO."""

    def __init__(self, sources: dict, *, max_pixels: int = DEFAULT_PIXELS):
        checked_area((1, 1), max_pixels)
        self.sources = sources
        self.max_pixels = max_pixels
        self.documents = {}
        self.dependencies = {}
        self._atlas = None
        self._atlas_key = None
        self._atlas_info = None
        self._folded = {}
        for name, source in sources.items():
            if isinstance(source, Pck):
                folded = {}
                for path in source.names:
                    folded.setdefault(path.casefold(), []).append(path)
                self._folded[name] = folded

    def _remember(self, source: str, dependencies: dict):
        for path, revision in dependencies.items():
            key = (source, path)
            prior = self.dependencies.setdefault(key, revision)
            if prior != revision:
                raise AuthoringError("conflict", "One source changed within this operation.")

    def _document(self, source: str, descriptor: str, encoding: str | None):
        key = (source, descriptor, encoding)
        if key not in self.documents:
            value = definitions(self.sources[source], descriptor, encoding)
            self._remember(source, {descriptor: value["descriptor_revision"]})
            self.documents[key] = value
        return self.documents[key]

    def _resolve(self, source: str, target: str) -> tuple[str, str]:
        canonical(target)
        provider = self.sources[source]
        if isinstance(provider, Pck):
            # A Godot import mapping is authoritative when it exists; do not infer CTEX names.
            for candidate in (target + ".import", target):
                if candidate in provider.entries:
                    return candidate, "import-remap" if candidate.endswith(".import") else "exact"
            candidates = self._folded[source].get((target + ".import").casefold(), [])
            if not candidates:
                candidates = self._folded[source].get(target.casefold(), [])
            if len(candidates) == 1:
                return candidates[0], "unique-case-fallback"
            raise AuthoringError("resource", "Missing or ambiguous image/import reference.")
        result = provider.resolve(target)
        if len(result.get("candidates", [])) != 1:
            raise AuthoringError("resource", "Missing or ambiguous image reference: " + result["status"])
        return result["candidates"][0], result["status"]

    def _load(self, source: str, target: str):
        path, resolution = self._resolve(source, target)
        key = (source, path)
        if key != self._atlas_key:
            self.close()
            image, info = load_asset(self.sources[source], path)
            try:
                self._atlas = image.convert("RGBA")
            finally:
                image.close()
            self._atlas_key, self._atlas_info = key, info
        self._remember(source, self._atlas_info["dependencies"])
        return self._atlas, self._atlas_info, resolution

    def inspect(self, source: str, descriptor: str, entry: int, *,
                encoding: str | None = None, bounds: str = "strict",
                descriptor_revision: str | None = None, consume=None) -> dict:
        """consume(image, metadata) may emit each frame; images close after the callback."""
        if not isinstance(source, str) or source not in self.sources:
            raise AuthoringError("request", "Specify a configured local source.")
        if not isinstance(descriptor, str) or (encoding is not None and not isinstance(encoding, str)):
            raise AuthoringError("request", "Descriptor and optional encoding must be strings.")
        if not isinstance(bounds, str) or bounds not in {"strict", "transparent-pad"}:
            raise AuthoringError("request", "bounds must be strict or explicitly transparent-pad.")
        table = self._document(source, descriptor, encoding)
        if descriptor_revision is not None and descriptor_revision != table["descriptor_revision"]:
            raise AuthoringError("conflict", "Descriptor changed after selection; list it again.")
        if type(entry) is not int or not 0 <= entry < len(table["items"]):
            raise AuthoringError("request", "Entry is outside this descriptor.")
        selected = table["items"][entry]
        animated = selected["record"]["data"]["role"] == "animation"
        canvas = None
        if animated:
            canvas = integers(selected["record"]["data"]["parameters"], 2)
            if canvas is None:
                raise AuthoringError("geometry", "Animation needs an explicit numeric canvas.")
            if min(canvas) <= 0:
                raise AuthoringError("geometry", "Animation canvas dimensions must be positive.")
        if not selected["frames"]:
            raise AuthoringError("geometry", "Animation has no frames; no still image was substituted.")
        deps = {descriptor: table["descriptor_revision"]}
        frames = []
        for index, row in enumerate(selected["frames"]):
            image, asset, resolution = self._load(source, row["data"]["target"])
            deps.update(asset["dependencies"])
            info = geometry(row, image.size, animated)
            x, y, w, h = info["rect"]
            checked_area((w, h), self.max_pixels)
            outside = x < 0 or y < 0 or x + w > image.width or y + h > image.height
            if outside and bounds == "strict":
                raise AuthoringError("bounds", "Region extends outside atlas; select transparent-pad explicitly to derive a preview.")
            crop = image.crop((x, y, x + w, y + h))
            try:
                frame = {"frame": index, **info, "asset": asset, "resolution": resolution,
                         "source_line": row["line"], "source_start": row["start"], "source_end": row["end"],
                         "outside_atlas": outside, "bounds": bounds,
                         "pixel_sha256": digest(crop.tobytes())}
                if consume is not None:
                    frame.update(consume(crop, frame))
                frames.append(frame)
            finally:
                crop.close()
        value = {"source": source, "descriptor": descriptor, "entry": entry,
                 "descriptor_revision": table["descriptor_revision"], "encoding": table["encoding"],
                 "name": selected["name"], "optional": selected["optional"],
                 "record": selected["record"], "animated": animated, "canvas": canvas,
                 "frames": frames, "dependencies": deps}
        value["revision"] = identity({"reader": "sprite-assets-1", "source": source,
                                      "entry": entry, "encoding": table["encoding"], "dependencies": deps})
        return value

    def verify(self):
        """Detect intervening changes; not an atomic multi-file filesystem snapshot."""
        for (source, path), expected in self.dependencies.items():
            if digest(self.sources[source].read(path)) != expected:
                raise AuthoringError("conflict", "Selected source changed before publication.")

    def close(self):
        if self._atlas is not None:
            self._atlas.close()
        self._atlas = self._atlas_key = self._atlas_info = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
