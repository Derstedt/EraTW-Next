"""U01 launch routing only. No native game, compiler or Godot is run here."""
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools import run_player


class PlayerLaunchTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.native = ["--upstream", str(self.root)]
        self.enterContext(patch("shutil.which", side_effect=lambda name: str(self.root / name)))
        self.build = self.enterContext(patch("subprocess.run"))
        self.launch = self.enterContext(patch("subprocess.call", return_value=7))
        self.enterContext(patch("sys.stderr", new_callable=io.StringIO))
        self.output = self.enterContext(patch("sys.stdout", new_callable=io.StringIO))
        self.enterContext(patch.object(self.output, "isatty", return_value=True))
        self.terminal = self.enterContext(patch("sys.stdin")).isatty
        self.terminal.return_value = True
        self.ask = self.enterContext(patch("builtins.input", side_effect=AssertionError("unexpected prompt")))

    def invoke(self, *args):
        with patch("sys.argv", ["run_player.py", *args]):
            return run_player.main()

    def test_explicit_demo_never_composes_or_forwards_native_options(self):
        self.assertEqual(self.invoke("--demo"), 7)
        project = run_player.ROOT / "apps" / "player"
        self.assertIn("非 ERB", self.output.getvalue())
        build, prepare = self.build.call_args_list
        self.assertIn("EraTW.Next.Player.csproj", build.args[0])
        self.assertIn("--import", prepare.args[0])
        self.assertEqual(self.launch.call_args.args[0][1:], ["--path", str(project)])
        self.assertEqual(self.launch.call_args.kwargs["cwd"], project)
        self.ask.assert_not_called()

    def test_missing_and_non_directory_return_to_explicit_choice(self):
        args = ["--select-source", *self.native, "--game", str(self.root / "absent")]
        game = self.root / "本地 副本"
        game.mkdir()
        self.ask.side_effect = ["4", "3", __file__, "3", str(game)]
        self.assertEqual(self.invoke(*args), 7)
        self.assertIn("不存在", self.output.getvalue())
        self.assertIn("不是目录", self.output.getvalue())
        self.launch.assert_called_once()
        self.assertEqual(self.launch.call_args.args[0][-1], f"--game-root={game}")
        self.ask.side_effect = ["4", "0"]
        self.assertEqual(self.invoke(*args), 0)
        self.launch.assert_called_once()
        self.ask.side_effect = ["4", "1"]
        self.assertEqual(self.invoke(*args), 7)
        self.assertEqual(self.launch.call_args.args[0][-1], str(run_player.ROOT / "apps" / "player"))

    def test_bound_or_unattended_invocations_never_prompt_or_fall_back(self):
        for args in (["--demo", "--game", str(self.root)], ["--demo", "--watch", "profile"],
                     ["--select-source", *self.native, "--control", "local"], ["--dem"], []):
            with self.subTest(args=args):
                with self.assertRaises(SystemExit) as error:
                    self.invoke(*args)
                self.assertEqual(error.exception.code, 2)
        self.terminal.return_value = False
        with self.assertRaises(SystemExit) as error:
            self.invoke("--select-source", *self.native)
        self.assertEqual(error.exception.code, 2)
        with self.assertRaises(FileNotFoundError):
            self.invoke(*self.native, "--game", str(self.root / "absent"))
        self.build.assert_not_called()
        self.launch.assert_not_called()
        self.assertEqual(self.invoke(*self.native), 7)
        self.assertEqual(self.launch.call_args.args[0][-1], f"--game-root={self.root / 'Next' / 'fixture'}")
        self.ask.assert_not_called()
