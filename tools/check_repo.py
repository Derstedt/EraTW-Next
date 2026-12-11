#!/usr/bin/env python3
"""Offline bootstrap checks, not a game/ERB compatibility validator.

Checks UTF-8 Markdown/JSON, simple local Markdown link paths (not anchors),
the subset of skill metadata used here, and accidental large/binary uploads.
No network, dependency installation or execution of game files.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

IGNORED = {".git", ".local", ".godot", "__pycache__", ".venv", "node_modules", "bin", "obj", "target"}
BLOCKED = {".exe", ".dll", ".7z", ".zip", ".rar", ".sav", ".pck", ".apk", ".aab"}
MAX_BYTES = 10 * 1024 * 1024
LINK = re.compile(r"!?\[[^\]\n]*\]\(([^)\s]+)(?:\s+[^)]*)?\)")
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")


def paths_in(root: Path) -> list[Path]:
    """Use tracked + nonignored untracked paths; ZIP downloads need no Git."""
    try:
        top = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--show-toplevel"],
            capture_output=True, check=True, timeout=10,
        ).stdout.decode().strip()
        if Path(top).resolve() != root.resolve():
            raise ValueError("not the repository root")
        data = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            capture_output=True, check=True, timeout=10,
        ).stdout
        return sorted({root / n.decode("utf-8") for n in data.split(b"\0") if n})
    except (OSError, ValueError, UnicodeError, subprocess.SubprocessError):
        return sorted(p for p in root.rglob("*")
                      if p.is_file() and not any(x in IGNORED for x in p.relative_to(root).parts))


def skill_errors(path: Path, text: str) -> list[str]:
    """Validate this repo's simple scalar frontmatter, not arbitrary YAML."""
    parts = text.split("---", 2)
    if len(parts) != 3 or parts[0].strip():
        return ["missing skill frontmatter"]
    fields = {}
    for line in parts[1].splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            fields[key.strip()] = value.strip().strip("'\"")
    name, description = fields.get("name", ""), fields.get("description", "")
    errors = []
    if not NAME.fullmatch(name) or len(name) > 64 or name != path.parent.name:
        errors.append("skill name must match its folder and use lowercase hyphenated words")
    if not description or len(description) > 1024:
        errors.append("skill description must contain 1..1024 characters")
    return errors


def local_link_errors(path: Path, text: str, root: Path) -> list[str]:
    errors = []
    # Links in fenced examples are not documentation navigation.
    text = re.sub(r"(?ms)^```.*?^```[^\n]*$", "", text)
    for target in LINK.findall(text):
        parsed = urlsplit(target.strip("<>"))
        if parsed.scheme or parsed.netloc or not parsed.path:
            continue
        dest = (root / unquote(parsed.path.lstrip("/")) if parsed.path.startswith("/")
                else path.parent / unquote(parsed.path)).resolve()
        if not dest.is_relative_to(root.resolve()):
            errors.append(f"link escapes repository: {target}")
        elif not dest.exists():
            errors.append(f"missing local link: {target}")
    return errors


def check(root: Path) -> tuple[list[str], int]:
    errors = []
    paths = paths_in(root)
    for path in paths:
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            errors.append(f"{relative}: symlinks require explicit review; not supported by bootstrap checker")
            continue
        if not path.is_file():
            errors.append(f"{relative}: tracked file missing")
            continue
        if path.suffix.lower() in BLOCKED or path.stat().st_size > MAX_BYTES:
            errors.append(f"{relative}: archive, executable, save or oversized file must not be committed")
            continue
        if path.name == ".env" or (path.name.startswith(".env.") and path.name != ".env.example"):
            errors.append(f"{relative}: local environment file must not be committed")
        if path.suffix.lower() not in {".md", ".json"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
            if path.suffix.lower() == ".json":
                json.loads(text)
            else:
                errors.extend(f"{relative}: {e}" for e in local_link_errors(path, text, root))
                if path.name == "SKILL.md":
                    errors.extend(f"{relative}: {e}" for e in skill_errors(path, text))
        except (UnicodeError, json.JSONDecodeError) as exc:
            errors.append(f"{relative}: {exc}")
    return errors, len(paths)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    root = args.root.resolve()
    if not root.is_dir():
        parser.error("root must be a directory")
    try:
        errors, count = check(root)
    except OSError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    for error in errors:
        print(f"ERROR: {error}", file=sys.stderr)
    if errors:
        return 1
    print(f"PASS: bootstrap checks ({count} files); no game compatibility claim.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
