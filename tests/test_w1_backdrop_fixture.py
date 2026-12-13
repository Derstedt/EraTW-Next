"""Original Q03 fixture safety, without creating large PNGs in default CI."""
from pathlib import Path
import tempfile
import unittest

from tools.ci import world_movement


class W1BackdropFixtureTests(unittest.TestCase):
    def test_full_size_only_on_an_explicit_manual_gpu_baseline(self):
        with tempfile.TemporaryDirectory() as directory:
            capture = Path(directory) / "never-create"
            for options in (
                {"observed_backdrops": True},
                {"window": "1280x720", "observed_backdrops": True},
                {"window": "1280x720", "gpu_baseline": True},
                {"capture_dir": capture, "observed_backdrops": True},
            ):
                with self.subTest(options=options), self.assertRaisesRegex(ValueError, "full-size-backdrops"):
                    world_movement.run(Path("missing-not-opened"), full_size_backdrops=True, **options)
            self.assertFalse(capture.exists())

    def test_texture_varies_across_each_row_and_has_reproducible_scene_seed(self):
        size = (12, 7)
        colors = ((34, 32, 47), (143, 101, 64))
        a = world_movement.textured_original_rows(53, *size, *colors)
        b = world_movement.textured_original_rows(22, *size, *colors)
        width, height = size
        self.assertEqual(len(a), height * (1 + 3 * width))
        self.assertEqual(a, world_movement.textured_original_rows(53, *size, *colors))
        self.assertNotEqual(a, b)
        for start in range(0, len(a), 1 + 3 * width):
            self.assertEqual(a[start], 0)
            pixels = {bytes(a[i:i + 3]) for i in range(start + 1, start + 1 + 3 * width, 3)}
            self.assertGreater(len(pixels), 1)
