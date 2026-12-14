import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


class RenderProposalCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.state = self.root / "render-preview.json"
        self.proposal = self.root / "proposal.json"

    def run_cli(self, *args, code=0):
        p = subprocess.run([sys.executable, "-m", "tools.authoring.render_proposal",
                            "--workspace", str(self.root), *map(str, args)],
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(code, p.returncode, p.stdout + p.stderr)
        return p.stdout

    def write(self, base, changes):
        self.proposal.write_text(json.dumps({"version": 1, "base": base, "changes": changes}),
                                 encoding="utf-8")

    def test_confirm_exact_diff_then_rollback_invalidates_old_approval(self):
        initial = json.loads(self.run_cli("status"))
        self.write(initial["revision"], {"paper": "night", "portrait": "left", "motif": "subtle"})
        preview = json.loads(self.run_cli("preview", self.proposal))
        self.assertFalse(self.state.exists())
        self.assertEqual({"from": "system", "to": "night"}, preview["diff"]["paper"])
        self.run_cli("apply", self.proposal, "--approve", "wrong", code=2)
        self.assertFalse(self.state.exists())
        applied = json.loads(self.run_cli("apply", self.proposal, "--approve", preview["approval"]))
        self.assertEqual({"paper": "night", "portrait": "left", "motif": "subtle"}, applied["profile"])
        source = self.run_cli("emit-csharp")
        self.assertIn('const string Paper = "night";', source)
        self.assertIn('const string Portrait = "left";', source)
        self.assertNotIn("using ", source)
        before = self.state.read_bytes()
        self.write(initial["revision"], {"paper": "warm"})
        self.run_cli("apply", self.proposal, "--approve", preview["approval"], code=2)
        self.run_cli("rollback", "--expect", initial["revision"], code=2)
        self.assertEqual(before, self.state.read_bytes())
        rolled = json.loads(self.run_cli("rollback", "--expect", applied["revision"]))
        self.assertEqual(initial["profile"], rolled["profile"])
        self.assertNotEqual(initial["revision"], rolled["revision"])
        self.write(initial["revision"], {"paper": "night", "portrait": "left", "motif": "subtle"})
        self.run_cli("apply", self.proposal, "--approve", preview["approval"], code=2)

    def test_model_values_cannot_select_code_files_input_or_other_data(self):
        base = json.loads(self.run_cli("status"))["revision"]
        for delta in ({"path": "NextWorkbench.Scroll.cs"}, {"paper": 'night"; /*'},
                      {"portrait": "../user"}, {"key": "Enter"}, {"motif": 99}, {}):
            self.write(base, delta)
            with self.subTest(delta=delta):
                self.run_cli("preview", self.proposal, code=2)
                self.assertFalse(self.state.exists())
        self.proposal.write_text('{"version":1,"base":"' + base +
                                 '","changes":{"paper":"warm","paper":"night"}}', encoding="utf-8")
        self.run_cli("preview", self.proposal, code=2)
        self.assertFalse(self.state.exists())

    def test_corrupt_state_fails_closed_even_on_rollback(self):
        self.state.write_bytes(b'{"generation": 4, "profile": null}')
        before = self.state.read_bytes()
        self.run_cli("emit-csharp", code=2)
        self.run_cli("rollback", "--expect", "bad", code=2)
        self.assertEqual(self.state.read_bytes(), before)

    def test_publish_failure_preserves_previous_complete_state(self):
        from tools.authoring import render_proposal as tool

        self.run_cli("status")
        known = {"generation": 1, "profile": dict(tool.STOCK), "previous": None}
        tool.write_state(self.state, known)
        original = self.state.read_bytes()
        with patch.object(tool.os, "replace", side_effect=PermissionError("disk denied")):
            with self.assertRaises(PermissionError):
                tool.write_state(self.state, {**known, "generation": 2})
        self.assertEqual(self.state.read_bytes(), original)
        self.assertEqual([], list(self.root.glob(".render-preview-*")))
