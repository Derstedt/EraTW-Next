#!/usr/bin/env python3
"""Prepare a local-only native validation kit from trusted CI build inputs.

Never includes a game directory, downloaded fonts, credentials, saves or images.
Not a licensed game/runtime release: inspect upstream licensing before distribution.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import subprocess
import zipfile


def pack(output: Path, roots: dict[str, list[Path]]) -> dict:
    manifest = {}
    forbidden = {".ttf", ".otf", ".woff", ".woff2", ".ttc", ".sav"}
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
        for prefix, paths in roots.items():
            for path in paths:
                base = path.parent if path.is_file() else path
                files = [path] if path.is_file() else sorted(path.rglob("*"))
                for file in files:
                    if not file.is_file() or file.is_symlink():
                        continue
                    if file.suffix.lower() in forbidden:
                        continue
                    name = prefix.rstrip("/") + "/" + file.relative_to(base).as_posix()
                    if name in manifest:
                        raise ValueError("Duplicate kit member: " + name)
                    with file.open("rb") as source:
                        digest = hashlib.file_digest(source, "sha256").hexdigest()
                    archive.write(file, name)
                    manifest[name] = {"sha256": digest, "bytes": file.stat().st_size}
        archive.writestr("manifest.json", json.dumps(manifest, sort_keys=True))
    return manifest


def main():
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("upstream", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    a.output.mkdir(parents=True, exist_ok=True)
    upstream = a.upstream.resolve()
    # Reviewable source only: no vendored game, assets, binary font or .git data.
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=upstream).decode().split("\0")
    source = a.output / "native-source.zip"
    allowed = {".cs", ".csproj", ".props", ".targets", ".gd", ".tscn", ".godot",
               ".gdshader", ".cfg", ".toml", ".json", ".xml", ".md"}
    with zipfile.ZipFile(source, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in tracked:
            if not name:
                continue
            rel = Path(name)
            if rel.parts[0] in {".git", ".claude", ".codegraph", "Fixtures", "tests"}:
                continue
            if rel.suffix.lower() in allowed or rel.name.lower().startswith(("license", "copying")):
                file = upstream / name
                if file.is_file():
                    archive.write(file, name)
        for file in sorted((upstream / "Next").rglob("*")):
            if file.is_file() and file.suffix.lower() in allowed | {".erb", ".csv"}:
                archive.write(file, file.relative_to(upstream))
        archive.writestr("native-kit-origin.json", json.dumps({
            "upstream": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=upstream, text=True).strip(),
            "overlayCommit": os.environ.get("GITHUB_SHA"),
            "scope": "source review and local private-game validation; excludes fonts and game assets"}))
    dotnet = Path(os.environ["DOTNET_ROOT"])
    sdk = subprocess.check_output(["dotnet", "--version"], cwd=upstream, text=True).strip()
    sdkmajor = sdk.split(".")[0] + "."
    roots = {"dotnet": [dotnet / "dotnet"], "dotnet/host": [dotnet / "host"],
             "dotnet/sdk/" + sdk: [dotnet / "sdk" / sdk]}
    for kind in ("shared", "packs"):
        for family in (dotnet / kind).iterdir():
            for version in family.iterdir():
                if version.name.startswith(("8.", sdkmajor)):
                    roots[f"dotnet/{kind}/{family.name}/{version.name}"] = [version]
    roots["nuget"] = [Path.home() / ".nuget/packages"]
    roots["godot"] = [Path(os.environ["GODOT_BIN"]).parent]
    roots["compiled"] = [upstream / ".godot/mono/temp/bin/Debug"]
    manifest = pack(a.output / "native-toolchain.zip", roots)
    print(json.dumps({"members": len(manifest), "bytes": sum(x["bytes"] for x in manifest.values()),
                      "sdk": sdk, "source": str(source), "fontsIncluded": False}))


if __name__ == "__main__":
    main()
