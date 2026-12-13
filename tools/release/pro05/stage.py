"""PRO05 local-only Windows native-project staging experiment.

Consume reviewed, already-built inputs; never download, compose, build or run
them. This is not an exporter, installer, redistribution approval or a public
package protocol. Run from the repository: python -m tools.release.pro05.stage.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import struct
import sys

from tools.compose_gemuera import PIN, fixture_image

BASELINE = "7d5ed067f6b590c5b9757f23d3bfe88395bb96f6"
ROOT = Path(__file__).resolve().parents[3]
SCOPE = "local-development-only"
COMPONENTS = ("project", "godot", "dotnet")
BUILD = ".godot/mono/temp/bin/Debug"
ASSEMBLY = "gemuera-c#"
READY = ".pro05-ready.json"
INCOMPLETE = ".pro05-incomplete"
LAUNCHER = "Start-Original.ps1"
DEFAULT_RESERVE = 64 * 1024 * 1024
FORBIDDEN = {".sav", ".log", ".pem", ".key", ".sqlite", ".7z", ".zip", ".rar"}
BUILD_SUFFIXES = {".csproj", ".sln", ".slnx", ".props", ".targets"}
RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
            *(f"lpt{i}" for i in range(1, 10))}


def encoded(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode("utf-8")


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def read_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_object)


def safe_relative(name: str) -> str:
    if not isinstance(name, str) or not name or "\\" in name:
        raise ValueError("expected a portable relative file name")
    p = PurePosixPath(name)
    if p.is_absolute() or any(x in {"", ".", ".."} for x in name.split("/")):
        raise ValueError("absolute, empty and traversing paths are not supported")
    for part in p.parts:
        if (part[-1] in " ." or any(ord(c) < 32 or c in '<>:"|?*' for c in part)
                or part.split(".")[0].casefold() in RESERVED):
            raise ValueError("name is not portable to Windows")
    return p.as_posix()


def no_links(path: Path) -> None:
    """Also reject Windows junctions/reparse points, including root ancestors."""
    for part in (path, *path.parents):
        if not os.path.lexists(part):
            continue
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError("symlinks and reparse points are not supported")


def excluded(component: str, name: str) -> bool:
    parts = PurePosixPath(name).parts
    if any(x in {".git", "__pycache__", "node_modules", "obj", ".nuget"} for x in parts):
        return True
    if Path(name).suffix.casefold() in BUILD_SUFFIXES or parts[-1] == "global.json":
        return True
    if component == "dotnet" and parts[0] in {"sdk", "packs", "sdk-manifests", "templates", "metadata"}:
        return True
    if component == "godot" and parts[:2] == ("GodotSharp", "Tools"):
        return True
    if component == "project" and parts[:2] == (".godot", "editor"):
        return True
    if component == "project" and parts[:2] == (".godot", "mono"):
        # Keep the already-built Debug output, not intermediate build caches.
        return not (name == BUILD or name.startswith(BUILD + "/")
                    or BUILD.startswith(name + "/"))
    return False


def inventory(component: str, source: Path) -> tuple[dict, list[str]]:
    no_links(source)
    if not source.is_dir():
        raise ValueError("missing input directory")
    files, omitted, folded = {}, [], set()
    for directory, dirs, names in os.walk(source, followlinks=False,
                                          onerror=lambda error: (_ for _ in ()).throw(error)):
        dirs.sort()
        names.sort()
        for name in [*dirs, *names]:
            path = Path(directory) / name
            rel = path.relative_to(source).as_posix()
            if excluded(component, rel):
                omitted.append(rel)
                if name in dirs:
                    dirs.remove(name)
                continue
            safe_relative(rel)
            no_links(path)
            key = rel.casefold()
            if key in folded:
                raise ValueError("case-colliding input paths")
            folded.add(key)
            info = path.lstat()
            if stat.S_ISDIR(info.st_mode):
                continue
            if not stat.S_ISREG(info.st_mode):
                raise ValueError("non-regular input file")
            # The fixed build's Sqlite namespace is not a database extension.
            # Only this exact runtime assembly is exempt; .sqlite backups and
            # similarly named files elsewhere remain forbidden and all bytes
            # still require the caller's digest-bound local-use review.
            forbidden = FORBIDDEN - {".sqlite"} if (
                component == "project" and rel == f"{BUILD}/Microsoft.Data.Sqlite.dll") else FORBIDDEN
            if (any(s.casefold() in forbidden for s in path.suffixes) or name.casefold().startswith(".env")
                    or name.casefold() in {"session.json", "endpoint.json"}):
                raise ValueError("private data, logs, archives or credentials in runtime inputs: " + component + "/" + rel)
            if (path.suffix.casefold() in {".erb", ".erh", ".csv"}
                    and not (component == "project" and rel.startswith("Next/fixture/"))):
                raise ValueError("only the repository's original ERB fixture is accepted: " + component + "/" + rel)
            files[rel] = {"bytes": info.st_size, "sha256": digest(path)}
    if not files:
        raise ValueError("empty runtime input")
    return dict(sorted(files.items())), sorted(omitted)


def tree_digest(files: dict) -> str:
    return hashlib.sha256(encoded(files)).hexdigest()


def require(files: dict, names: list[str], prefix: str, errors: list[dict]) -> None:
    for name in names:
        if name not in files or files[name]["bytes"] == 0:
            errors.append({"code": "missing-runtime", "item": prefix + "/" + name})


def pe_x64(path: Path) -> bool:
    """A structural architecture check, NOT an authenticity or execution test."""
    with path.open("rb") as stream:
        head = stream.read(64)
        if len(head) < 64 or head[:2] != b"MZ":
            return False
        offset = struct.unpack_from("<I", head, 60)[0]
        if offset < 64 or offset + 6 > path.stat().st_size:
            return False
        stream.seek(offset)
        return stream.read(6) == b"PE\0\0\x64\x86"


def check_project(source: Path, files: dict, errors: list[dict], build_notes: list[dict]) -> None:
    require(files, ["project.godot", ".next-overlay.json", "Next/NextWorkbench.tscn",
                    f"{BUILD}/{ASSEMBLY}.dll", f"{BUILD}/{ASSEMBLY}.deps.json",
                    f"{BUILD}/GodotSharp.dll", f"{BUILD}/GEmuera.Core.dll"], "project", errors)
    # Reuse the actual overlay and original fixture, including its BOM rule.
    expected = {}
    for path in sorted((ROOT / "integrations/gemuera").rglob("*")):
        if path.is_file():
            rel = path.relative_to(ROOT / "integrations/gemuera").as_posix()
            data = path.read_bytes()
            if rel.startswith("fixture/"):
                data = data.decode("utf-8-sig").replace("\r\n", "\n").encode("utf-8-sig")
            expected["Next/" + rel] = hashlib.sha256(data).hexdigest()
    expected["Next/fixture/resources/probe.png"] = hashlib.sha256(fixture_image()).hexdigest()
    observed_next = {name for name in files if name.startswith("Next/")}
    # Godot import generates UID/import sidecars next to the fixed original
    # source. Retain these required runtime inputs without accepting new scripts.
    generated = set()
    for name in observed_next - set(expected):
        if name.endswith(".cs.uid") and name[:-4] in expected:
            if re.fullmatch(r"uid://[a-z0-9]+\s*", (source / name).read_text(encoding="utf-8")):
                generated.add(name)
        elif name.endswith(".import") and name[:-7] in expected:
            original = name[:-7]
            importer = {".png": "texture", ".svg": "texture", ".csv": "csv_translation"}.get(
                PurePosixPath(original).suffix.casefold())
            metadata = (source / name).read_text(encoding="utf-8-sig")
            if (importer and re.search(r'^importer="' + importer + r'"$', metadata, re.M)
                    and re.search(r'^source_file="res://' + re.escape(original) + r'"$', metadata, re.M)):
                generated.add(name)
                # Fixed GAMEBASE has 986430 as its second CSV header. Godot's
                # CSV importer emits this adjacent translation; allow only the
                # observed output declared by that unchanged original's import.
                translated = "Next/fixture/CSV/GAMEBASE.986430.translation"
                if (original == "Next/fixture/CSV/GAMEBASE.CSV" and translated in observed_next
                        and '"res://' + translated + '"' in metadata):
                    generated.add(translated)
    missing = sorted(set(expected) - observed_next)
    unexpected = sorted(observed_next - generated - set(expected))
    changed = sorted(name for name, sha in expected.items()
                     if name in files and files[name]["sha256"] != sha)
    if missing or unexpected or changed:
        errors.append({"code": "overlay-mismatch", "item": "project/Next",
                       "detail": "Requires the unmodified fixed overlay and original sample.",
                       "missing": missing, "unexpected": unexpected, "changed": changed})
    marker = source / ".next-overlay.json"
    if marker.is_file():
        data = read_json(marker)
        if (not isinstance(data, dict) or data.get("upstream") != PIN
                or not isinstance(data.get("files"), dict) or not data["files"]):
            errors.append({"code": "upstream-mismatch", "item": "project/.next-overlay.json"})
        else:
            for name, sha in data["files"].items():
                safe_relative(name)
                if files.get(name, {}).get("sha256") != sha:
                    errors.append({"code": "managed-source-mismatch", "item": "project/" + name})
    # Require the existing project's referenced resources, never silently delete a
    # font/image reference or invent a fallback to obtain a green preflight.
    for name in files:
        if Path(name).suffix.casefold() not in {".godot", ".tscn", ".tres", ".import"}:
            continue
        text = (source / name).read_text(encoding="utf-8-sig")
        # Keep File imports retain their source, not a converted remap output.
        # Editor plugins are build-time configuration, not game autoloads. Keep
        # both kinds of bytes and report their missing references explicitly;
        # the same reference in a scene/autoload still blocks the runtime trial.
        split = re.split(r"(?m)^\[([^\]\r\n]+)\][ \t]*\r?$", text)
        sections = [("", split[0]), *zip(split[1::2], split[2::2])]
        kept = name.endswith(".import") and any(section == "remap" and
            re.search(r'^importer[ \t]*=[ \t]*"keep"[ \t]*$', body, re.M)
            for section, body in sections)
        if kept and name[:-len(".import")] not in files:
            errors.append({"code": "missing-resource", "item": "project/" + name[:-len(".import")],
                           "referenced_by": name})
        for section, body in sections:
            # .tscn external resources carry their path in the section header.
            for line in [section, *body.splitlines()]:
                for ref in re.findall(r'"(?:\*)?res://([^"]+)"', line):
                    safe_relative(ref)
                    if ref in files:
                        continue
                    note = {"item": "project/" + ref, "referenced_by": name}
                    if kept and section == "remap" and re.match(r"^path[ \t]*=", line):
                        build_notes.append({"code": "unused-keep-remap", **note})
                    elif (name == "project.godot" and section == "editor_plugins"
                          and ref.startswith("addons/") and ref.endswith("/plugin.cfg")):
                        build_notes.append({"code": "missing-editor-plugin", **note})
                    else:
                        errors.append({"code": "missing-resource", **note})
    deps = source / BUILD / (ASSEMBLY + ".deps.json")
    if deps.is_file():
        data = read_json(deps)
        targets = data.get("targets", {}) if isinstance(data, dict) else {}
        selected = data.get("runtimeTarget", {}).get("name") if isinstance(data, dict) else None
        target = targets.get(selected)
        if not isinstance(target, dict) or not target:
            errors.append({"code": "invalid-deps", "item": "project/" + BUILD})
            return
        for library in target.values():
            assets = list(library.get("runtime", {})) + list(library.get("native", {}))
            assets += [name for name, meta in library.get("runtimeTargets", {}).items()
                       if meta.get("rid") in {"win", "win-x64"}]
            for name in assets:
                safe_relative(name)
                if name.endswith("/_._"):
                    continue
                choices = (f"{BUILD}/{name}", f"{BUILD}/{PurePosixPath(name).name}")
                if not any(choice in files and files[choice]["bytes"] for choice in choices):
                    errors.append({"code": "missing-dependency", "item": "project/" + choices[0]})


def version(value: str) -> tuple[int, int, int]:
    if not re.fullmatch(r"\d+\.\d+\.\d+", value):
        raise ValueError("only stable three-part runtime versions are supported")
    return tuple(map(int, value.split(".")))


def check_runtime(sources: dict, inventories: dict, exe: str, errors: list[dict]) -> None:
    godot, dotnet = inventories.get("godot", {}), inventories.get("dotnet", {})
    require(godot, [exe, "GodotSharp/Api/Debug/GodotSharp.dll",
                    "GodotSharp/Api/Debug/GodotPlugins.dll"], "godot", errors)
    # The official Windows console executable is a wrapper, not the engine.
    if exe.endswith("_console.exe"):
        engine = exe[:-len("_console.exe")] + ".exe"
        require(godot, [engine], "godot", errors)
        if engine in godot and not pe_x64(sources["godot"] / engine):
            errors.append({"code": "not-windows-x64", "item": "godot/" + engine})
    require(dotnet, ["dotnet.exe"], "dotnet", errors)
    for component, name in (("godot", exe), ("dotnet", "dotnet.exe")):
        if name in inventories.get(component, {}) and not pe_x64(sources[component] / name):
            errors.append({"code": "not-windows-x64", "item": component + "/" + name})
    configs = [name for name in godot
               if name.startswith("GodotSharp/Api/Debug/") and name.endswith(".runtimeconfig.json")]
    if not configs:
        errors.append({"code": "missing-runtime-config", "item": "godot/GodotSharp/Api/Debug"})
    requirements = [("Microsoft.NETCore.App", (8, 0, 0), False)]
    for name in configs:
        data = read_json(sources["godot"] / name)
        options = data.get("runtimeOptions", {})
        frameworks = options.get("frameworks", [])
        if "framework" in options:
            frameworks = [*frameworks, options["framework"]]
        if not frameworks:
            errors.append({"code": "unsupported-runtime-config", "item": "godot/" + name})
        for framework in frameworks:
            requirements.append((framework["name"], version(framework["version"]),
                                 options.get("rollForward") == "Disable"
                                 or options.get("applyPatches") is False))
    for family, needed, exact in requirements:
        if family != "Microsoft.NETCore.App":
            errors.append({"code": "unsupported-framework", "item": family})
            continue
        candidates = []
        for name in dotnet:
            parts = PurePosixPath(name).parts
            if len(parts) == 4 and parts[:2] == ("shared", family) and parts[3] == "coreclr.dll":
                found = version(parts[2])
                if (found == needed if exact else found[:2] == needed[:2] and found >= needed):
                    candidates.append((found, parts[2]))
        if not candidates:
            errors.append({"code": "missing-framework", "item": family,
                           "minimum": ".".join(map(str, needed)), "exact": exact})
            continue
        chosen = max(candidates)[1]
        prefix = f"shared/{family}/{chosen}/"
        require(dotnet, [prefix + name for name in
                        ("coreclr.dll", "hostpolicy.dll", "System.Private.CoreLib.dll")], "dotnet", errors)
        if not pe_x64(sources["dotnet"] / (prefix + "coreclr.dll")):
            errors.append({"code": "not-windows-x64", "item": "dotnet/" + prefix + "coreclr.dll"})
    fxr = [name for name in dotnet if re.fullmatch(r"host/fxr/\d+\.\d+\.\d+/hostfxr\.dll", name)]
    if not fxr:
        errors.append({"code": "missing-hostfxr", "item": "dotnet/host/fxr"})
    for name in fxr:
        if not pe_x64(sources["dotnet"] / name):
            errors.append({"code": "not-windows-x64", "item": "dotnet/" + name})


def volume_allocation(parent: Path) -> tuple[str, int]:
    """Read the actual target volume and allocation unit; never guess on Windows."""
    if os.name != "nt":
        info = os.statvfs(parent)
        if info.f_frsize <= 0:
            raise ValueError("unknown filesystem allocation unit")
        return "device:" + str(parent.stat().st_dev), max(4096, info.f_frsize)
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    mount = kernel.GetVolumePathNameW
    mount.argtypes = (wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD)
    mount.restype = wintypes.BOOL
    space = kernel.GetDiskFreeSpaceW
    ptr = ctypes.POINTER(wintypes.DWORD)
    space.argtypes = (wintypes.LPCWSTR, ptr, ptr, ptr, ptr)
    space.restype = wintypes.BOOL
    name = ctypes.create_unicode_buffer(32768)
    if not mount(str(parent), name, len(name)):
        raise ctypes.WinError(ctypes.get_last_error())
    sectors, size, free, total = (wintypes.DWORD() for _ in range(4))
    if not space(name.value, ctypes.byref(sectors), ctypes.byref(size),
                 ctypes.byref(free), ctypes.byref(total)):
        raise ctypes.WinError(ctypes.get_last_error())
    unit = sectors.value * size.value
    if unit <= 0:
        raise ValueError("unknown filesystem allocation unit")
    return name.value, unit


def preflight(sources: dict[str, Path], target: Path, exe: str, review: Path | None = None,
              reserve: int = DEFAULT_RESERVE, distribution: bool = False) -> tuple[dict, dict]:
    target = Path(os.path.abspath(target))
    sources = {key: Path(os.path.abspath(value)) for key, value in sources.items()}
    errors, inventories, components = [], {}, {}
    report = {"scope": SCOPE, "baseline": BASELINE, "upstream": PIN, "target": str(target),
              "distribution_allowed": False, "runtime_execution": "not-run",
              "components": components, "errors": errors, "build_notes": [], "space_by_volume": [],
              "status": "blocked", "exit_code": 2}
    try:
        safe_relative(exe)
        if reserve < 0:
            raise ValueError("space reserve must not be negative")
        no_links(target)
        if distribution:
            errors.append({"code": "distribution-blocked", "detail": "This experiment cannot approve distribution."})
        if os.path.lexists(target):
            errors.append({"code": "target-exists", "detail": "Existing directories, even empty ones, are never reused."})
        if not target.parent.is_dir():
            errors.append({"code": "missing-target-parent"})
        for component in COMPONENTS:
            source = sources[component]
            if (target == source or target.is_relative_to(source) or source.is_relative_to(target)):
                errors.append({"code": "overlapping-paths", "item": component})
            try:
                files, omitted = inventory(component, source)
                inventories[component] = files
                components[component] = {"sha256": tree_digest(files), "files": len(files),
                                         "bytes": sum(v["bytes"] for v in files.values()),
                                         "excluded_build_only": omitted}
            except (OSError, ValueError) as error:
                errors.append({"code": "invalid-input", "item": component, "detail": str(error)})
        if "project" in inventories:
            check_project(sources["project"], inventories["project"], errors, report["build_notes"])
        check_runtime(sources, inventories, exe, errors)
        approval = read_json(review) if review is not None else {}
        if (not isinstance(approval, dict) or approval.get("scope") != SCOPE
                or approval.get("baseline") != BASELINE or approval.get("upstream") != PIN):
            errors.append({"code": "review-required", "detail": "A digest-bound local-use review is required."})
            approval = {}
        for component in COMPONENTS:
            item = approval.get("components", {}).get(component, {})
            if (not isinstance(item, dict) or item.get("decision") != "approved-local-use"
                    or item.get("sha256") != components.get(component, {}).get("sha256")
                    or not isinstance(item.get("evidence"), str) or not item["evidence"].strip()):
                errors.append({"code": "unapproved-component", "item": component})
        payload = {component + "/" + name: meta for component, files in inventories.items()
                   for name, meta in files.items()}
        launcher = Path(__file__).with_name(LAUNCHER).read_bytes()
        payload[LAUNCHER] = {"bytes": len(launcher), "sha256": hashlib.sha256(launcher).hexdigest()}
        ready = encoded({"scope": SCOPE, "baseline": BASELINE, "upstream": PIN,
                         "godot_exe": exe, "files": payload,
                         "note": "Copy integrity only; runtime and distribution are not certified."})
        if target.parent.is_dir():
            # One target volume only: inputs are existing read-only files.
            # There is no download, extraction, backup or parallel full-size copy.
            volume, unit = volume_allocation(target.parent)
            allocated = sum(((m["bytes"] + unit - 1) // unit) * unit for m in payload.values())
            dirs = {str(PurePosixPath(name).parent) for name in payload}
            dirs |= {str(p) for name in payload for p in PurePosixPath(name).parents}
            peak = allocated + ((len(ready) + unit - 1) // unit) * unit + (len(dirs) + 2) * unit
            free = shutil.disk_usage(target.parent).free
            report["space_by_volume"].append({"volume": volume, "copy_peak_estimate": peak,
                "reserve_bytes": reserve, "required_bytes": peak + reserve, "free_bytes": free,
                "allocation_estimate_unit": unit, "source_added_bytes": 0,
                "basis": "present selected files only; missing runtime items have unknown size",
                "excludes": "future gameplay save/cache growth; no SDK or download stage"})
            if free < peak + reserve:
                errors.append({"code": "insufficient-space"})
        report["review_template"] = {"scope": SCOPE, "baseline": BASELINE, "upstream": PIN,
            "components": {name: {"sha256": value["sha256"], "decision": "unknown", "evidence": ""}
                           for name, value in components.items()}}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        errors.append({"code": "invalid-input", "detail": str(error)})
        payload, ready, launcher = {}, b"", b""
    codes = {e["code"] for e in errors}
    report["exit_code"] = 3 if "target-exists" in codes else (
        2 if codes - {"insufficient-space"} else 4 if codes else 0)
    if not errors:
        report["status"] = "ready-for-local-copy"
    return report, {"sources": sources, "target": target, "inventories": inventories,
                    "payload": payload, "ready": ready, "launcher": launcher}


def stage(sources: dict[str, Path], target: Path, exe: str, review: Path | None = None,
          reserve: int = DEFAULT_RESERVE, distribution: bool = False, apply: bool = False) -> dict:
    report, plan = preflight(sources, target, exe, review, reserve, distribution)
    if report["exit_code"] or not apply:
        report["operation"] = "dry-run" if not apply else "refused"
        return report
    target = plan["target"]
    created = False
    try:
        # Exclusive creation, not rename-over-existing (which can replace an empty
        # directory on POSIX). No old installation or global setting is touched.
        no_links(target)
        target.mkdir()
        created = True
        (target / INCOMPLETE).write_text("Incomplete local PRO05 experiment. Do not launch.\n", encoding="utf-8")
        for component, files in plan["inventories"].items():
            for name, expected in files.items():
                source = plan["sources"][component] / name
                no_links(source)
                dest = target / component / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                no_links(dest)
                with source.open("rb") as src, dest.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
                if dest.stat().st_size != expected["bytes"] or digest(dest) != expected["sha256"]:
                    raise ValueError("input changed during copy")
        # Additions, deletions and changes since preview all invalidate approval.
        for component in COMPONENTS:
            current, _ = inventory(component, plan["sources"][component])
            if current != plan["inventories"][component]:
                raise ValueError("input inventory changed during copy")
        (target / LAUNCHER).write_bytes(plan["launcher"])
        (target / READY).write_bytes(plan["ready"])
        (target / INCOMPLETE).unlink()
        report.update(status="staged-local-only", operation="copy", exit_code=0,
                      launcher=str(target / LAUNCHER))
    except (OSError, ValueError) as error:
        # Intentionally leave this NEW partial directory inert. Automatic deletion
        # could erase something another process added; never clean unknown files.
        report["errors"].append({"code": "copy-failed", "detail": str(error)})
        report.update(status="incomplete" if created else "refused", operation="copy",
                      exit_code=3 if not created and isinstance(error, FileExistsError) else 5,
                      cleanup="Inspect and remove only the explicitly selected new target.")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in COMPONENTS:
        parser.add_argument("--" + name, type=Path, required=True, help="Caller-prepared trusted local " + name)
    parser.add_argument("--godot-exe", required=True, help="Relative Windows x64 Mono executable in --godot.")
    parser.add_argument("--target", type=Path, required=True, help="New directory; parent must already exist.")
    parser.add_argument("--review", type=Path, help="Private local-use review bound to the displayed component digests.")
    parser.add_argument("--reserve-mib", type=int, default=64)
    parser.add_argument("--apply", action="store_true", help="Explicitly create the new local experiment directory.")
    parser.add_argument("--distribution", action="store_true", help="Always refused: this is not a redistribution tool.")
    args = parser.parse_args(argv)
    result = stage({name: getattr(args, name) for name in COMPONENTS}, args.target,
                   args.godot_exe, args.review, args.reserve_mib * 1024 * 1024,
                   args.distribution, args.apply)
    print(encoded(result).decode("utf-8"), end="")
    return result["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
