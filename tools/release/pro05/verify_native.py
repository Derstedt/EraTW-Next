"""Explicit Windows-only original native trial, never a distribution builder.

Run `python -m tools.release.pro05.verify_native --prepare` to consent to fetching
fixed public upstream source and the already-pinned official Godot toolchain.
Uses existing .NET 8 runtime / SDK 9; creates and retains only new local directories.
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
import time

from tools.ci import godot, native
from tools.compose_gemuera import compose
from tools.native_client import NativeClient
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


def command(args: list[str], cwd: Path, timeout: int = 240) -> str:
    # Windows build/editor descendants may inherit pipe handles after the direct
    # process exits. Files retain diagnostics without waiting for pipe-reader EOF.
    # The process must still terminate inside the same, unchanged deadline.
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        try:
            result = subprocess.run(args, cwd=cwd, stdout=stdout, stderr=stderr, timeout=timeout)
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


def source_identity(root: Path) -> dict:
    """Observe the real clean checkout, never relabel it as the admission SHA."""
    if command(["git", "status", "--porcelain", "--untracked-files=normal"], root, 30).strip():
        raise RuntimeError("Freeze a clean committed source checkout before preparing a build.")
    commit = command(["git", "rev-parse", "HEAD"], root, 30).strip()
    tree = command(["git", "rev-parse", "HEAD^{tree}"], root, 30).strip()
    if not all(re.fullmatch(r"[0-9a-f]{40}", value) for value in (commit, tree)):
        raise RuntimeError("Cannot observe the actual build source identity.")
    return {"source_commit": commit, "source_tree": tree}


@contextmanager
def workspace(path: Path | None):
    # Retain test saves and failed trials, even on error. This interface has no
    # recursive data cleanup, overwrite, migration or reuse of an unknown root.
    if path is None:
        home = Path(tempfile.mkdtemp(prefix="pro05-native-"))
    else:
        s.no_links(path)
        home = Path(os.path.abspath(path))
        if home == s.ROOT or home.is_relative_to(s.ROOT) or s.ROOT.is_relative_to(home):
            raise ValueError("Preparation workspace must be outside the repository.")
        home.mkdir()  # Existing, even empty, is rejected.
    try:
        yield home
    finally:
        print("PRO05_WORKSPACE_RETAINED: local original test data; no distribution or clean-machine claim.")


def runtime_environment(target: Path, data: Path) -> dict:
    user = data / "userdata"
    return {"DOTNET_ROOT": str(target / "dotnet"), "DOTNET_ROOT_X64": str(target / "dotnet"),
            "DOTNET_MULTILEVEL_LOOKUP": "0", "DOTNET_CLI_HOME": str(user),
            "APPDATA": str(user / "roaming"), "LOCALAPPDATA": str(user / "local"),
            "PATH": str(target / "dotnet") + os.pathsep + str(Path(os.environ["SystemRoot"]) / "System32")}


def save_digests(data: Path) -> dict:
    # Only files created by this verifier's original VM scenario. Never upload
    # bytes or inspect a pre-existing player directory.
    return {p.relative_to(data).as_posix(): s.digest(p) for p in data.rglob("*")
            if p.is_file() and re.fullmatch(r"save00\.[^/]+", p.name, re.I)}


def retention_session(target: Path, data: Path, executable: str, index: int, save: bool) -> dict:
    """Existing local control transport, not human input or zero-network proof."""
    endpoint = data / "userdata" / f"retention-{index}.json"
    log = data / "userdata" / f"retention-{index}.txt"
    if endpoint.exists() or log.exists():
        raise RuntimeError("Retention evidence already exists; never overwrite it.")
    # Check the actual launcher again after previous runtime activity. A copy
    # that cannot be relaunched without changing its manifest is not retained.
    checked = command([shutil.which("powershell.exe"), "-NoLogo", "-NoProfile", "-NonInteractive",
                       "-File", str(target / s.LAUNCHER), "-CheckOnly"], target, 30)
    if "PRO05_PRECHECK_OK" not in checked:
        raise RuntimeError("Staged launcher refused the retained data or program.")
    client = None
    with log.open("x", encoding="utf-8") as stream, environment(runtime_environment(target, data)):
        host = subprocess.Popen([str(target / "godot" / executable), "--headless", "--path",
            str(target / "project"), "res://Next/NextWorkbench.tscn", "--",
            "--game-root=" + str(data / "game"), "--next-control=" + str(endpoint)],
            cwd=target / "project", stdout=stream, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 30
            while not endpoint.exists():
                if host.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError("Retention host did not expose its existing local endpoint.")
                time.sleep(.02)
            client = NativeClient(endpoint)
            def wait(text: str, previous: dict | None = None, *, interactive: bool = True):
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline:
                    if host.poll() is not None:
                        raise RuntimeError("Retention host exited before observation.")
                    frame = client.observe()["frame"]
                    if frame and frame.get("Error"):
                        raise RuntimeError("Original VM reported an error during retention trial.")
                    if (frame and any(text in line for line in frame["Lines"])
                            and (not interactive or (not frame.get("Ended") and
                                 frame["RequestId"] >= 0 and frame.get("DecisionId")))
                            and (previous is None or frame["RequestId"] != previous["RequestId"])):
                        return frame
                    time.sleep(.02)
                raise RuntimeError("Original VM did not reach the required retention state.")
            frame = wait("NEXT_STATE:0:")
            for value, text in (("10", "NEXT_STATE:10:"), ("30", "NEXT_SAVED:")) if save else (("40", "NEXT_LOADED:10:初始称呼"),):
                reply = client.request("choose", context=frame["DecisionId"], value=value)
                if not reply.get("queued"):
                    raise RuntimeError("Existing native choice rejected; never retry mutation.")
                frame = wait(text, frame)
            if not client.request("choose", context=frame["DecisionId"], value="90").get("queued"):
                raise RuntimeError("Original Finish was not queued.")
            wait("NEXT_FINISHED:10:", interactive=False)
            try:
                client.request("close")
            except (ConnectionError, OSError):
                pass  # Do not retry close; require normal exit and shutdown evidence.
            code = host.wait(timeout=20)
            if code != 0:
                raise RuntimeError("Retention host returned a nonzero exit.")
        finally:
            if host.poll() is None:
                host.terminate()
                host.wait(timeout=10)
    text = log.read_text(encoding="utf-8", errors="replace")
    if any(line.lstrip().lower().startswith(("error:", "script error:", "unhandled exception"))
           or (line.startswith("ERATW_") and ":FAIL" in line) for line in text.splitlines()):
        raise RuntimeError("Retention log contains native errors; retained locally for inspection.")
    shutdowns = [json.loads(line.split(":PASS ", 1)[1]) for line in text.splitlines()
                 if line.startswith("ERATW_NATIVE_SHUTDOWN:PASS ")]
    if len(shutdowns) != 1 or not all(shutdowns[0].get(k) is True
            for k in ("nativeStopped", "processingStopped", "readerReleased")):
        raise RuntimeError("Retention session did not provide complete shutdown evidence.")
    return {"session": index, "exit_code": code, "operation": "save" if save else "load",
            "observed_state": 10, "shutdown": shutdowns[0]}


def _import_processes(executable: Path) -> tuple[list[int], list[int]]:
    # Toolhelp snapshot only: no process handles, command lines or paths in logs.
    import ctypes as c
    from ctypes.wintypes import DWORD, HANDLE, LONG, WCHAR

    class ProcessEntry(c.Structure):  # PROCESSENTRY32W (tlhelp32.h)
        _fields_ = [("size", DWORD), ("usage", DWORD), ("pid", DWORD), ("heap", c.c_size_t),
                    ("module", DWORD), ("threads", DWORD), ("parent", DWORD), ("priority", LONG),
                    ("flags", DWORD), ("name", WCHAR * 260)]

    kernel = c.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.restype = HANDLE
    snapshot = HANDLE(kernel.CreateToolhelp32Snapshot(2, 0))  # TH32CS_SNAPPROCESS
    if snapshot.value == HANDLE(-1).value:
        raise c.WinError(c.get_last_error())
    wrappers, engines = [], []
    wrapper = executable.name.lower()
    engine = wrapper.replace("_console.exe", ".exe")
    try:
        entry = ProcessEntry(size=c.sizeof(ProcessEntry))
        if not kernel.Process32FirstW(snapshot, c.byref(entry)):
            raise c.WinError(c.get_last_error())
        while True:
            if entry.parent == os.getpid() and entry.name.lower() == wrapper:
                wrappers.append(entry.pid)
            elif entry.name.lower() == engine:
                engines.append((entry.parent, entry.pid))
            if not kernel.Process32NextW(snapshot, c.byref(entry)):
                if c.get_last_error() != 18:  # ERROR_NO_MORE_FILES
                    raise c.WinError(c.get_last_error())
                break
    finally:
        kernel.CloseHandle(snapshot)
    return wrappers, [pid for parent, pid in engines if parent in wrappers]


@contextmanager
def _observe_import(executable: Path):
    # Godot 4.7's console wrapper waits for the whole job, not just the editor.
    # Sample before subprocess.run cleans up on timeout; never change its deadline.
    from threading import Event, Thread

    done = Event()
    start = time.monotonic()

    def observe():
        for at in (1, 30, 230):
            if done.wait(start + at - time.monotonic()):
                return
            try:
                wrappers, engines = _import_processes(executable)
                state = f"wrapper_pids={wrappers} editor_pids={engines}"
            except OSError as error:
                state = f"snapshot_unavailable={error.winerror}"
            if not done.is_set():
                print(f"PRO05_IMPORT_WAIT elapsed={time.monotonic() - start:.1f}s {state}", flush=True)

    try:
        Thread(target=observe, daemon=True).start()
    except RuntimeError:
        print("PRO05_IMPORT_WAIT observer_unavailable", flush=True)
    try:
        yield
    finally:
        done.set()


def verify(work_root: Path | None = None, stage_only: bool = False) -> None:
    if os.name != "nt":
        raise RuntimeError("This acceptance needs Windows; Linux cannot certify it.")
    dotnet = shutil.which("dotnet")
    git = shutil.which("git")
    shell = shutil.which("powershell.exe")
    if not all((dotnet, git, shell)):
        raise RuntimeError("Need trusted Git, .NET 8 runtime / SDK 9 and Windows PowerShell 5.1.")
    installed = Path(dotnet).parent
    identity = source_identity(s.ROOT)
    with workspace(work_root) as home:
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
            with _observe_import(executable):
                output = command([str(executable), "--headless", "--path", str(upstream),
                                  "--editor", "--import", "--quit"], upstream)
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
            if identity != source_identity(s.ROOT):
                raise RuntimeError("Build source changed while composing/building/importing.")
            receipt = {"baseline": s.BASELINE, "upstream": s.PIN, **identity,
                       "project_sha256": s.tree_digest(s.inventory("project", upstream)[0])}
            with (upstream / s.BUILD_RECORD).open("xb") as output:
                output.write(s.encoded(receipt))
            before = {k: s.inventory(k, v)[0] for k, v in sources.items()}
            data = home / "原创 测试数据"
            options = {"data_root": data, "build_commit": identity["source_commit"],
                       "build_tree": identity["source_tree"]}
            targets = []
            for index, name in enumerate(("trial", "中文 空格试装")):
                target = home / name
                report, _ = s.preflight(sources, target, executable.name, **options)
                review = report["review_template"]
                for item in review["components"].values():
                    item.update(decision="approved-local-use", evidence=
                        "Issue #145: isolated original fixture validation only; fixed public upstream, "
                        "official pinned Godot and installed Microsoft runtime. NOT redistribution clearance.")
                review_path = home / "local-review.json"
                review_path.write_bytes(s.encoded(review))
                result = s.stage(sources, target, executable.name, review_path, apply=True, **options)
                if result["exit_code"]:
                    raise RuntimeError("Real-build preflight refused: " + json.dumps(result["errors"]))
                targets.append(target)
                if stage_only:
                    continue
                copied_dotnet = target / "dotnet/dotnet.exe"
                user = data / "userdata"
                with environment(runtime_environment(target, data)):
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
                        data / "game", "NEXT_READY", user / f"appearance-{index}.json", "write")
                print("PRO05_NATIVE_TRIAL:PASS " + json.dumps({"pathCase": index,
                    "native": smoke, "stagedSdkCount": 0, "platform": "Windows",
                    "sdkUsedOnlyToBuild": sdk, "runtime": runtime.name,
                    "godotSha256": godot.DIGESTS["win64"], "upstream": s.PIN}))
            if not stage_only:
                fixture = s.fixture_files(before["project"])
                s.check_data(data, fixture, allow_new=False)
                sessions = [retention_session(targets[0], data, executable.name, 0, save=True)]
                saved = save_digests(data)
                if not saved:
                    raise RuntimeError("Original VM Save produced no save00 file.")
                sessions.append(retention_session(targets[0], data, executable.name, 1, save=False))
                if save_digests(data) != saved:
                    raise RuntimeError("Same-program restart/load changed the native save bytes.")
                # Withdraw only program A created by this call. No deletion API
                # is offered and the independent data root is always retained.
                targets[0].rename(home / "retired-program-A")
                sessions.append(retention_session(targets[1], data, executable.name, 2, save=False))
                if save_digests(data) != saved:
                    raise RuntimeError("Program B load changed the native save bytes.")
                s.check_data(data, fixture, allow_new=False)
                print("PRO05_RETENTION:PASS " + json.dumps({"sessions": sessions,
                    "save_sha256": saved, "withdrawal": "program-A-renamed", "actualVm": True,
                    "humanInput": False, "controlTransport": "explicit developer loopback"}))
            else:
                print("PRO05_STAGED_ONLY: runtime not executed; A/B share original test data.")
            print("PRO05_BUILD_IDENTITY " + json.dumps({"baseline": s.BASELINE, **identity}))
            if before != {k: s.inventory(k, v)[0] for k, v in sources.items()}:
                raise RuntimeError("Original build inputs changed during staged execution.")
        finally:
            # Only the uniquely-created directory returned by the trusted installer.
            shutil.rmtree(executable.parent.parent)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true", required=True,
                        help="Explicitly allow fixed public tooling preparation for this trial.")
    parser.add_argument("--work-root", type=Path, help="New outside-repository directory; retained for manual local verification.")
    parser.add_argument("--stage-only", action="store_true", help="Build/import and stage A/B only; explicitly NOT runtime acceptance.")
    args = parser.parse_args()
    verify(args.work_root, args.stage_only)


if __name__ == "__main__":
    main()
