"""Decode local raster/CTEX data without running Godot resources or scripts."""
from __future__ import annotations
import re
import hashlib
import io
import json
import struct
from pathlib import PurePosixPath
from tools.authoring.document import AuthoringError
from .pck import Pck
from .source import canonical

RASTER = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}


def candidates(source, *, query: str = "", after: str = "", limit: int = 50) -> dict:
    if type(limit) is not int or not 1 <= limit <= 500:
        raise AuthoringError("request", "Use limit 1..500 and follow next_after.")
    names = [n for n in source.names if n > after and query.casefold() in n.casefold()
             and (PurePosixPath(n).suffix.casefold() in RASTER or
                  (isinstance(source, Pck) and n.endswith(".import") and
                   PurePosixPath(n[:-7]).suffix.casefold() in RASTER))]
    page = names[:limit]
    return {"paths": page, "next_after": page[-1] if len(names) > limit else None,
            "semantics": "image candidates, not character/location bindings or quality rankings"}


def image_module():
    try:
        from PIL import Image
    except ImportError as exc:
        raise AuthoringError("dependency", "Install tools/content/requirements-audit.txt to decode images.") from exc
    return Image


def _raster(data: bytes, frame: int | None = None):
    Image = image_module()
    # verify() checks PNG ancillary CRCs too; load() alone can accept a damaged profile.
    image = None
    try:
        with Image.open(io.BytesIO(data)) as check:
            check.verify()
        image = Image.open(io.BytesIO(data))
        count = getattr(image, "n_frames", 1)
        if frame is None:
            if count != 1:
                raise AuthoringError("image", f"Animated image has {count} frames; select frame explicitly.")
            frame = 0
        if type(frame) is not int or not 0 <= frame < count:
            raise AuthoringError("image", "Selected frame is outside the image.")
        image.seek(frame)
        image.load()
        image.info["source_frames"] = count
        return image
    except BaseException as exc:
        if image is not None:
            image.close()
        if isinstance(exc, (OSError, ValueError, SyntaxError, Image.DecompressionBombError)):
            raise AuthoringError("image", "Raster decode failed: " + str(exc)) from exc
        raise


def _ctex(data: bytes):
    if len(data) < 52 or data[:4] != b"GST2" or struct.unpack_from("<I", data, 4)[0] != 1:
        raise AuthoringError("image", "Unsupported or truncated CTEX header.")
    display_size = struct.unpack_from("<II", data, 8)
    kind, width, height, mipmaps, pixel_format = struct.unpack_from("<IHHII", data, 36)
    if kind not in (1, 2):
        raise AuthoringError("image", "CTEX uses a native/GPU codec, not PNG/WebP; use its native image exporter.")
    if width == 0 or height == 0 or mipmaps > max(width, height).bit_length() - 1:
        raise AuthoringError("image", "Invalid CTEX dimensions or mip count.")
    position, top = 52, None
    try:
        for index in range(mipmaps + 1):
            if position + 4 > len(data):
                raise AuthoringError("image", "Truncated CTEX mip length.")
            size = struct.unpack_from("<I", data, position)[0]
            position += 4
            if size > len(data) - position:
                raise AuthoringError("image", "Truncated CTEX mip payload.")
            image = _raster(data[position:position + size])
            position += size
            expected = (max(1, width >> index), max(1, height >> index))
            if image.size != expected or image.format != ("PNG" if kind == 1 else "WEBP"):
                image.close()
                raise AuthoringError("image", "CTEX mip dimensions or codec disagree with the header.")
            if index == 0:
                top = image
            else:
                image.close()
        if position != len(data):
            raise AuthoringError("image", "Unexpected CTEX trailing data.")
        return top, {"container": "ctex", "codec": "PNG" if kind == 1 else "WEBP",
                     "display_size": list(display_size), "mipmaps": mipmaps, "pixel_format": pixel_format}
    except BaseException:
        if top is not None:
            top.close()
        raise


def load_asset(source, path: str, *, frame: int | None = None):
    """Return a loaded image + immutable dependency identity, including import remaps."""
    canonical(path)
    data = source.read(path)
    dependencies = {path: hashlib.sha256(data).hexdigest()}
    actual = path
    if isinstance(source, Pck) and path.endswith(".import"):
        # Godot ConfigFile is not INI: metadata may contain a multi-line Variant.
        # Read only the two required string assignments, never evaluate that Variant.
        text = data.rstrip(b"\0").decode("utf-8")
        sections = re.findall(r"(?ms)^\[remap\][ \t]*\r?\n(.*?)(?=^\[|\Z)", text)
        try:
            if len(sections) != 1:
                raise ValueError("Expected one remap section")
            pairs = re.findall(r"(?m)^(type|path)[ \t]*=[ \t]*(.+)$", sections[0])
            values = {k: json.loads(v) for k, v in pairs}
            if len(pairs) != 2 or values.get("type") != "CompressedTexture2D" or not isinstance(values.get("path"), str):
                raise ValueError("Expected one type and one path")
            actual = canonical(values["path"].removeprefix("res://"))
        except (ValueError, KeyError) as exc:
            raise AuthoringError("image", "Expected one ordinary CompressedTexture2D import remap.") from exc
        data = source.read(actual)
        dependencies[actual] = hashlib.sha256(data).hexdigest()
    if data.startswith(b"GST2"):
        if frame is not None and (type(frame) is not int or frame != 0):
            raise AuthoringError("image", "CTEX mip levels are not animation frames; select frame 0 or omit it.")
        image, info = _ctex(data)
    else:
        image, info = _raster(data, frame), {"container": "raster"}
    info.update({"selected_frame": frame if frame is not None else 0,
                 "source_frames": image.info.get("source_frames", 1)})
    identity = json.dumps(dependencies, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return image, {"path": path, "resolved_path": actual, "revision": hashlib.sha256(identity).hexdigest(),
                   "dependencies": dependencies, "size": list(image.size), **info}
