"""Audit actual local definitions and optionally decode every image. No redistribution."""
from __future__ import annotations
import hashlib
import io
import json
import time
from collections import Counter
from pathlib import Path
from tools.authoring.document import AuthoringError
from .catalog import Catalog

IMAGES = {".png", ".webp", ".jpg", ".jpeg", ".gif", ".bmp"}
AUDIO = {".ogg", ".wav", ".mp3", ".flac", ".mid", ".midi", ".opus"}


def _is_raster(path: str) -> bool:
    return path.lower().startswith("resources/") and Path(path).suffix.lower() in IMAGES


def audit(catalog: Catalog, *, decode_images: bool = False) -> tuple[dict, dict]:
    started = time.perf_counter()
    images = {}
    live_rasters = {path for path in catalog.bundle.names if _is_raster(path)}
    revisions = {}
    if decode_images:
        try:
            from PIL import Image, __version__ as pillow_version
        except ImportError as exc:
            raise AuthoringError("dependency", "Full raster decoding requires Pillow; not a passed decode test.") from exc
        revisions = {path: revision for path, revision in
                     catalog.db.execute("SELECT path,revision FROM files WHERE lower(path) LIKE 'resources/%'")
                     if _is_raster(path)}
    # With decoding requested, explain both sides of membership drift;
    # an index-only file must not silently disappear from the audit.
    for path in sorted(live_rasters | revisions.keys()):
        info = {"stage": "not-run"}
        if decode_images:
            try:
                if path not in revisions:
                    raise AuthoringError("conflict", "Image is not in the catalog; refresh the catalog before decoding.")
                if path not in live_rasters:
                    raise AuthoringError("conflict", "Catalog image is missing from the bundle.")
                data = catalog.bundle.read(path)
                revision = revisions[path]
                if hashlib.sha256(data).hexdigest() != revision:
                    raise AuthoringError("conflict", "Image changed since catalog build.")
                with Image.open(io.BytesIO(data)) as image:
                    info = {"stage": "decoded", "width": image.width, "height": image.height,
                            "frames": getattr(image, "n_frames", 1), "format": image.format}
                    for frame in range(info["frames"]):
                        image.seek(frame)
                        image.load()
            except (OSError, ValueError, AuthoringError) as exc:
                info = {"stage": "failed", "error": type(exc).__name__, "message": str(exc)}
        images[path] = info
    resolutions, rectangles, definitions = Counter(), Counter(), Counter()
    resource_details = []
    for row in catalog.db.execute("SELECT name,name_key,path,line,data FROM entries WHERE kind='resource' ORDER BY id"):
        data = json.loads(row["data"])
        target = data["target"]
        result = catalog.bundle.resolve(target) if target else {"status": "animation-declaration"}
        resolutions[data["format"] + ":" + result["status"]] += 1
        if data["role"] != "frame":
            definitions[row["name_key"]] += 1
        candidates = result.get("candidates", [])
        image = images.get(candidates[0], {}) if len(candidates) == 1 else {}
        rect = "not-checked"
        if image.get("stage") == "decoded":
            params = data["parameters"]
            if len(params) < 4:
                rect = "whole-image"
            else:
                try:
                    x, y, w, h = map(int, params[:4])
                    rect = ("nonpositive" if min(w, h) <= 0 else
                            "outside-image-runtime-clipping-unverified" if min(x, y) < 0 or
                            x + w > image["width"] or y + h > image["height"] else "in-bounds")
                except ValueError:
                    rect = "default-rectangle-semantics-unverified"
        rectangles[rect] += 1
        if result["status"] != "exact" or rect not in {"in-bounds", "whole-image"}:
            resource_details.append({"path": row["path"], "line": row["line"], "name": row["name"],
                                     "format": data["format"], "resolution": result, "rectangle": rect})
    summary = catalog.status()
    summary.update({
        "script_files": catalog.db.execute("SELECT COUNT(*) FROM files WHERE lower(path) LIKE 'erb/%' "
                                           "AND (lower(path) LIKE '%.erb' OR lower(path) LIKE '%.erh')").fetchone()[0],
        "script_read_errors": catalog.db.execute("SELECT COUNT(*) FROM files WHERE error IS NOT NULL "
                                                "AND (lower(path) LIKE '%.erb' OR lower(path) LIKE '%.erh')").fetchone()[0],
        "optional_resource_candidates": catalog.db.execute(
            "SELECT COUNT(*) FROM entries WHERE kind='resource_candidate'").fetchone()[0],
        "character_ids": catalog.db.execute("SELECT COUNT(DISTINCT character) FROM entries WHERE kind='character'").fetchone()[0],
        "map_groups": catalog.db.execute("SELECT COUNT(DISTINCT map_id) FROM entries WHERE map_id IS NOT NULL").fetchone()[0],
        "command_ids": catalog.db.execute("SELECT COUNT(DISTINCT event) FROM entries WHERE kind='interaction'").fetchone()[0],
        "resource_resolution": dict(resolutions), "rectangle_checks": dict(rectangles),
        "repeated_resource_names": sum(v > 1 for v in definitions.values()),
        "raster_files": len(images), "raster_decoding": dict(Counter(v["stage"] for v in images.values())),
        "decoded_frames": sum(v.get("frames", 0) for v in images.values() if v["stage"] == "decoded"),
        "decoder": ("Pillow " + pillow_version) if decode_images else "not-run",
        "audio_files": sum(Path(n).suffix.lower() in AUDIO for n in catalog.bundle.names),
        "elapsed_seconds": time.perf_counter() - started,
        "runtime_execution": "not-run", "gpu_presentation": "not-run", "redistribution_authorization": "not-granted-by-reading",
    })
    private = {"images": images, "resources": resource_details,
               "document_errors": [dict(r) for r in catalog.db.execute("SELECT path,error FROM files WHERE error IS NOT NULL")]}
    return summary, private
