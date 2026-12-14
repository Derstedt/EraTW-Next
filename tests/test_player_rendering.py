"""Renderer selection uses Godot's launch options, never an implicit capability claim."""
import unittest
from tools.run_player import rendering_arguments


class RenderingOptionsTests(unittest.TestCase):
    def test_explicit_device_and_compatible_default(self):
        self.assertEqual(rendering_arguments(None, None), [])
        self.assertEqual(rendering_arguments("gl_compatibility", None),
                         ["--rendering-method", "gl_compatibility"])
        for method in ("mobile", "forward_plus"):
            with self.subTest(method=method):
                self.assertEqual(rendering_arguments(method, 2),
                    ["--rendering-method", method, "--gpu-index", "2", "--verbose"])
        for method, device in ((None, 0), ("gl_compatibility", 0), ("mobile", -1),
                               ("mobile", True), ("not-a-renderer", None)):
            with self.subTest(method=method, device=device), self.assertRaises(ValueError):
                rendering_arguments(method, device)


if __name__ == "__main__":
    unittest.main()
