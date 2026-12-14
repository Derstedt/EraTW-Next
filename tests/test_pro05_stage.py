"""PRO05 file-operation checks plus explicit Windows execution checks.

Executable-looking bytes below are ORIGINAL STRUCTURAL STAND-INS. No fixture
binary is executed, shipped or evidence that an actual runtime can start.
"""
from __future__ import annotations

import base64
import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools.release.pro05 import stage as s

# Independently fixed admission expectations; never inferred from s.BASELINE.
ADMITTED = "e1f3bd4edc725a2a1005b22a3324f3bad738a1ee"
ADMITTED_TREE = "71273d6bb78cdbc67d0ffbe7f0791b139a7c810f"


def pe(machine: int = 0x8664) -> bytes:
    data = bytearray(128)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 60, 64)
    data[64:68] = b"PE\0\0"
    struct.pack_into("<H", data, 68, machine)
    return bytes(data)  # Deliberately NOT a valid, runnable executable.


def snapshot(path: Path) -> dict:
    return {p.relative_to(path).as_posix(): p.read_bytes()
            for p in path.rglob("*") if p.is_file()}


class StageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pro05_")
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.sources = {name: self.home / ("original " + name) for name in s.COMPONENTS}
        for path in self.sources.values():
            path.mkdir()
        self.target = self.home / "中文 trial"
        self.data = self.home / "独立 测试档"
        self.options = {"data_root": self.data, "build_commit": ADMITTED, "build_tree": ADMITTED_TREE}
        self.review = self.home / "local-review.json"
        self.exe = "Godot Console.exe"
        project = self.sources["project"]
        for source in (s.ROOT / "integrations/gemuera").rglob("*"):
            if not source.is_file():
                continue
            rel = source.relative_to(s.ROOT / "integrations/gemuera").as_posix()
            data = source.read_bytes()
            if rel.startswith("fixture/"):
                data = data.decode("utf-8-sig").replace("\r\n", "\n").encode("utf-8-sig")
            self.put("project", "Next/" + rel, data)
        self.put("project", "Next/fixture/resources/probe.png", s.fixture_image())
        self.put("project", "project.godot",
                 b'[application]\nconfig/name="Original structural test"\n[dotnet]\nproject/assembly_name="gemuera-c#"\n')
        managed = {p.relative_to(project).as_posix(): s.digest(p)
                   for p in (project / "Next").rglob("*") if p.is_file()}
        self.put("project", ".next-overlay.json", s.encoded({"upstream": s.PIN, "files": managed}))
        for name in [s.ASSEMBLY + ".dll", "GEmuera.Core.dll", "GodotSharp.dll"]:
            self.put("project", s.BUILD + "/" + name, b"Original managed-file stand-in, never executed.")
        deps = {"runtimeTarget": {"name": ".NETCoreApp,Version=v8.0"},
                "targets": {".NETCoreApp,Version=v8.0": {
                    "Example/1.0": {"runtime": {"GEmuera.Core.dll": {}}, "runtimeTargets": {
                        "runtimes/win-x64/native/example.dll": {"rid": "win-x64", "assetType": "native"},
                        "runtimes/linux-x64/native/example.so": {"rid": "linux-x64", "assetType": "native"}}}}}}
        self.put("project", s.BUILD + "/" + s.ASSEMBLY + ".deps.json", s.encoded(deps))
        self.put("project", s.BUILD + "/runtimes/win-x64/native/example.dll", pe())
        self.put("godot", self.exe, pe())
        self.put("godot", "GodotSharp/Api/Debug/GodotSharp.dll", b"Original API stand-in.")
        self.put("godot", "GodotSharp/Api/Debug/GodotPlugins.dll", b"Original loader stand-in.")
        self.put("godot", "GodotSharp/Api/Debug/GodotPlugins.runtimeconfig.json",
                 s.encoded({"runtimeOptions": {"framework": {"name": "Microsoft.NETCore.App", "version": "8.0.0"}}}))
        self.put("dotnet", "dotnet.exe", pe())
        self.put("dotnet", "host/fxr/8.0.10/hostfxr.dll", pe())
        for name in ("coreclr.dll", "hostpolicy.dll", "System.Private.CoreLib.dll"):
            self.put("dotnet", "shared/Microsoft.NETCore.App/8.0.10/" + name, pe())
        self.approve()

    def put(self, component: str, relative: str, data: bytes):
        path = self.sources[component] / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def approve(self):
        # Synthetic producer receipt, not a real-build attestation. Re-approval
        # represents deliberately rebuilding these NON-RUNNABLE test inputs.
        files, _ = s.inventory("project", self.sources["project"])
        receipt = {"baseline": ADMITTED, "upstream": "ff3ce7e090f33c8f935878765e345e9cf1b8904c",
                   "source_commit": ADMITTED, "source_tree": ADMITTED_TREE,
                   "project_sha256": s.tree_digest({k: v for k, v in files.items() if k != s.BUILD_RECORD})}
        self.put("project", s.BUILD_RECORD, s.encoded(receipt))
        report, _ = s.preflight(self.sources, self.target, self.exe, reserve=0, **self.options)
        review = report["review_template"]
        for item in review["components"].values():
            item.update(decision="approved-local-use",
                        evidence="Original synthetic test stand-ins and repository originals; NOT engine approval.")
        self.review.write_bytes(s.encoded(review))

    def run_stage(self, **kwargs):
        options = {key: kwargs.pop(key, value) for key, value in self.options.items()}
        return s.stage(self.sources, kwargs.pop("target", self.target), self.exe,
                       kwargs.pop("review", self.review), reserve=0, **options, **kwargs)

    def assert_code(self, report: dict, code: int, error: str | None = None):
        self.assertEqual(code, report["exit_code"], report["errors"])
        if error:
            self.assertIn(error, {item["code"] for item in report["errors"]})

    def test_default_dry_run_zero_writes_and_not_runtime_pass(self):
        before = snapshot(self.home)
        report = self.run_stage()
        self.assert_code(report, 0)
        self.assertEqual("ready-for-local-copy", report["status"])
        self.assertEqual("not-run", report["runtime_execution"])
        self.assertFalse(report["distribution_allowed"])
        self.assertFalse(self.target.exists())
        self.assertEqual(before, snapshot(self.home))

    def test_alpha1_copy_records_use_the_admitted_baseline(self):
        # #158 comment7680191649 admits this exact development snapshot. Keep
        # the expectation independent of stage.BASELINE: deriving it from the
        # implementation would hide stale locks after an integration change.
        admitted = "e1f3bd4edc725a2a1005b22a3324f3bad738a1ee"
        report = self.run_stage(apply=True)
        self.assert_code(report, 0)
        ready = s.read_json(self.target / s.READY)
        launcher = (self.target / s.LAUNCHER).read_text(encoding="utf-8-sig")
        for label, recorded in (("module", s.BASELINE), ("report", report["baseline"]),
                                ("ready", ready["baseline"])):
            with self.subTest(record=label):
                self.assertEqual(admitted, recorded)
        with self.subTest(record="launcher"):
            locks = [line for line in launcher.splitlines() if line.startswith("$baseline = ")]
            self.assertEqual(["$baseline = '" + admitted + "'"], locks)

    def test_alpha1_rejects_review_labelled_with_previous_baseline(self):
        # Only synthetic local-use review data is changed; no real binary runs.
        # Its inventory is the CURRENT checkout's original overlay, so an old
        # code label must not authorize it just because the inventory matches.
        review = s.read_json(self.review)
        review["baseline"] = "7d5ed067f6b590c5b9757f23d3bfe88395bb96f6"
        self.review.write_bytes(s.encoded(review))
        before = snapshot(self.home)
        report = self.run_stage(apply=True)
        self.assert_code(report, 2, "review-required")
        self.assertFalse(self.target.exists())
        self.assertEqual(before, snapshot(self.home))

    def test_no_approval_no_write_even_with_apply(self):
        report = self.run_stage(review=None, apply=True)
        self.assert_code(report, 2, "review-required")
        self.assertFalse(self.target.exists())
        self.assertTrue(all(x["decision"] == "unknown" for x in report["review_template"]["components"].values()))

    def test_unknown_and_empty_evidence_cannot_be_approved(self):
        for decision, evidence in [("unknown", "unresolved"), ("approved-local-use", " ")]:
            with self.subTest(decision=decision, evidence=evidence):
                data = s.read_json(self.review)
                data["components"]["godot"].update(decision=decision, evidence=evidence)
                self.review.write_bytes(s.encoded(data))
                self.assert_code(self.run_stage(apply=True), 2, "unapproved-component")
                self.assertFalse(self.target.exists())

    def test_review_is_bound_to_exact_inventory(self):
        self.put("godot", "approved-then-edited.txt", b"new file")
        self.assert_code(self.run_stage(apply=True), 2, "unapproved-component")
        self.assertFalse(self.target.exists())

    def test_apply_is_repeatable_under_chinese_and_space_paths(self):
        before = {k: snapshot(v) for k, v in self.sources.items()}
        first = self.run_stage(apply=True)
        self.assert_code(first, 0)
        second_target = self.home / "第二次 independent copy"
        second = self.run_stage(target=second_target, apply=True)
        self.assert_code(second, 0)
        self.assertEqual(snapshot(self.target), snapshot(second_target))
        self.assertFalse((self.target / s.INCOMPLETE).exists())
        self.assertEqual(before, {k: snapshot(v) for k, v in self.sources.items()})
        ready = s.read_json(self.target / s.READY)
        for name, expected in ready["files"].items():
            self.assertEqual(expected["sha256"], s.digest(self.target / name))
        self.assertEqual(s.SCOPE, ready["scope"])

    def test_existing_install_and_empty_directory_are_never_reused(self):
        self.target.mkdir()
        old = self.target / "old-save.txt"
        old.write_bytes(b"keep the old installation exactly")
        before = snapshot(self.target)
        self.assert_code(self.run_stage(apply=True), 3, "target-exists")
        self.assertEqual(before, snapshot(self.target))
        empty = self.home / "existing empty"
        empty.mkdir()
        self.assert_code(self.run_stage(target=empty, apply=True), 3, "target-exists")
        self.assertEqual([], list(empty.iterdir()))

    def test_space_shortage_is_before_any_write(self):
        old = self.home / "old-install"
        old.mkdir()
        (old / "save.txt").write_bytes(b"original old save")
        before = snapshot(self.home)
        usage = shutil._ntuple_diskusage(100, 100, 0)
        with patch.object(s.shutil, "disk_usage", return_value=usage):
            report = self.run_stage(apply=True)
        self.assert_code(report, 4, "insufficient-space")
        self.assertFalse(self.target.exists())
        self.assertEqual(before, snapshot(self.home))
        volume = report["space_by_volume"][0]
        self.assertEqual(0, volume["source_added_bytes"])
        self.assertGreater(volume["required_bytes"], 0)

    def test_missing_framework_refuses_without_falling_back_to_system_runtime(self):
        (self.sources["dotnet"] / "shared/Microsoft.NETCore.App/8.0.10/coreclr.dll").unlink()
        self.assert_code(self.run_stage(apply=True), 2, "missing-framework")
        self.assertFalse(self.target.exists())

    def test_missing_declared_windows_native_dependency(self):
        (self.sources["project"] / s.BUILD / "runtimes/win-x64/native/example.dll").unlink()
        self.assert_code(self.run_stage(apply=True), 2, "missing-dependency")
        self.assertFalse(self.target.exists())

    def test_architecture_mismatch_is_not_accepted(self):
        self.put("godot", self.exe, pe(0x14c))
        self.approve()
        self.assert_code(self.run_stage(apply=True), 2, "not-windows-x64")
        self.assertFalse(self.target.exists())

    def test_runtime_config_disable_requires_exact_patch(self):
        name = "GodotSharp/Api/Debug/GodotPlugins.runtimeconfig.json"
        self.put("godot", name, s.encoded({"runtimeOptions": {
            "framework": {"name": "Microsoft.NETCore.App", "version": "8.0.0"}, "rollForward": "Disable"}}))
        self.approve()
        self.assert_code(self.run_stage(), 2, "missing-framework")

    def test_missing_runtime_config_and_hostfxr_are_reported(self):
        (self.sources["godot"] / "GodotSharp/Api/Debug/GodotPlugins.runtimeconfig.json").unlink()
        (self.sources["dotnet"] / "host/fxr/8.0.10/hostfxr.dll").unlink()
        report = self.run_stage()
        self.assert_code(report, 2, "missing-runtime-config")
        self.assertIn("missing-hostfxr", {x["code"] for x in report["errors"]})


    def test_missing_godot_loader_is_not_a_usable_runtime(self):
        (self.sources["godot"] / "GodotSharp/Api/Debug/GodotPlugins.dll").unlink()
        self.approve()
        self.assert_code(self.run_stage(apply=True), 2, "missing-runtime")
        self.assertFalse(self.target.exists())

    def test_console_wrapper_requires_its_real_engine(self):
        self.exe = "Godot_v4.7-stable_mono_win64_console.exe"
        self.put("godot", self.exe, pe())
        self.approve()
        self.assert_code(self.run_stage(apply=True), 2, "missing-runtime")
        self.assertFalse(self.target.exists())
        self.put("godot", "Godot_v4.7-stable_mono_win64.exe", pe())
        self.approve()
        self.assert_code(self.run_stage(), 0)

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell execution requires Windows")
    def test_powershell_integrity_acceptance_and_rejection(self):
        # Interpret the real script under both Windows shells. CheckOnly MUST
        # never execute the deliberately non-runnable structural PE stand-ins.
        shells = [shutil.which("powershell.exe"), shutil.which("pwsh.exe")]
        self.assertTrue(all(shells), "Install Windows PowerShell 5.1 and PowerShell 7 for this check")
        before = {k: snapshot(v) for k, v in self.sources.items()}
        for index, shell in enumerate(shells):
            target = self.home / ("中文 空格 trial " + str(index))
            self.assert_code(self.run_stage(target=target, apply=True), 0)
            command = [shell, "-NoLogo", "-NoProfile", "-NonInteractive", "-File",
                       str(target / s.LAUNCHER), "-CheckOnly"]
            def invoke(expected):
                result = subprocess.run(command, capture_output=True, encoding="utf-8",
                                        errors="replace", timeout=30, check=False)
                self.assertEqual(expected, result.returncode, result.stdout + result.stderr)
                return result.stdout
            copied = snapshot(target)
            self.assertIn("PRO05_PRECHECK_OK", invoke(0))
            self.assertEqual(copied, snapshot(target))  # Also no userdata/cache creation.
            victim = target / "dotnet/dotnet.exe"
            original = victim.read_bytes()
            for damage in ("changed", "missing", "incomplete", "empty-inventory"):
                record = (target / s.READY).read_bytes()
                if damage == "changed":
                    victim.write_bytes(b"unexpected changed original stand-in")
                elif damage == "missing":
                    victim.unlink()
                elif damage == "incomplete":
                    (target / s.INCOMPLETE).write_text("not complete", encoding="utf-8")
                else:
                    value = s.read_json(target / s.READY)
                    value["files"] = {}
                    (target / s.READY).write_bytes(s.encoded(value))
                damaged = snapshot(target)
                self.assertNotIn("PRO05_PRECHECK_OK", invoke(2))
                self.assertEqual(damaged, snapshot(target))
                victim.write_bytes(original)
                (target / s.INCOMPLETE).unlink(missing_ok=True)
                (target / s.READY).write_bytes(record)
            self.assertIn("PRO05_PRECHECK_OK", invoke(0))
            self.assertEqual(copied, snapshot(target))
        self.assertEqual(before, {k: snapshot(v) for k, v in self.sources.items()})
        print("PRO05_POWERSHELL:PASS shells=5.1,7 paths=unicode-space damage=4 integrityOnly=true")

    @unittest.skipUnless(os.name == "nt", "Windows native exit forwarding requires Windows")
    def test_powershell_forwards_real_native_exit_and_restores_environment(self):
        # Exercise only launcher control flow with the trusted, read-only Windows
        # whoami utility. This is NOT Godot acceptance; no structural PE is run.
        whoami = Path(os.environ["SystemRoot"]) / "System32/whoami.exe"
        for index, name in enumerate(("powershell.exe", "pwsh.exe")):
            shell = shutil.which(name)
            self.assertIsNotNone(shell)
            target = self.home / ("退出码 中文 " + str(index))
            self.assert_code(self.run_stage(target=target, apply=True), 0)
            executable = target / "godot" / self.exe
            shutil.copyfile(whoami, executable)
            ready = s.read_json(target / s.READY)
            ready["files"]["godot/" + self.exe] = {
                "bytes": executable.stat().st_size, "sha256": s.digest(executable)}
            (target / s.READY).write_bytes(s.encoded(ready))
            launcher = str(target / s.LAUNCHER).replace("'", "''")
            script = """
$names = 'DOTNET_ROOT','DOTNET_ROOT_X64','DOTNET_MULTILEVEL_LOOKUP','DOTNET_CLI_HOME','APPDATA','LOCALAPPDATA'
$before = @{}
foreach ($name in $names) { $before[$name] = [Environment]::GetEnvironmentVariable($name, 'Process') }
$PSNativeCommandUseErrorActionPreference = $true
& '%s'
$code = $LASTEXITCODE
foreach ($name in $names) {
    if ([Environment]::GetEnvironmentVariable($name, 'Process') -cne $before[$name]) { exit 99 }
}
exit $code
""" % launcher
            encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
            result = subprocess.run([shell, "-NoLogo", "-NoProfile", "-NonInteractive",
                                     "-EncodedCommand", encoded], capture_output=True,
                                    encoding="utf-8", errors="replace", timeout=30)
            self.assertEqual(1, result.returncode, result.stdout + result.stderr)
            self.assertTrue((self.data / "userdata/roaming").is_dir())
            self.assertFalse((target / "userdata").exists())
        print("PRO05_LAUNCHER_EXIT:PASS shells=5.1,7 exit=1 restored=true control=whoami nativeGame=false")

    def test_fixed_original_fixture_cannot_be_replaced(self):
        self.put("project", "Next/fixture/ERB/MAIN.ERB", b"; unreviewed replacement")
        self.approve()
        self.assert_code(self.run_stage(apply=True), 2, "overlay-mismatch")
        self.assertFalse(self.target.exists())

    def test_generated_original_import_sidecars_are_retained_not_new_scripts(self):
        self.put("project", "Next/NextWorkbench.cs.uid", b"uid://originaltest123\n")
        self.put("project", "Next/fixture/resources/probe.png.import",
                 b'[remap]\nimporter="texture"\npath="res://.godot/imported/probe.ctex"\n'
                 b'[deps]\nsource_file="res://Next/fixture/resources/probe.png"\n')
        self.put("project", ".godot/imported/probe.ctex", b"original import stand-in")
        csv_import = self.put("project", "Next/fixture/resources/NEXT_DUPLICATES.csv.import",
            b'[remap]\nimporter="csv_translation"\n[deps]\n'
            b'source_file="res://Next/fixture/resources/NEXT_DUPLICATES.csv"\n')
        self.approve()
        self.assert_code(self.run_stage(), 0)
        original = csv_import.read_bytes()
        csv_import.write_bytes(original.replace(b'NEXT_DUPLICATES.csv"', b'other.csv"'))
        self.approve()
        self.assert_code(self.run_stage(), 2, "overlay-mismatch")
        csv_import.write_bytes(original)
        bad = self.put("project", "Next/unreviewed.cs.uid", b"uid://unreviewed123\n")
        self.approve()
        self.assert_code(self.run_stage(), 2, "overlay-mismatch")
        bad.unlink()
        self.put("project", "Next/NextWorkbench.cs.uid", b"not a Godot UID")
        self.approve()
        self.assert_code(self.run_stage(), 2, "overlay-mismatch")

    def test_original_asset_imports_and_declared_translation_are_retained(self):
        # Actual fixed Godot import produces sidecars for the original SVG/PNG
        # assets, and treats GAMEBASE's numeric second header as a CSV locale.
        for relative in ("reading-scene.svg", "w1-original-portrait/sprite-8dc024605abc4782594bf1a37c0ed95ba66db58d6292b1f41cc98b9a237d3953.png"):
            asset = "Next/" + relative
            self.put("project", asset + ".import", (
                '[remap]\nimporter="texture"\n[deps]\nsource_file="res://' + asset + '"\n').encode())
        translated = "Next/fixture/CSV/GAMEBASE.986430.translation"
        metadata = (b'[remap]\nimporter="csv_translation"\n[deps]\n'
                    b'source_file="res://Next/fixture/CSV/GAMEBASE.CSV"\n'
                    b'dest_files=["res://Next/fixture/CSV/GAMEBASE.986430.translation"]\n')
        imported = self.put("project", "Next/fixture/CSV/GAMEBASE.CSV.import", metadata)
        output = self.put("project", translated, b"Original derived-resource stand-in; never executed")
        self.approve()
        self.assert_code(self.run_stage(), 0)
        # It is not an extension-wide exemption: an undeclared extra output,
        # wrong source/importer, or absent declared output must still fail.
        extra = self.put("project", "Next/fixture/CSV/other.translation", b"not declared")
        self.approve()
        self.assert_code(self.run_stage(), 2, "overlay-mismatch")
        extra.unlink()
        for changed in (metadata.replace(b'csv_translation', b'unknown'),
                        metadata.replace(b'GAMEBASE.CSV"', b'other.csv"')):
            imported.write_bytes(changed)
            self.approve()
            self.assert_code(self.run_stage(), 2, "overlay-mismatch")
        imported.write_bytes(metadata)
        output.unlink()
        self.approve()
        self.assert_code(self.run_stage(apply=True), 2, "missing-resource")
        self.assertFalse(self.target.exists())

    def test_missing_referenced_resource_is_not_silently_removed(self):
        self.put("project", "example.tscn", b'[ext_resource type="FontFile" path="res://missing-font.ttf" id="1"]\n')
        self.approve()
        self.assert_code(self.run_stage(apply=True), 2, "missing-resource")
        self.assertFalse(self.target.exists())

    def test_keep_import_requires_source_not_unused_remap_output(self):
        source = self.put("project", "config.toml", b"# Original kept config stand-in\n")
        self.put("project", "config.toml.import",
                 b'[remap]\nimporter="keep"\npath="res://.godot/imported/config-uid.res"\n[params]\n')
        self.approve()
        before = snapshot(self.sources["project"])
        report = self.run_stage()
        self.assert_code(report, 0)
        self.assertIn("unused-keep-remap", {x["code"] for x in report["build_notes"]})
        self.assertEqual(before, snapshot(self.sources["project"]))
        # A real scene reference to the same missing resource is still blocked.
        scene = self.put("project", "needs-kept.tscn",
                         b'[ext_resource type="Resource" path="res://.godot/imported/config-uid.res" id="1"]\n')
        self.approve()
        self.assert_code(self.run_stage(apply=True), 2, "missing-resource")
        self.assertFalse(self.target.exists())
        scene.unlink()
        source.unlink()
        self.approve()
        self.assert_code(self.run_stage(apply=True), 2, "missing-resource")
        self.assertFalse(self.target.exists())

    def test_missing_editor_plugin_is_recorded_but_runtime_autoload_is_required(self):
        project = self.sources["project"] / "project.godot"
        project.write_bytes(project.read_bytes() +
            b'\n[editor_plugins]\nenabled=PackedStringArray("res://addons/absent/plugin.cfg")\n')
        self.approve()
        before = project.read_bytes()
        report = self.run_stage()
        self.assert_code(report, 0)
        self.assertIn("missing-editor-plugin", {x["code"] for x in report["build_notes"]})
        self.assertEqual(before, project.read_bytes())
        project.write_bytes(before + b'\n[autoload]\nRequired="*res://addons/absent/plugin.cfg"\n')
        self.approve()
        self.assert_code(self.run_stage(apply=True), 2, "missing-resource")
        self.assertFalse(self.target.exists())

    def test_unknown_upstream_is_blocked(self):
        self.put("project", ".next-overlay.json", s.encoded({"upstream": "unknown", "files": {"Next/x": "x"}}))
        self.approve()
        self.assert_code(self.run_stage(), 2, "upstream-mismatch")

    def test_sdk_and_build_files_are_explicitly_excluded(self):
        self.put("dotnet", "sdk/9.0.100/dotnet.dll", b"original SDK stand-in")
        self.put("project", "example.csproj", b"<Project/>")
        self.put("project", "obj/example.tmp", b"intermediate")
        self.put("godot", "GodotSharp/Tools/example.dll", b"editor tooling")
        report = self.run_stage(apply=True)
        self.assert_code(report, 0)
        self.assertIn("sdk", report["components"]["dotnet"]["excluded_build_only"])
        self.assertFalse((self.target / "dotnet/sdk").exists())
        self.assertFalse((self.target / "project/example.csproj").exists())
        self.assertFalse((self.target / "godot/GodotSharp/Tools").exists())

    def test_sqlite_runtime_assembly_is_not_a_private_database(self):
        # Regression from the real fixed-upstream Windows build: Sqlite is a
        # .NET namespace token here, not the extension of a database or backup.
        assembly = f"{s.BUILD}/Microsoft.Data.Sqlite.dll"
        data = b"Original managed-file stand-in, never executed."
        self.put("project", assembly, data)
        deps_path = self.sources["project"] / s.BUILD / (s.ASSEMBLY + ".deps.json")
        deps = s.read_json(deps_path)
        deps["targets"][deps["runtimeTarget"]["name"]]["Sqlite/8.0.0"] = {
            "runtime": {"lib/net8.0/Microsoft.Data.Sqlite.dll": {}}}
        deps_path.write_bytes(s.encoded(deps))
        self.approve()
        self.assert_code(self.run_stage(apply=True), 0)
        self.assertEqual(data, (self.target / "project" / assembly).read_bytes())
        (self.sources["project"] / assembly).unlink()
        self.assert_code(self.run_stage(target=self.home / "missing-loader"), 2, "missing-dependency")

    def test_private_material_in_runtime_selection_is_rejected(self):
        for name in ["test.sav", "test.sav.backup", ".env", "endpoint.json", "private.7Z", "ERB/PRIVATE.ERB",
                     "private.sqlite", "private.sqlite.backup", "Microsoft.Data.Sqlite.dll",
                     f"{s.BUILD}/private.sqlite.dll", f"{s.BUILD}/Microsoft.Data.Sqlite.dll.sav"]:
            with self.subTest(name=name):
                path = self.put("project", name, b"original forbidden-file test bytes")
                try:
                    self.assert_code(self.run_stage(apply=True), 2, "invalid-input")
                    self.assertFalse(self.target.exists())
                finally:
                    path.unlink()

    def test_distribution_is_always_blocked(self):
        self.assert_code(self.run_stage(apply=True, distribution=True), 2, "distribution-blocked")
        self.assertFalse(self.target.exists())

    def test_invalid_approval_json_is_not_a_traceback(self):
        self.review.write_text('{"scope":"one","scope":"two"}')
        self.assert_code(self.run_stage(apply=True), 2, "invalid-input")
        self.assertFalse(self.target.exists())

    def test_invalid_portable_names_and_traversal(self):
        for name in ["../x.exe", "/x.exe", "C:/x.exe", "con.exe", "a/../x", "a\\x", "a./x", "a//x"]:
            with self.subTest(name=name):
                report = s.stage(self.sources, self.target, name, self.review, apply=True, **self.options)
                self.assert_code(report, 2, "invalid-input")
                self.assertFalse(self.target.exists())

    def test_case_collisions_are_rejected(self):
        a = self.put("project", "Case.txt", b"A")
        b = self.sources["project"] / "case.TXT"
        if b.exists():
            # A case-insensitive host already cannot create the colliding entry.
            self.assertEqual(a.read_bytes(), b.read_bytes())
            return
        b.write_bytes(b"B")
        self.assert_code(self.run_stage(apply=True), 2, "invalid-input")
        self.assertFalse(self.target.exists())

    def test_source_target_overlap_is_blocked(self):
        target = self.sources["project"] / "trial"
        self.assert_code(self.run_stage(target=target, apply=True), 2, "overlapping-paths")
        self.assertFalse(target.exists())

    def test_interrupted_copy_leaves_only_new_incomplete_directory(self):
        before = {k: snapshot(v) for k, v in self.sources.items()}
        old = self.home / "old"
        old.mkdir()
        (old / "data.txt").write_bytes(b"old installation")
        def fail(source, target):
            target.write(b"partial")
            raise OSError(errno.ENOSPC, "original injected disk-full failure")
        with patch.object(s.shutil, "copyfileobj", side_effect=fail):
            report = self.run_stage(apply=True)
        self.assert_code(report, 5, "copy-failed")
        self.assertTrue((self.target / s.INCOMPLETE).exists())
        self.assertFalse((self.target / s.READY).exists())
        self.assertFalse((self.target / s.LAUNCHER).exists())
        self.assertEqual(b"old installation", (old / "data.txt").read_bytes())
        self.assertEqual(before, {k: snapshot(v) for k, v in self.sources.items()})

    def test_input_added_during_copy_never_becomes_ready(self):
        copy = shutil.copyfileobj
        changed = False
        def mutate(src, dst):
            nonlocal changed
            copy(src, dst)
            if not changed:
                self.put("project", "late-added.txt", b"concurrent local edit")
                changed = True
        with patch.object(s.shutil, "copyfileobj", side_effect=mutate):
            report = self.run_stage(apply=True)
        self.assert_code(report, 5, "copy-failed")
        self.assertTrue((self.target / s.INCOMPLETE).exists())
        self.assertFalse((self.target / s.READY).exists())

    def test_target_creation_race_preserves_the_other_directory(self):
        original_preflight = s.preflight
        def concurrent(*args, **kwargs):
            answer = original_preflight(*args, **kwargs)
            self.target.mkdir()
            (self.target / "other.txt").write_bytes(b"not owned by this script")
            return answer
        with patch.object(s, "preflight", side_effect=concurrent):
            report = self.run_stage(apply=True)
        self.assert_code(report, 3, "copy-failed")
        self.assertEqual({"other.txt": b"not owned by this script"}, snapshot(self.target))

    def test_symlink_source_does_not_copy_outside_data(self):
        outside = self.home / "outside.txt"
        outside.write_bytes(b"not part of reviewed inputs")
        link = self.sources["project"] / "outside-link.txt"
        try:
            link.symlink_to(outside)
        except OSError:
            self.skipTest("Creating symlinks requires privileges on this host")
        self.assert_code(self.run_stage(apply=True), 2, "invalid-input")
        self.assertFalse(self.target.exists())
        self.assertEqual(b"not part of reviewed inputs", outside.read_bytes())

    def test_directory_creation_permission_error_has_io_exit_code(self):
        before = snapshot(self.home)
        with patch.object(s.Path, "mkdir", side_effect=PermissionError(errno.EACCES, "synthetic denied")):
            report = self.run_stage(apply=True)
        self.assert_code(report, 5, "copy-failed")
        self.assertFalse(self.target.exists())
        self.assertEqual(before, snapshot(self.home))

    def test_space_probe_failure_cannot_be_ready(self):
        before = snapshot(self.home)
        with patch.object(s, "volume_allocation", side_effect=OSError("synthetic volume probe unavailable")):
            report = self.run_stage(apply=True)
        self.assert_code(report, 2, "invalid-input")
        self.assertFalse(self.target.exists())
        self.assertEqual(before, snapshot(self.home))

    def test_large_cluster_space_estimate_uses_observed_unit(self):
        with patch.object(s, "volume_allocation", return_value=("synthetic-volume", 65536)):
            report = self.run_stage()
        self.assert_code(report, 0)
        volume = report["space_by_volume"][0]
        self.assertEqual(65536, volume["allocation_estimate_unit"])
        file_count = sum(v["files"] for v in report["components"].values()) + 1
        self.assertGreaterEqual(volume["copy_peak_estimate"], file_count * 65536)
        self.assertFalse(self.target.exists())

    def test_cli_actual_dry_run_and_missing_inputs_exit_codes(self):
        base = [sys.executable, "-m", "tools.release.pro05.stage"]
        args = sum(([f"--{name}", str(path)] for name, path in self.sources.items()), [])
        args += ["--target", str(self.target), "--godot-exe", self.exe, "--review", str(self.review),
                 "--data-root", str(self.data), "--build-commit", ADMITTED, "--build-tree", ADMITTED_TREE]
        proc = subprocess.run(base + args, cwd=s.ROOT, capture_output=True, text=True, check=False)
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual("ready-for-local-copy", json.loads(proc.stdout)["status"])
        self.assertFalse(self.target.exists())
        args[args.index("--dotnet") + 1] = str(self.home / "missing runtime")
        proc = subprocess.run(base + args, cwd=s.ROOT, capture_output=True, text=True, check=False)
        self.assertEqual(2, proc.returncode, proc.stderr)
        self.assertTrue(json.loads(proc.stdout)["errors"])
        self.assertFalse(self.target.exists())

    def test_build_review_ready_and_external_expectation_are_bound(self):
        review = s.read_json(self.review)
        self.assertEqual(ADMITTED, review["baseline"])
        self.assertEqual(ADMITTED, review["build"]["baseline"])
        self.assertEqual(ADMITTED, review["build"]["source_commit"])
        self.assertEqual(ADMITTED_TREE, review["build"]["source_tree"])
        original = snapshot(self.home)
        for options in ({"build_commit": "7d5ed067f6b590c5b9757f23d3bfe88395bb96f6"},
                        {"build_tree": "9c6ca5a91811881b8592a07f337518c3d3333e48"},
                        {"build_commit": None}):
            self.assert_code(self.run_stage(apply=True, **options), 2, "build-mismatch")
            self.assertEqual(original, snapshot(self.home))
        record = self.sources["project"] / s.BUILD_RECORD
        contents = record.read_bytes()
        for replacement in (None, contents.replace(ADMITTED.encode(), b"7d5ed067f6b590c5b9757f23d3bfe88395bb96f6")):
            if replacement is None:
                record.unlink()
            else:
                record.write_bytes(replacement)
            before = snapshot(self.home)
            self.assert_code(self.run_stage(apply=True), 2, "build-mismatch")
            self.assertEqual(before, snapshot(self.home))
        record.write_bytes(contents)
        retired = json.loads(contents)
        retired["source_commit"] = "7d5ed067f6b590c5b9757f23d3bfe88395bb96f6"
        retired["source_tree"] = "9c6ca5a91811881b8592a07f337518c3d3333e48"
        record.write_bytes(s.encoded(retired))
        self.assert_code(self.run_stage(apply=True, build_commit=retired["source_commit"],
                                       build_tree=retired["source_tree"]), 2, "build-mismatch")
        record.write_bytes(contents)
        # Even re-approving a component digest without a fresh matching build
        # receipt must not silently certify a changed managed assembly.
        assembly = self.sources["project"] / s.BUILD / (s.ASSEMBLY + ".dll")
        previous = assembly.read_bytes()
        assembly.write_bytes(b"changed after build")
        changed = s.read_json(self.review)
        changed["components"]["project"]["sha256"] = s.tree_digest(s.inventory("project", self.sources["project"])[0])
        self.review.write_bytes(s.encoded(changed))
        self.assert_code(self.run_stage(apply=True), 2, "build-mismatch")
        self.assertFalse(self.target.exists())
        self.assertFalse(self.data.exists())
        assembly.write_bytes(previous)
        self.review.write_bytes(s.encoded(review))
        report = self.run_stage(apply=True)
        self.assert_code(report, 0)
        ready = s.read_json(self.target / s.READY)
        actual = s.read_json(self.target / "project" / s.BUILD_RECORD)
        self.assertEqual(review["build"], actual)
        self.assertEqual(actual, ready["build"])
        self.assertEqual(actual, report["build"])

    def test_independent_data_survives_parallel_program_and_withdrawal(self):
        self.assert_code(self.run_stage(apply=True), 0)
        marker = self.data / "game/sav/save00.sav"
        marker.parent.mkdir()
        marker.write_bytes(b"ORIGINAL FILE-RETENTION CANARY, NOT A VM SAVE\0v1")
        (self.data / "game/save00.sav").write_bytes(b"ORIGINAL root-path CANARY, NOT VM SAVE")
        saved = snapshot(self.data)
        program = snapshot(self.target)
        second = self.home / "中文 B 版本"
        self.assert_code(self.run_stage(target=second), 0)
        self.assertFalse(second.exists())
        self.assertEqual(saved, snapshot(self.data))
        self.assert_code(self.run_stage(target=second, apply=True), 0)
        self.assertEqual(saved, snapshot(self.data))
        self.assertEqual(program, snapshot(second))
        self.assertFalse((second / "userdata").exists())
        # Remove only our synthetic program A in this TemporaryDirectory; no
        # production delete/cleanup entry point exists or touches test data.
        shutil.rmtree(self.target)
        s.check_data(self.data, s.read_json(second / s.READY)["fixture"], allow_new=False)
        self.assertEqual(saved, snapshot(self.data))
        marker.write_bytes(b"ORIGINAL FILE-RETENTION CANARY, NOT A VM SAVE\0v2")
        s.check_data(self.data, s.read_json(second / s.READY)["fixture"], allow_new=False)
        self.assertEqual(program, snapshot(second))  # Mutable bytes are not program checksums.

    def test_restart_accepts_only_known_outputs_and_default_settings(self):
        self.assert_code(self.run_stage(apply=True), 0)
        game = self.data / "game"
        (game / "DEBUG").mkdir()
        (game / "DEBUG/load_times.log").write_bytes(b"timing")
        (game / "emuera_startup_errors.log").write_bytes(b"diagnostic")
        (game / "save00.sav").write_bytes(b"synthetic canary")
        settings = json.dumps({"UseButtonFocusBackgroundColor": False, "UseNewRandom": False,
                               "UseScopedVariableInstruction": True, "RenderingBackend": "Auto"}, indent=2)
        (game / "setting.json").write_bytes(settings.replace("\n", "\r\n").encode("utf-8-sig"))
        second = self.home / "B"

        def check(code):
            before = snapshot(self.data)
            self.assert_code(self.run_stage(target=second), code, "invalid-data-root" if code else None)
            if os.name == "nt":
                result = subprocess.run(["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive",
                                         "-File", str(self.target / s.LAUNCHER), "-CheckOnly"],
                                        capture_output=True, timeout=30)
                self.assertEqual(result.returncode, code, result.stdout + result.stderr)
            self.assertEqual(before, snapshot(self.data))

        check(0)
        for name in ("DEBUG/other.log", "other.log", "emuera.config"):
            with self.subTest(name=name):
                extra = game / name
                extra.write_bytes(b"USE SAV FOLDER:YES\r\n")
                check(2)
                extra.unlink()
        config = game / "setting.json"
        config.write_bytes(config.read_bytes().replace(b"Auto", b"auto"))
        check(2)

    def test_data_path_ownership_static_identity_and_redirects_refuse(self):
        for path in (None, self.target, self.target / "data", self.home,
                     self.sources["project"], self.home / "missing-parent/data"):
            with self.subTest(path=str(path)):
                before = snapshot(self.home)
                self.assert_code(self.run_stage(data_root=path, apply=True), 2)
                self.assertEqual(before, snapshot(self.home))
        self.data.mkdir()
        self.assert_code(self.run_stage(apply=True), 2, "invalid-data-root")
        self.data.rmdir()  # This test's own empty directory only.
        self.assert_code(self.run_stage(apply=True), 0)
        second = self.home / "B"
        original = self.data / "game/ERB/MAIN.ERB"
        text = original.read_bytes()
        original.write_bytes(text + b"; changed static file")
        before = snapshot(self.home)
        self.assert_code(self.run_stage(target=second, apply=True), 2, "invalid-data-root")
        self.assertEqual(before, snapshot(self.home))
        original.write_bytes(text)
        unknown = self.data / "game/ERB/unreviewed.ERB"
        unknown.write_bytes(b"; not part of the original fixture")
        self.assert_code(self.run_stage(target=second, apply=True), 2, "invalid-data-root")
        unknown.unlink()
        unknown = self.data / "game/unreviewed.sav"
        unknown.write_bytes(b"not an allowed native slot name")
        self.assert_code(self.run_stage(target=second, apply=True), 2, "invalid-data-root")
        unknown.unlink()
        link = self.data / "userdata/canary.bin"
        os.link(original, link)
        before = snapshot(self.home)
        self.assert_code(self.run_stage(target=second, apply=True), 2, "invalid-data-root")
        self.assertEqual(before, snapshot(self.home))
        link.unlink()
        self.assert_code(self.run_stage(target=second), 0)

    def test_data_creation_race_and_interruption_never_adopt_or_erase(self):
        real = s.preflight
        def race(*args, **kwargs):
            result = real(*args, **kwargs)
            self.data.mkdir()
            (self.data / "other.txt").write_bytes(b"not ours")
            return result
        with patch.object(s, "preflight", side_effect=race):
            self.assert_code(self.run_stage(apply=True), 5, "copy-failed")
        self.assertEqual({"other.txt": b"not ours"}, snapshot(self.data))
        self.assertFalse(self.target.exists())
        # Use a different explicit root; never clean/repair the raced directory.
        fresh = self.home / "fresh original data"
        real_copy = s.shutil.copyfileobj
        def fail(src, dst):
            if Path(dst.name).is_relative_to(fresh):
                dst.write(b"partial original fixture")
                raise OSError(errno.ENOSPC, "synthetic data-copy interruption")
            return real_copy(src, dst)
        with patch.object(s.shutil, "copyfileobj", side_effect=fail):
            self.assert_code(self.run_stage(data_root=fresh, apply=True), 5, "copy-failed")
        self.assertTrue((fresh / s.DATA_INCOMPLETE).is_file())
        self.assertTrue((self.target / s.INCOMPLETE).is_file())
        self.assertFalse((self.target / s.READY).exists())
        self.assertEqual({"other.txt": b"not ours"}, snapshot(self.data))
        before = snapshot(self.home)
        self.assert_code(self.run_stage(target=self.home / "next", data_root=fresh, apply=True), 2, "invalid-data-root")
        self.assertEqual(before, snapshot(self.home))

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell retention checks require Windows")
    def test_powershell_sibling_data_reuse_and_damage_are_readonly(self):
        self.assert_code(self.run_stage(apply=True), 0)
        second = self.home / "中文 B 试装"
        self.assert_code(self.run_stage(target=second, apply=True), 0)
        save = self.data / "game/sav/save00.sav"
        save.parent.mkdir()
        save.write_bytes(b"ORIGINAL FILE CANARY; NOT VM SAVE")
        (self.data / "game/save00.sav").write_bytes(b"ORIGINAL ROOT CANARY; NOT VM SAVE")
        saved = snapshot(self.data)
        shutil.rmtree(self.target)  # Solely the original structural A created above.
        for shell_name in ("powershell.exe", "pwsh.exe"):
            shell = shutil.which(shell_name)
            self.assertIsNotNone(shell)
            def invoke(expected):
                result = subprocess.run([shell, "-NoLogo", "-NoProfile", "-NonInteractive", "-File",
                    str(second / s.LAUNCHER), "-CheckOnly"], capture_output=True,
                    encoding="utf-8", errors="replace", timeout=30)
                self.assertEqual(expected, result.returncode, result.stdout + result.stderr)
            invoke(0)
            self.assertEqual(saved, snapshot(self.data))
            ready_path = second / s.READY
            ready_bytes = ready_path.read_bytes()
            for key, value in (("data_name", second.name), ("data_name", "../outside"),
                               ("baseline", "7d5ed067f6b590c5b9757f23d3bfe88395bb96f6")):
                ready = json.loads(ready_bytes)
                ready[key] = value
                ready_path.write_bytes(s.encoded(ready))
                invoke(2)
                self.assertEqual(saved, snapshot(self.data))
            ready_path.write_bytes(ready_bytes)
            victim = second / "dotnet/dotnet.exe"
            intact = victim.read_bytes()
            victim.write_bytes(b"corrupt original structural bytes")
            invoke(2)
            self.assertEqual(saved, snapshot(self.data))
            victim.write_bytes(intact)
            fixed = self.data / "game/ERB/MAIN.ERB"
            original = fixed.read_bytes()
            fixed.write_bytes(b"changed original fixture")
            damaged = snapshot(self.data)
            invoke(2)
            self.assertEqual(damaged, snapshot(self.data))
            fixed.write_bytes(original)
            invoke(0)
        print("PRO05_DATA_INTEGRITY:PASS shells=5.1,7 A_removed=true canaryOnly=true noVmSaveClaim=true")


class NativeTrialTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true",
                         "Native trial runs on Windows CI; locally use verify_native --prepare")
    def test_actual_windows_native_trial_without_staged_sdk(self):
        # Reuses fixed official tooling and existing original native acceptance.
        # Nothing built here is uploaded. Shared workflow files remain untouched.
        from tools.release.pro05.verify_native import verify
        verify()


if __name__ == "__main__":
    unittest.main()
