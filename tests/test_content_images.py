"""Optional real raster decoding of original generated fixtures, never private artwork."""
import importlib.util
import tempfile
import unittest
from pathlib import Path
from tools.content.catalog import build, Catalog
from tools.content.audit import audit

HAS_PILLOW = importlib.util.find_spec("PIL") is not None


@unittest.skipUnless(HAS_PILLOW, "Optional Pillow decoder; CI content-audit installs the pinned version.")
class ImageAuditTests(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.game = self.root / "game"
        for d in ("ERB", "CSV", "resources"):
            (self.game / d).mkdir(parents=True)
        (self.game / "ERB/main.erb").write_text("@HELLO\nPRINTL Neutral fixture\n", encoding="utf-8")
        (self.game / "CSV/Train.csv").write_text("300,Talk\n", encoding="utf-8")
        Image.new("RGBA", (20, 20), (5, 10, 15, 255)).save(self.game / "resources/still.png")
        a = Image.new("RGB", (20, 20), (0, 0, 0))
        b = Image.new("RGB", (20, 20), (255, 255, 255))
        a.save(self.game / "resources/animated.gif", save_all=True, append_images=[b], duration=[100, 200], loop=0)
        (self.game / "resources/broken.png").write_bytes(b"not a PNG")
        (self.game / "resources/list.csv").write_text(
            "normal,still.png,0,0,10,10\ncase,Still.png,0,0,10,10\n"
            "clip,still.png,15,15,10,10\n", encoding="utf-8")
        self.database = self.root / "index.sqlite"
        build(self.game, self.database)
        self.c = Catalog(self.database)

    def tearDown(self):
        self.c.close()
        self.tmp.cleanup()

    def test_decode_all_frames_and_report_broken_file(self):
        result, details = audit(self.c, decode_images=True)
        self.assertEqual({"decoded": 2, "failed": 1}, result["raster_decoding"])
        self.assertEqual(3, result["decoded_frames"])
        self.assertEqual("failed", details["images"]["resources/broken.png"]["stage"])
        self.assertEqual("not-run", result["gpu_presentation"])

    def test_case_candidate_and_clipping_are_not_silent_passes(self):
        result, details = audit(self.c, decode_images=True)
        self.assertEqual(1, result["resource_resolution"]["csv:case_mismatch"])
        self.assertEqual(2, result["rectangle_checks"]["in-bounds"])
        self.assertEqual(1, result["rectangle_checks"]["outside-image-runtime-clipping-unverified"])

    def test_reports_membership_drift_without_losing_other_images(self):
        source = self.game / "resources" / "still.png"
        (source.parent / "added.png").write_bytes(source.read_bytes())
        source.unlink()
        # Re-open exactly as the CLI does: the live bundle sees the new set,
        # but the immutable SQLite catalog still describes the old one.
        refreshed = Catalog(self.database)
        try:
            result, details = audit(refreshed, decode_images=True)
            images = details["images"]
            self.assertEqual("failed", images["resources/added.png"]["stage"])
            self.assertEqual("failed", images["resources/still.png"]["stage"])
            self.assertIn("not in the catalog", images["resources/added.png"]["message"])
            self.assertIn("missing from the bundle", images["resources/still.png"]["message"])
            self.assertEqual("decoded", images["resources/animated.gif"]["stage"])
            self.assertEqual({"decoded": 1, "failed": 3}, result["raster_decoding"])
            self.assertEqual(2, result["decoded_frames"])
            self.assertEqual(4, result["raster_files"])
            # No decode request remains an inventory of currently present files.
            inventory, _ = audit(refreshed)
            self.assertEqual({"not-run": 3}, inventory["raster_decoding"])
        finally:
            refreshed.close()

    def test_modified_image_fails_revision_validation(self):
        (self.game / "resources/still.png").write_bytes(b"changed")
        result, details = audit(self.c, decode_images=True)
        info = details["images"]["resources/still.png"]
        self.assertEqual("failed", info["stage"])
        self.assertEqual("AuthoringError", info["error"])


if __name__ == "__main__":
    unittest.main()
