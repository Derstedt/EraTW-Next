import unittest
from unittest.mock import patch

from tools import run_player


class PlayerDemoSourceTests(unittest.TestCase):
    def test_demo_uses_only_synthetic_project(self):
        with patch("sys.argv", ["run_player", "--demo"]), patch.object(
            run_player.shutil, "which", side_effect=lambda name: name
        ), patch.object(run_player.subprocess, "run") as prepare, patch.object(
            run_player.subprocess, "call", return_value=0
        ) as start:
            self.assertEqual(run_player.main(), 0)
        self.assertEqual(len(prepare.call_args_list), 2)
        self.assertTrue(all(c.kwargs["cwd"] == run_player.ROOT / "apps" / "player"
                            for c in prepare.call_args_list))
        self.assertEqual(start.call_args.args[0][1], "--path")
        self.assertNotIn("NextWorkbench.tscn", start.call_args.args[0])

    def test_demo_refuses_native_arguments_before_launch(self):
        with patch("sys.argv", ["run_player", "--demo", "--game", "private"]), patch.object(
            run_player.subprocess, "run"
        ) as launch, self.assertRaises(SystemExit) as err:
            run_player.main()
        self.assertEqual(err.exception.code, 2)
        launch.assert_not_called()

    def test_npc_points_need_a_native_control_and_actor_watch(self):
        for options in (["--demo"], ["--upstream", ".", "--control", "endpoint.json"]):
            with self.subTest(options=options), patch(
                "sys.argv", ["run_player", *options, "--npc-points", "points.json"]
            ), patch.object(run_player.subprocess, "run") as prepare, self.assertRaises(SystemExit) as err:
                run_player.main()
            self.assertEqual(err.exception.code, 2)
            prepare.assert_not_called()

    def test_native_launch_passes_explicit_npc_points(self):
        points = str(run_player.ROOT / "tests" / "test_player_demo_source.py")
        args = ["run_player", "--upstream", str(run_player.ROOT), "--control", "endpoint.json",
                "--watch", points, "--npc-points", points, "--trace-function", "SCENE",
                "--route-map", points, "--stage-score", points]
        with patch("sys.argv", args), patch.object(run_player.shutil, "which", side_effect=lambda name: name), patch.object(
            run_player.subprocess, "run"
        ), patch.object(run_player.subprocess, "call", return_value=0) as start:
            self.assertEqual(run_player.main(), 0)
        self.assertIn("--next-npc-points=" + points, start.call_args.args[0])
        self.assertIn("--next-watch=" + points, start.call_args.args[0])
        self.assertIn("--next-trace-function=SCENE", start.call_args.args[0])
        self.assertIn("--next-route-map=" + points, start.call_args.args[0])
        self.assertIn("--next-stage-score=" + points, start.call_args.args[0])
