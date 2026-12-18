"""Original neutral raster/PCK fixtures; no third-party artwork or executable."""
import hashlib
import importlib.util
import io
import json
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from tools.authoring.document import AuthoringError
from tools.content.source import Bundle
from tools.content.pck import Pck
from tools.content.raster import candidates, load_asset
from tools.content.backdrops import export, inspect, load_json

HAS_PILLOW = importlib.util.find_spec("PIL") is not None


def pack(path, members, *, version=4, embedded=True, flags=2, member_flags=0):
    """Independent simple serializer: directory at head (v2) or tail (v3/4)."""
    host = b"NOT-AN-EXECUTABLE" if embedded else b""
    table = bytearray(struct.pack("<I", len(members)))
    def row(name, offset, data):
        label = name.encode("utf-8") + b"\0"
        return struct.pack("<I", len(label)) + label + struct.pack("<QQ16sI", offset, len(data),
            hashlib.md5(data, usedforsecurity=False).digest(), member_flags)
    table_size = 4 + sum(len(row(name, 0, data)) for name, data in members)
    base = 96 + table_size if version == 2 else 112
    directory = base + sum(len(data) for _, data in members)
    header_base = base + (len(host) if version == 2 and not flags & 2 else 0)
    header = struct.pack("<4s5IQ", b"GDPC", version, 4, 7, 2, flags, header_base)
    header += bytes(64) if version == 2 else struct.pack("<Q", directory) + bytes(72)
    offset = 0
    for name, data in members:
        table += row(name, offset, data)
        offset += len(data)
    payload = b"".join(data for _, data in members)
    body = header + table + payload if version == 2 else header + payload + table
    path.write_bytes(host + body + (struct.pack("<Q4s", len(body), b"GDPC") if embedded else b""))


def texture(data, width, height, *, codec=1, extra_mips=()):
    return (struct.pack("<4s8I", b"GST2", 1, width, height, 0, 0xFFFFFFFF, 0, 0, 0)
            + struct.pack("<IHHII", codec, width, height, len(extra_mips), 5)
            + b"".join(struct.pack("<I", len(part)) + part for part in (data, *extra_mips)))


class PckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.path = self.root / "fixture.exe"

    def tearDown(self):
        self.tmp.cleanup()

    def test_v2_v3_v4_standalone_and_embedded(self):
        for version in (2, 3, 4):
            for embedded in (False, True):
                for flags in (0, 2):
                    with self.subTest(version=version, embedded=embedded, flags=flags):
                        pack(self.path, [("res://中性/scene.bin", b"payload")], version=version, embedded=embedded, flags=flags)
                        with Pck(self.path) as source:
                            self.assertEqual(b"payload", source.read("中性/scene.bin"))

    def test_truncated_footer_and_invalid_directory_fail(self):
        for data in (b"", b"x", b"no-footer-contents", struct.pack("<Q4s", 9999, b"GDPC"),
                     struct.pack("<4s5IQQ", b"GDPC", 4, 4, 7, 2, 2, 112, 9999)):
            self.path.write_bytes(data)
            with self.assertRaises(AuthoringError):
                Pck(self.path)

    def test_duplicate_normalized_member_and_traversal_rejected(self):
        for members in ([("res://a", b"x"), ("a", b"y")], [("../outside", b"x")], [("a\\b", b"x")]):
            pack(self.path, members)
            with self.assertRaises(AuthoringError):
                Pck(self.path)

    def test_md5_failure_is_not_read_success(self):
        pack(self.path, [("a", b"payload")])
        data = self.path.read_bytes().replace(b"payload", b"changed")
        self.path.write_bytes(data)
        with Pck(self.path) as source, self.assertRaisesRegex(AuthoringError, "MD5"):
            source.read("a")

    def test_encrypted_directory_and_unknown_version_rejected(self):
        for kwargs in ({"flags": 3}, {"version": 9}, {"flags": 6}):
            pack(self.path, [("a", b"x")], **kwargs)
            with self.assertRaises(AuthoringError):
                Pck(self.path)

    def test_flagged_member_preserved_but_never_read_as_plaintext(self):
        pack(self.path, [("a", b"x")], member_flags=1)
        with Pck(self.path) as source:
            self.assertEqual(["a"], source.names)
            with self.assertRaises(AuthoringError):
                source.read("a")

    def test_member_bounds_and_count_validated(self):
        pack(self.path, [("a", b"x")], embedded=False)
        data = bytearray(self.path.read_bytes())
        # Tail directory starts at 113. Offset follows count, name length and padded name.
        struct.pack_into("<Q", data, 123, 9999999)
        self.path.write_bytes(data)
        with self.assertRaises(AuthoringError):
            Pck(self.path)

    def test_duplicate_json_selection_keys_rejected(self):
        with self.assertRaises(AuthoringError):
            load_json('{"scenes":{"1":{},"1":{}},"observation":"place"}')


@unittest.skipUnless(HAS_PILLOW, "Pinned Pillow runs in content asset CI.")
class BackdropTests(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        self.Image = Image
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.game = self.root / "game"
        for directory in ("ERB", "CSV", "resources"):
            (self.game / directory).mkdir(parents=True)
        (self.game / "ERB/main.erb").write_text("@TEST\nPRINTL Neutral\n", encoding="utf-8")
        (self.game / "CSV/Train.csv").write_text("300,Talk\n", encoding="utf-8")
        self.png = self.raster((8, 6), (20, 40, 60, 128))
        (self.game / "resources/静物.png").write_bytes(self.png)
        self.pck = self.root / "local.exe"
        self.remap = b'[remap]\nimporter="texture"\ntype="CompressedTexture2D"\npath="res://.godot/bg.ctex"\nmetadata={\n"vram_texture": false\n}\n\x00'
        pack(self.pck, [("assets/backgrounds/sample.png.import", self.remap),
                        (".godot/bg.ctex", texture(self.png, 8, 6))])
        self.era, self.sandbox = Bundle(self.game), Pck(self.pck)
        self.sources = {"era": self.era, "sandbox": self.sandbox}
        self.output = self.root / "output"

    def tearDown(self):
        self.era.close()
        self.sandbox.close()
        self.tmp.cleanup()

    def raster(self, size, color, kind="PNG"):
        stream = io.BytesIO()
        with self.Image.new("RGBA", size, color) as image:
            image.save(stream, format=kind, lossless=True)
        return stream.getvalue()

    def selection(self, source="era", **extra):
        path = "resources/静物.png" if source == "era" else "assets/backgrounds/sample.png.import"
        info = inspect(self.sources[source], path)
        return {"source": source, "path": path, "revision": info["revision"], **extra}

    def plan(self, **extra):
        return {"observation": "place", "scenes": {"53": self.selection(**extra)}}

    def test_two_sources_generate_existing_ui_profile_and_traceable_pixels(self):
        plan = self.plan()
        plan["scenes"]["22"] = self.selection("sandbox")
        result = export(self.sources, plan, self.output)
        profile = json.loads((self.output / "background-map.json").read_text())
        self.assertEqual({"observation", "scenes"}, profile.keys())
        self.assertEqual(2, result["scenes"])
        self.assertEqual(1, result["images"])
        with self.Image.open(self.output / profile["scenes"]["22"]) as image:
            self.assertEqual((20, 40, 60, 128), image.getpixel((1, 1)))
        provenance = json.loads((self.output / "provenance.json").read_text())
        self.assertEqual(2, len(provenance["scenes"]["22"]["dependencies"]))
        self.assertFalse(provenance["redistribution_authorized"])

    def test_stale_asset_rejected_without_output(self):
        plan = self.plan()
        (self.game / "resources/静物.png").write_bytes(self.raster((8, 6), (1, 2, 3, 255)))
        with self.assertRaisesRegex(AuthoringError, "changed"):
            export(self.sources, plan, self.output)
        self.assertFalse(self.output.exists())

    def test_export_reports_every_failed_scene_without_publishing(self):
        valid = self.selection()
        plan = {"observation": "place", "scenes": {
            "ready": valid, "stale": {**valid, "revision": "old"},
            "bad-crop": {**valid, "crop": [0, 0, 0, 0]},
        }}
        with self.assertRaises(AuthoringError) as caught:
            export(self.sources, plan, self.output)
        self.assertEqual(["stale", "bad-crop"], [item["name"] for item in caught.exception.details["failures"]])
        self.assertFalse(self.output.exists())

    def test_import_dependency_participates_in_revision(self):
        before = self.selection("sandbox")
        self.sandbox.close()
        pack(self.pck, [("assets/backgrounds/sample.png.import", self.remap.replace(b'importer="texture"', b'importer="texture"\n;note')),
                        (".godot/bg.ctex", texture(self.png, 8, 6))])
        self.sandbox = Pck(self.pck)
        self.sources["sandbox"] = self.sandbox
        after = self.selection("sandbox")
        self.assertNotEqual(before["revision"], after["revision"])
        with self.assertRaises(AuthoringError):
            export(self.sources, {"observation": "place", "scenes": {"22": before}}, self.output)

    def test_explicit_crop_and_fit_preserve_alpha_and_aspect(self):
        export(self.sources, self.plan(crop=[2, 1, 4, 4], fit=[2, 3]), self.output)
        profile = json.loads((self.output / "background-map.json").read_text())
        with self.Image.open(self.output / profile["scenes"]["53"]) as image:
            self.assertEqual((2, 2), image.size)
            self.assertEqual(128, image.getpixel((0, 0))[3])

    def test_invalid_crop_fit_and_unknown_parameters_fail_atomically(self):
        for extra in ({"crop": [-1, 0, 2, 2]}, {"crop": [7, 0, 5, 5]}, {"fit": [0, 2]},
                      {"fit": [True, 2]}, {"crop": [0, 0, 3]}, {"silent": True}):
            with self.subTest(extra=extra), self.assertRaises(AuthoringError):
                export(self.sources, self.plan(**extra), self.output)
            self.assertFalse(self.output.exists())

    def test_failed_later_selection_does_not_publish_partial_map(self):
        plan = self.plan()
        plan["scenes"]["22"] = {**self.selection("sandbox"), "revision": "wrong"}
        with self.assertRaises(AuthoringError):
            export(self.sources, plan, self.output)
        self.assertFalse(self.output.exists())
        self.assertFalse(list(self.root.glob(".backdrops-*")))

    def test_existing_output_is_not_overwritten(self):
        self.output.mkdir()
        (self.output / "user.txt").write_text("keep")
        with self.assertRaises(AuthoringError):
            export(self.sources, self.plan(), self.output)
        self.assertEqual("keep", (self.output / "user.txt").read_text())

    def test_racing_output_creation_and_io_failure_do_not_clobber(self):
        from tools.authoring.publication import publish_new
        def racing(source, destination):
            destination.mkdir()
            (destination / "owner.txt").write_text("other")
            publish_new(source, destination)
        with patch("tools.content.backdrops.publish_new", racing), self.assertRaises(OSError):
            export(self.sources, self.plan(), self.output)
        self.assertEqual(["owner.txt"], [p.name for p in self.output.iterdir()])
        with patch("tools.content.backdrops._write", side_effect=OSError("disk full")), self.assertRaises(OSError):
            export(self.sources, self.plan(), self.root / "failed")
        self.assertFalse((self.root / "failed").exists())

    def test_export_inside_source_rejected(self):
        with self.assertRaises(AuthoringError):
            export(self.sources, self.plan(), self.game / "resources/generated")

    def test_repeated_selection_decoded_once_and_no_mutation(self):
        before = (self.game / "resources/静物.png").read_bytes()
        plan = self.plan()
        plan["scenes"]["22"] = dict(plan["scenes"]["53"])
        with patch("tools.content.backdrops.load_asset", wraps=load_asset) as reader:
            result = export(self.sources, plan, self.output)
        self.assertEqual(1, reader.call_count)
        self.assertEqual(1, result["images"])
        self.assertEqual(before, (self.game / "resources/静物.png").read_bytes())

    def test_list_is_paginated_without_guessing_location(self):
        result = candidates(self.sandbox, query="background", limit=1)
        self.assertEqual(["assets/backgrounds/sample.png.import"], result["paths"])
        self.assertIsNone(result["next_after"])
        self.assertEqual([], candidates(self.sandbox, after=result["paths"][0])["paths"])

    def test_ui_constraints_fail_with_no_silent_drop(self):
        plan = self.plan()
        for watch, scenes in (("bad key", plan["scenes"]), ("place", {}),
                              ("place", {str(i): plan["scenes"]["53"] for i in range(129)}),
                              ("place", {"x"*81: plan["scenes"]["53"]})):
            with self.assertRaises(AuthoringError):
                export(self.sources, {"observation": watch, "scenes": scenes}, self.output)
        with patch("tools.content.backdrops.MAX_PROFILE", 10), self.assertRaises(AuthoringError):
            export(self.sources, plan, self.output)
        self.assertFalse(self.output.exists())

    def test_large_source_requires_explicit_fit_not_asset_deletion(self):
        (self.game / "resources/静物.png").write_bytes(self.raster((4100, 2), (1, 2, 3, 4)))
        with self.assertRaises(AuthoringError):
            export(self.sources, self.plan(), self.output)
        export(self.sources, self.plan(fit=[4000, 2]), self.output)
        self.assertTrue((self.output / "background-map.json").exists())

    def test_bad_crc_and_ctex_length_fail(self):
        data = bytearray(self.png)
        data[29] ^= 1  # IHDR CRC, not a pixel modification.
        for content in (bytes(data), texture(self.png, 8, 6)[:-3], texture(self.png, 9, 6), b"GST2" + bytes(60)):
            (self.game / "resources/静物.png").write_bytes(content)
            with self.assertRaises((AuthoringError, OSError, SyntaxError)):
                inspect(self.era, "resources/静物.png")

    def test_png_webp_and_all_mips_validated(self):
        from tools.content.raster import _ctex
        for codec, name in ((1, "PNG"), (2, "WEBP")):
            data = texture(self.raster((8, 6), (1, 2, 3, 255), name), 8, 6, codec=codec,
                           extra_mips=(self.raster((4, 3), (1, 2, 3, 255), name),))
            image, info = _ctex(data)
            self.assertEqual((8, 6), image.size)
            self.assertEqual(1, info["mipmaps"])
            image.close()
            with self.assertRaises(AuthoringError):
                _ctex(data + b"unexpected")

    def test_missing_ambiguous_or_unsafe_remap_rejected(self):
        for remap in (b'[remap]\ntype="CompressedTexture2D"\n',
                      b'[remap]\ntype="CompressedTexture2D"\npath="../outside"\n',
                      b'[remap]\ntype="CompressedTexture2D"\npath="missing.ctex"\n',
                      b'[remap]\ntype="CompressedTexture2D"\npath="a"\npath="b"\n'):
            self.sandbox.close()
            pack(self.pck, [("bad.png.import", remap)])
            self.sandbox = Pck(self.pck)
            with self.assertRaises(AuthoringError):
                inspect(self.sandbox, "bad.png.import")

    def test_animation_requires_and_honors_explicit_frame(self):
        first = self.Image.new("RGB", (8, 6), (255, 0, 0))
        second = self.Image.new("RGB", (8, 6), (0, 0, 255))
        first.save(self.game / "resources/静物.png", format="GIF", save_all=True,
                   append_images=[second], duration=100, loop=0)
        first.close()
        second.close()
        with self.assertRaises(AuthoringError):
            inspect(self.era, "resources/静物.png")
        info = inspect(self.era, "resources/静物.png", frame=1)
        plan = {"observation": "place", "scenes": {"53": {
            "source": "era", "path": "resources/静物.png", "revision": info["revision"], "frame": 1}}}
        export(self.sources, plan, self.output)
        profile = json.loads((self.output / "background-map.json").read_text())
        with self.Image.open(self.output / profile["scenes"]["53"]) as image:
            self.assertEqual((0, 0, 255, 255), image.getpixel((0, 0)))
        with self.assertRaises(AuthoringError):
            inspect(self.era, "resources/静物.png", frame=2)

    def test_two_process_publishers_leave_one_whole_package(self):
        selection = self.root / "selection.json"
        selection.write_text(json.dumps(self.plan()), encoding="utf-8")
        command = [sys.executable, "-m", "tools.content.backdrops", "--era", str(self.game),
                   "export", "--selection", str(selection), "--output", str(self.output)]
        processes = [subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                      encoding="utf-8") for _ in range(2)]
        outputs = [p.communicate(timeout=30) for p in processes]
        self.assertEqual([0, 2], sorted(p.returncode for p in processes))
        self.assertEqual(1, sum(json.loads(out)["ok"] for out, err in outputs))
        profile = json.loads((self.output / "background-map.json").read_text())
        provenance = json.loads((self.output / "provenance.json").read_text())
        image_path = self.output / profile["scenes"]["53"]
        self.assertEqual(provenance["scenes"]["53"]["png_sha256"],
                         hashlib.sha256(image_path.read_bytes()).hexdigest())

    def test_profile_byte_and_pixel_limits_are_independent(self):
        for name, value in (("MAX_PNG", 10), ("MAX_PIXELS", 1)):
            with patch("tools.content.backdrops." + name, value), self.assertRaises(AuthoringError):
                export(self.sources, self.plan(), self.output)
            self.assertFalse(self.output.exists())

    def test_directory_and_zip_sources_have_identical_asset_revision(self):
        import zipfile
        archive = self.root / "game.zip"
        with zipfile.ZipFile(archive, "w") as z:
            for path in self.game.rglob("*"):
                if path.is_file():
                    z.write(path, "project/" + path.relative_to(self.game).as_posix())
        with Bundle(archive) as zipped:
            self.assertEqual(inspect(self.era, "resources/静物.png"), inspect(zipped, "resources/静物.png"))

    def test_reproducible_audit_records_failure_and_measures_complete_export(self):
        import zipfile
        from tools.content.benchmark_backdrops import run
        archive = self.root / "game.zip"
        with zipfile.ZipFile(archive, "w") as z:
            for path in self.game.rglob("*"):
                if path.is_file():
                    z.write(path, "project/" + path.relative_to(self.game).as_posix())
            z.writestr("project/resources/broken.png", b"not an image")
        selection = self.root / "selection.json"
        selection.write_text(json.dumps(self.plan()), encoding="utf-8")
        report = run(archive, self.pck, self.root / "audit", selection, samples=1)
        self.assertEqual(1, report["era_images"]["failed"])
        self.assertEqual(1, report["sandbox_backgrounds"]["decoded"])
        self.assertEqual(1, len(report["export"]["runs"]))
        self.assertTrue(report["input_hashes_unchanged"])
        self.assertNotIn(str(self.root), json.dumps(report))
        self.assertEqual("not-run", report["gpu_presentation"])

    def test_cli_inspect_export_and_error_status(self):
        command = [sys.executable, "-m", "tools.content.backdrops", "--era", str(self.game)]
        result = subprocess.run([*command, "inspect", "--source", "era", "--path", "resources/静物.png"],
                                capture_output=True, encoding="utf-8", check=True)
        self.assertTrue(json.loads(result.stdout)["ok"])
        selection = self.root / "selection.json"
        selection.write_text(json.dumps(self.plan(), ensure_ascii=False), encoding="utf-8")
        result = subprocess.run([*command, "export", "--selection", str(selection), "--output", str(self.output)],
                                capture_output=True, encoding="utf-8", check=True)
        self.assertTrue(json.loads(result.stdout)["ok"])
        result = subprocess.run([*command, "export", "--selection", str(selection), "--output", str(self.output)],
                                capture_output=True, encoding="utf-8")
        self.assertEqual(2, result.returncode)
        self.assertFalse(json.loads(result.stdout)["ok"])


if __name__ == "__main__":
    unittest.main()
