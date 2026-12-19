"""Prepare explicitly selected local backgrounds for the existing dot UI profile.

Run `python -m tools.content.backdrops --help`. This offline tool never executes
ERB, a game executable or imported Godot code, and does not change VM rules.
"""
from __future__ import annotations
import argparse
from contextlib import ExitStack
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
import zipfile
from tools.authoring.document import AuthoringError
from tools.authoring.publication import publish_new
from .source import Bundle
from .pck import Pck
from .raster import candidates, image_module, load_asset

# Existing consumer: #28 NextWorkbench.Backdrop.cs @ 6f214129. Not global art limits.
MAX_PROFILE = 32 * 1024
MAX_PNG = 12 * 1024 * 1024
MAX_PIXELS = 8_400_000


def load_json(text: str):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise AuthoringError("request", "Duplicate JSON key: " + key)
            value[key] = item
        return value
    return json.loads(text, object_pairs_hook=unique)

def selection_failure(kind: str, name: str, error: AuthoringError) -> dict:
    return {"kind": kind, "name": name, "code": error.code, "message": str(error)}


def require_valid_selections(failures: list[dict]) -> None:
    if failures:
        first = failures[0]
        raise AuthoringError(first["code"], first["message"], details={"failures": failures})


def export_error(error: Exception) -> dict:
    result = {"code": getattr(error, "code", "io"), "message": str(error)}
    if details := getattr(error, "details", None):
        result["details"] = details
    return result


def inspect(source, path: str, *, frame: int | None = None) -> dict:
    image, info = load_asset(source, path, frame=frame)
    try:
        return {**info, "pixel_sha256": hashlib.sha256(image.convert("RGBA").tobytes()).hexdigest(),
                "runtime_validation": "not-performed", "redistribution_authorized": False}
    finally:
        image.close()


def _numbers(value, count: int, name: str):
    if not isinstance(value, list) or len(value) != count or any(type(v) is not int for v in value):
        raise AuthoringError("request", f"{name} requires {count} integers.")
    return value


def _png(image, selection: dict) -> bytes:
    Image = image_module()
    image = image.convert("RGBA")
    try:
        if "crop" in selection:
            x, y, w, h = _numbers(selection["crop"], 4, "crop")
            if min(x, y) < 0 or min(w, h) <= 0 or x + w > image.width or y + h > image.height:
                raise AuthoringError("image", "Crop is outside the image; no implicit clipping or padding.")
            cropped = image.crop((x, y, x + w, y + h))
            image.close()
            image = cropped
        if "fit" in selection:
            w, h = _numbers(selection["fit"], 2, "fit")
            if min(w, h) <= 0:
                raise AuthoringError("request", "fit dimensions must be positive.")
            image.thumbnail((w, h), Image.Resampling.LANCZOS)
        if max(image.size) > 4096 or image.width * image.height > MAX_PIXELS:
            raise AuthoringError("consumer", "Current UI image limit exceeded; select an explicit fit box.")
        out = io.BytesIO()
        image.save(out, format="PNG")
        data = out.getvalue()
        if len(data) > MAX_PNG:
            raise AuthoringError("consumer", "Current UI PNG byte limit exceeded; select an explicit fit box.")
        return data
    finally:
        image.close()


def _write(path: Path, data: bytes):
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def export(sources: dict, plan: dict, destination: Path) -> dict:
    """Publish a complete immutable directory; never overwrite an existing package."""
    started = time.perf_counter()
    if not isinstance(plan, dict) or set(plan) != {"observation", "scenes"}:
        raise AuthoringError("request", "Expected observation and scenes, without extra fields.")
    watch, scenes = plan["observation"], plan["scenes"]
    if not isinstance(watch, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", watch):
        raise AuthoringError("request", "Observation must be a configured native observation key.")
    if not isinstance(scenes, dict) or not 1 <= len(scenes) <= 128:
        raise AuthoringError("consumer", "Current UI supports 1..128 explicit scene mappings.")
    for scene, selection in scenes.items():
        if (not isinstance(scene, str) or not 1 <= len(scene.encode("utf-16-le")) // 2 <= 80
                or any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in scene)):
            raise AuthoringError("request", "Invalid observed scene value.")
        if (not isinstance(selection, dict) or not {"source", "path", "revision"} <= selection.keys()
                or selection.keys() - {"source", "path", "revision", "crop", "fit", "frame"}
                or any(not isinstance(selection[k], str) for k in ("source", "path", "revision"))
                or selection["source"] not in sources):
            raise AuthoringError("request", "Each scene needs a known source, path, revision and optional crop/fit/frame.")
    destination = destination.absolute()
    if destination.exists() or destination.is_symlink():
        raise AuthoringError("exists", "Choose a new output directory; old packages are immutable.")
    for source in sources.values():
        if isinstance(source, Bundle) and source.location.is_dir() and destination.resolve().is_relative_to(source.location):
            raise AuthoringError("path", "Export outside the original game root.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".backdrops-", dir=destination.parent) as temp:
        stage = Path(temp) / "package"
        stage.mkdir()
        profile, provenance, emitted = {"observation": watch, "scenes": {}}, {}, {}
        # Cache output identity/metadata only, not all decoded textures.
        prepared, failures = {}, []
        for scene, selection in scenes.items():
            identity = json.dumps(selection, sort_keys=True, ensure_ascii=False)
            if identity not in prepared:
                source = sources[selection["source"]]
                try:
                    image, info = load_asset(source, selection["path"], frame=selection.get("frame"))
                    try:
                        if info["revision"] != selection["revision"]:
                            raise AuthoringError("conflict", "Selected asset changed; inspect and explicitly select it again.")
                        data = _png(image, selection)
                    finally:
                        image.close()
                except AuthoringError as error:
                    failures.append(selection_failure("scene", scene, error))
                    continue
                digest = hashlib.sha256(data).hexdigest()
                filename = "bg-" + digest + ".png"
                if filename not in emitted:
                    _write(stage / filename, data)
                    emitted[filename] = len(data)
                prepared[identity] = (filename, {**info, "source": selection["source"],
                    "crop": selection.get("crop"), "fit": selection.get("fit"),
                    "png_sha256": digest, "png_bytes": len(data)})
            filename, info = prepared[identity]
            profile["scenes"][scene] = filename
            provenance[scene] = info
        require_valid_selections(failures)
        profile_data = json.dumps(profile, ensure_ascii=False, indent=2).encode("utf-8")
        if len(profile_data) > MAX_PROFILE:
            raise AuthoringError("consumer", "Current UI profile exceeds 32 KiB; no mappings were dropped.")
        manifest = {"format": "eratw-local-backdrops-experimental-1", "observation": watch,
                    "profile_sha256": hashlib.sha256(profile_data).hexdigest(), "scenes": provenance,
                    "redistribution_authorized": False, "world_rules": "unchanged"}
        _write(stage / "provenance.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))
        _write(stage / "background-map.json", profile_data)
        publish_new(stage, destination)
    return {"profile": str(destination / "background-map.json"), "scenes": len(scenes),
            "images": len(emitted), "png_bytes": sum(emitted.values()),
            "elapsed_seconds": time.perf_counter() - started,
            "gpu_presentation": "not-performed", "redistribution_authorized": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--era", type=Path, help="Original ERA ZIP or active directory (read only)")
    parser.add_argument("--sandbox", type=Path, help="Locally unpacked EXE/PCK (read only; never executed)")
    commands = parser.add_subparsers(dest="command", required=True)
    for operation in ("list", "inspect"):
        command = commands.add_parser(operation)
        command.add_argument("--source", choices=("era", "sandbox"), required=True)
        if operation == "list":
            command.add_argument("--query", default="")
            command.add_argument("--after", default="")
            command.add_argument("--limit", default=50, type=int)
        else:
            command.add_argument("--path", required=True)
            command.add_argument("--frame", type=int, help="Explicit frame for an animated source")
    create = commands.add_parser("export")
    create.add_argument("--selection", type=Path, required=True)
    create.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        with ExitStack() as stack:
            sources = {}
            if args.era:
                sources["era"] = stack.enter_context(Bundle(args.era))
            if args.sandbox:
                sources["sandbox"] = stack.enter_context(Pck(args.sandbox))
            if args.command == "export":
                result = export(sources, load_json(args.selection.read_text("utf-8")), args.output)
            elif args.source not in sources:
                raise AuthoringError("request", "Specify the selected local source.")
            elif args.command == "list":
                result = candidates(sources[args.source], query=args.query, after=args.after, limit=args.limit)
            else:
                result = inspect(sources[args.source], args.path, frame=args.frame)
        print(json.dumps({"ok": True, "result": result}, ensure_ascii=False))
        return 0
    except (AuthoringError, OSError, ValueError, zipfile.BadZipFile) as exc:
        print(json.dumps({"ok": False, "error": export_error(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
