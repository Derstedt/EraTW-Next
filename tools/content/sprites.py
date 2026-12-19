"""Export local versioned sprite frames and explicit layered previews.

Run python -m tools.content.sprites --help. No game/EXE/script execution, UI changes,
world-state inference or redistribution permission is implied.
"""
from __future__ import annotations
import argparse
from contextlib import ExitStack
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import zipfile
from tools.authoring.document import AuthoringError
from tools.authoring.publication import publish_new
from .backdrops import export_error, load_json, require_valid_selections, selection_failure
from .pck import Pck
from .raster import image_module
from .source import Bundle
from .sprite_assets import DEFAULT_PIXELS, SpriteReader, checked_area, definitions, digest, page, tables


def _write(path: Path, data: bytes):
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def _emit(stage: Path, emitted: dict, image, prefix: str) -> dict:
    with io.BytesIO() as out:
        image.save(out, format="PNG")
        data = out.getvalue()
    sha = digest(data)
    filename = prefix + "-" + sha + ".png"
    if filename not in emitted:
        _write(stage / filename, data)
        emitted[filename] = len(data)
    return {"file": filename, "png_sha256": sha, "png_bytes": len(data)}


def _pair(value, label):
    if not isinstance(value, list) or len(value) != 2 or any(type(x) is not int for x in value):
        raise AuthoringError("request", label + " requires two integers.")
    return value


def compose(stage: Path, sprites: dict, spec: dict, maximum: int):
    """Return a preview and its logical top-left origin. No automatic layer ordering."""
    if not isinstance(spec, dict) or "layers" not in spec or spec.keys() - {"layers", "sampling"}:
        raise AuthoringError("request", "Preview requires ordered layers and optional explicit sampling.")
    layers = spec["layers"]
    sampling = spec.get("sampling")
    if sampling is not None and (not isinstance(sampling, str) or sampling not in {"nearest", "bilinear", "lanczos"}):
        raise AuthoringError("request", "Unknown preview sampling.")
    if not isinstance(layers, list) or not layers:
        raise AuthoringError("request", "Preview layers must be a nonempty ordered list.")
    prepared = []
    left = top = right = bottom = 0
    for layer in layers:
        if (not isinstance(layer, dict) or "sprite" not in layer or
                layer.keys() - {"sprite", "frame", "translate"} or
                not isinstance(layer["sprite"], str) or layer["sprite"] not in sprites):
            raise AuthoringError("request", "Preview layer needs a known sprite and optional frame/translate.")
        sprite = sprites[layer["sprite"]]
        if sprite["animated"] and "frame" not in layer:
            raise AuthoringError("request", "Choose an animation frame for the still preview; the package keeps all frames.")
        number = layer.get("frame", 0)
        if type(number) is not int or not 0 <= number < len(sprite["frames"]):
            raise AuthoringError("request", "Preview frame is outside the sprite.")
        frame = sprite["frames"][number]
        dx, dy = _pair(layer.get("translate", [0, 0]), "translate")
        x, y = frame["offset"][0] + dx, frame["offset"][1] + dy
        width, height = frame["destination_size"]
        if [width, height] != frame["rect"][2:] and sampling is None:
            raise AuthoringError("request", "Destination scaling requires explicit preview sampling; native filter is not guessed.")
        left, top = min(left, x, dx), min(top, y, dy)
        right, bottom = max(right, x + width), max(bottom, y + height)
        if sprite["canvas"]:
            right = max(right, dx + sprite["canvas"][0])
            bottom = max(bottom, dy + sprite["canvas"][1])
        prepared.append((frame, x, y, width, height))
    checked_area((right - left, bottom - top), maximum)
    Image = image_module()
    canvas = Image.new("RGBA", (right - left, bottom - top), (0, 0, 0, 0))
    try:
        for frame, x, y, width, height in prepared:
            with Image.open(stage / frame["file"]) as stored:
                image = stored.convert("RGBA")
            try:
                if image.size != (width, height):
                    resized = image.resize((width, height), {
                        "nearest": Image.Resampling.NEAREST, "bilinear": Image.Resampling.BILINEAR,
                        "lanczos": Image.Resampling.LANCZOS}[sampling])
                    image.close()
                    image = resized
                canvas.alpha_composite(image, dest=(x - left, y - top))
            finally:
                image.close()
        return canvas, {"origin": [left, top], "size": list(canvas.size), "layers": layers,
                        "sampling": sampling, "pixel_sha256": digest(canvas.tobytes()),
                        "semantics": "explicit source-over preview; union includes origin and animation canvas, not native draw verification"}
    except BaseException:
        canvas.close()
        raise


def export(sources: dict, plan: dict, destination: Path, *, max_pixels: int = DEFAULT_PIXELS) -> dict:
    started = time.perf_counter()
    checked_area((1, 1), max_pixels)
    if not isinstance(plan, dict) or "sprites" not in plan or plan.keys() - {"sprites", "previews"}:
        raise AuthoringError("request", "Expected sprites and optional previews.")
    choices, previews = plan["sprites"], plan.get("previews", {})
    if not isinstance(choices, dict) or not choices or not isinstance(previews, dict):
        raise AuthoringError("request", "Sprites must be a nonempty object; previews must be an object.")
    for name in [*choices, *previews]:
        if not isinstance(name, str) or not name:
            raise AuthoringError("request", "Aliases must be nonempty strings; they are not filenames.")
    for selection in choices.values():
        if (not isinstance(selection, dict) or
                not {"source", "descriptor", "entry", "revision"} <= selection.keys() or
                selection.keys() - {"source", "descriptor", "entry", "revision", "encoding", "bounds"} or
                not isinstance(selection["revision"], str)):
            raise AuthoringError("request", "Each sprite needs source, descriptor, entry, revision, optional encoding/bounds.")
    destination = destination.absolute()
    if destination.exists() or destination.is_symlink():
        raise AuthoringError("exists", "Choose a new package directory.")
    for source in sources.values():
        if isinstance(source, Bundle) and source.location.is_dir() and destination.resolve().is_relative_to(source.location):
            raise AuthoringError("path", "Export outside the original game root.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".sprites-", dir=destination.parent) as temp, SpriteReader(
            sources, max_pixels=max_pixels) as reader:
        stage = Path(temp) / "package"
        stage.mkdir()
        emitted, results, rendered = {}, {}, {}
        prepared, failures = {}, []
        for name, selection in choices.items():
            key = json.dumps(selection, ensure_ascii=False, sort_keys=True)
            if key not in prepared:
                try:
                    info = reader.inspect(selection["source"], selection["descriptor"], selection["entry"],
                                          encoding=selection.get("encoding"), bounds=selection.get("bounds", "strict"),
                                          consume=lambda image, frame: _emit(stage, emitted, image, "sprite"))
                    if info["revision"] != selection["revision"]:
                        raise AuthoringError("conflict", "Sprite dependencies changed; inspect and explicitly select again.")
                except AuthoringError as error:
                    failures.append(selection_failure("sprite", name, error))
                    continue
                prepared[key] = info
            results[name] = prepared[key]
        for name, spec in previews.items():
            try:
                image, info = compose(stage, results, spec, max_pixels)
            except AuthoringError as error:
                failures.append(selection_failure("preview", name, error))
                continue
            try:
                rendered[name] = {**info, **_emit(stage, emitted, image, "preview")}
            finally:
                image.close()
        require_valid_selections(failures)
        reader.verify()
        manifest = {"format": "eratw-local-sprites-experimental-1", "sprites": results, "previews": rendered,
                    "redistribution_authorized": False, "runtime_validation": "not-performed",
                    "color_management": "decoded channel values; no display/profile conversion",
                    "world_rules": "unchanged"}
        data = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
        _write(stage / "sprites.json", data)
        publish_new(stage, destination)
    return {"manifest": str(destination / "sprites.json"), "manifest_sha256": digest(data),
            "sprites": len(results), "frames": sum(len(i["frames"]) for i in results.values()),
            "previews": len(rendered), "images": len(emitted), "png_bytes": sum(emitted.values()),
            "elapsed_seconds": time.perf_counter() - started,
            "runtime_validation": "not-performed", "redistribution_authorized": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--era", type=Path)
    parser.add_argument("--sandbox", type=Path)
    parser.add_argument("--max-pixels", type=int, default=DEFAULT_PIXELS,
                        help="Explicit offline per-image allocation budget; never downsamples.")
    commands = parser.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("tables")
    listing.add_argument("--source", required=True, choices=("era", "sandbox"))
    listing.add_argument("--query", default="")
    listing.add_argument("--after", default="")
    listing.add_argument("--limit", type=int, default=40)
    for command in ("list", "inspect"):
        sub = commands.add_parser(command)
        sub.add_argument("--source", required=True, choices=("era", "sandbox"))
        sub.add_argument("--descriptor", required=True)
        sub.add_argument("--encoding", help="Explicit legacy encoding; never guessed")
        sub.add_argument("--descriptor-revision", help="Required to continue a listing; also guards inspect entry identity")
        if command == "list":
            sub.add_argument("--after", type=int, default=0)
            sub.add_argument("--limit", type=int, default=40)
        else:
            sub.add_argument("--entry", type=int, required=True)
            sub.add_argument("--bounds", choices=("strict", "transparent-pad"), default="strict")
    sub = commands.add_parser("export")
    sub.add_argument("--selection", type=Path, required=True)
    sub.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        with ExitStack() as stack:
            sources = {}
            if args.era:
                sources["era"] = stack.enter_context(Bundle(args.era))
            if args.sandbox:
                sources["sandbox"] = stack.enter_context(Pck(args.sandbox))
            if args.command == "export":
                result = export(sources, load_json(args.selection.read_text("utf-8")), args.output,
                                max_pixels=args.max_pixels)
            elif args.source not in sources:
                raise AuthoringError("request", "Configure the selected source.")
            elif args.command == "tables":
                result = tables(sources[args.source], query=args.query, after=args.after, limit=args.limit)
            elif args.command == "list":
                result = page(definitions(sources[args.source], args.descriptor, args.encoding),
                              after=args.after, limit=args.limit, expected_revision=args.descriptor_revision)
            else:
                with SpriteReader(sources, max_pixels=args.max_pixels) as reader:
                    result = reader.inspect(args.source, args.descriptor, args.entry,
                                            encoding=args.encoding, bounds=args.bounds,
                                            descriptor_revision=args.descriptor_revision)
                    reader.verify()
        print(json.dumps({"ok": True, "result": result}, ensure_ascii=False))
        return 0
    except (AuthoringError, OSError, ValueError, zipfile.BadZipFile) as exc:
        print(json.dumps({"ok": False, "error": export_error(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
