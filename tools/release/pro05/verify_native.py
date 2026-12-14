"""Explicit Windows-only original native trial, never a distribution builder.

Run `python -m tools.release.pro05.verify_native --prepare` to consent to fetching
fixed public upstream source and the already-pinned official Godot toolchain.
Uses existing .NET 8 runtime / SDK 9; creates only disposable new directories.
The same check runs in the existing Windows PR test job. No artifact is uploaded.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from tools.ci import godot, native
from tools.compose_gemuera import compose
from tools.release.pro05 import stage as s


@contextmanager
def environment(values: dict[str, str | None]):
    old = {name: os.environ.get(name) for name in values}
    for name, value in values.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value
    try:
        yield
    finally:
        for name, value in old.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def command(args: list[str], cwd: Path, timeout: int = 240, *, env: dict[str, str] | None = None) -> str:
    # Windows build/editor descendants may inherit pipe handles after the direct
    # process exits. Files retain diagnostics without waiting for pipe-reader EOF.
    # The process must still terminate inside the same, unchanged deadline.
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        try:
            result = subprocess.run(args, cwd=cwd, stdout=stdout, stderr=stderr, timeout=timeout, env=env)
        except subprocess.TimeoutExpired as error:
            stdout.seek(0)
            stderr.seek(0)
            detail = (stdout.read() + stderr.read()).decode("utf-8", errors="replace")
            raise RuntimeError(f"{args[0]} exceeded the unchanged {timeout}s limit:\n" + detail) from error
        stdout.seek(0)
        stderr.seek(0)
        detail = (stdout.read() + stderr.read()).decode("utf-8", errors="replace")
    if result.returncode:
        raise RuntimeError(f"{args[0]} failed ({result.returncode}):\n" + detail)
    return detail


def verify() -> None:
    if os.name != "nt":
        raise RuntimeError("This acceptance needs Windows; Linux cannot certify it.")
    dotnet = shutil.which("dotnet")
    git = shutil.which("git")
    shell = shutil.which("powershell.exe")
    if not all((dotnet, git, shell)):
        raise RuntimeError("Need trusted Git, .NET 8 runtime / SDK 9 and Windows PowerShell 5.1.")
    installed = Path(dotnet).parent
    with tempfile.TemporaryDirectory(prefix="pro05-native-") as temp:
        home = Path(temp)
        sdks = command([dotnet, "--list-sdks"], home, 30)
        versions = re.findall(r"^(9\.\d+\.\d+) \[", sdks, re.M)
        if not versions:
            raise RuntimeError("SDK 9 is required for the fixed native build; no framework retargeting.")
        sdk = max(versions, key=s.version)
        runtimes = [p for p in (installed / "shared/Microsoft.NETCore.App").iterdir()
                    if re.fullmatch(r"8\.0\.\d+", p.name)]
        if not runtimes:
            raise RuntimeError("The fixed native assembly needs the .NET 8 runtime.")
        runtime = max(runtimes, key=lambda p: s.version(p.name))
        upstream = home / "upstream"
        command([git, "init", str(upstream)], home)
        command([git, "config", "core.autocrlf", "false"], upstream)
        command([git, "fetch", "--depth=1", "https://github.com/wwwXiaoHan17/gEmuera.git", s.PIN], upstream)
        command([git, "checkout", "--detach", "FETCH_HEAD"], upstream)
        if command([git, "rev-parse", "HEAD"], upstream).strip() != s.PIN:
            raise RuntimeError("Fetched upstream did not match its fixed identity.")
        compose(upstream, s.ROOT)
        compose(upstream, s.ROOT)
        (upstream / "global.json").write_bytes(s.encoded({"sdk": {"version": sdk}}))
        command([dotnet, "build", "gemuera-c#.csproj", "-c", "Debug"], upstream)
        # Reuse the installer without exporting a soon-to-be-cleaned path into
        # later shared workflow steps. No job-wide environment is modified.
        with environment({"GITHUB_ENV": None}):
            executable = godot.install()
        try:
            with godot.import_environment() as env:
                output = command([str(executable), "--headless", "--path", str(upstream),
                                  "--editor", "--import", "--quit"], upstream, env=env)
            # Preserve import diagnostics; a successful native run is still required.
            for line in output.splitlines():
                if "ERROR:" in line or "WARNING:" in line:
                    print(line)
            print("PRO05_IMPORT_EXIT:0")
            runtime_input = home / "runtime-only"
            runtime_input.mkdir()
            shutil.copy2(installed / "dotnet.exe", runtime_input / "dotnet.exe")
            shutil.copytree(runtime, runtime_input / "shared/Microsoft.NETCore.App" / runtime.name)
            fxr = installed / "host/fxr" / runtime.name
            if not fxr.is_dir():
                raise RuntimeError("Matching hostfxr for the .NET 8 runtime is missing.")
            shutil.copytree(fxr, runtime_input / "host/fxr" / runtime.name)
            for notice in ("LICENSE.txt", "ThirdPartyNotices.txt"):
                if (installed / notice).is_file():
                    shutil.copy2(installed / notice, runtime_input / notice)
            sources = {"project": upstream, "godot": executable.parent, "dotnet": runtime_input}
            before = {k: s.inventory(k, v)[0] for k, v in sources.items()}
            for index, name in enumerate(("trial", "中文 空格试装")):
                target = home / name
                report, _ = s.preflight(sources, target, executable.name)
                review = report["review_template"]
                for item in review["components"].values():
                    item.update(decision="approved-local-use", evidence=
                        "Issue #145: isolated original fixture validation only; fixed public upstream, "
                        "official pinned Godot and installed Microsoft runtime. NOT redistribution clearance.")
                review_path = home / "local-review.json"
                review_path.write_bytes(s.encoded(review))
                result = s.stage(sources, target, executable.name, review_path, apply=True)
                if result["exit_code"]:
                    raise RuntimeError("Real-build preflight refused: " + json.dumps(result["errors"]))
                copied_dotnet = target / "dotnet/dotnet.exe"
                user = target / "userdata"
                for child in ("roaming", "local"):
                    (user / child).mkdir(parents=True)
                with environment({"DOTNET_ROOT": str(target / "dotnet"),
                                  "DOTNET_ROOT_X64": str(target / "dotnet"),
                                  "DOTNET_MULTILEVEL_LOOKUP": "0",
                                  "DOTNET_CLI_HOME": str(user),
                                  "APPDATA": str(user / "roaming"),
                                  "LOCALAPPDATA": str(user / "local"),
                                  "PATH": str(target / "dotnet") + os.pathsep +
                                          str(Path(os.environ["SystemRoot"]) / "System32")}):
                    if command([str(copied_dotnet), "--list-sdks"], target, 30).strip():
                        raise RuntimeError("The staged launch unexpectedly discovers an SDK.")
                    if (target / "dotnet/sdk").exists():
                        raise RuntimeError("An SDK was copied into the trial.")
                    check = command([shell, "-NoLogo", "-NoProfile", "-NonInteractive", "-File",
                                     str(target / s.LAUNCHER), "-CheckOnly"], target, 30)
                    if "PRO05_PRECHECK_OK" not in check:
                        raise RuntimeError("PowerShell did not validate the real staged inventory.")
                    # Same native scene and original fixture as the launcher. The
                    # existing test drives original ERB and requires clean shutdown.
                    smoke = native.execute(str(target / "godot" / executable.name), target / "project",
                        target / "project/Next/fixture", "NEXT_READY", user / "appearance.json", "write")
                print("PRO05_NATIVE_TRIAL:PASS " + json.dumps({"pathCase": index,
                    "native": smoke, "stagedSdkCount": 0, "platform": "Windows",
                    "sdkUsedOnlyToBuild": sdk, "runtime": runtime.name,
                    "godotSha256": godot.DIGESTS["win64"], "upstream": s.PIN}))
            if before != {k: s.inventory(k, v)[0] for k, v in sources.items()}:
                raise RuntimeError("Original build inputs changed during staged execution.")
        finally:
            # Only the uniquely-created directory returned by the trusted installer.
            shutil.rmtree(executable.parent.parent)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true", required=True,
                        help="Explicitly allow fixed public tooling preparation for this trial.")
    parser.parse_args()
    verify()


if __name__ == "__main__":
    main()
