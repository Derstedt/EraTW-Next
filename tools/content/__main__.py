"""Build a local ERA catalog, make a JSON tool call, or serve MCP over stdio."""
from __future__ import annotations
import argparse
import json
import sqlite3
import zipfile
import sys
from pathlib import Path
from tools.authoring.document import AuthoringError
from .catalog import build, Catalog
from .agent import ContentTools, StdioServer
from .audit import audit

def main():
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("build")
    create.add_argument("--source", required=True, type=Path)
    create.add_argument("--database", required=True, type=Path)
    create.add_argument("--encodings", type=Path, help="JSON path-to-codec overrides; no silent charset guesses")
    for name in ("call", "mcp", "audit"):
        p = sub.add_parser(name)
        p.add_argument("--database", required=True, type=Path)
        p.add_argument("--source", type=Path, help="Relocated source with the same bytes")
        if name in ("call", "mcp"):
            p.add_argument("--native-endpoint", type=Path, help="Explicit local player endpoint; no cloud calls")
            p.add_argument("--allow-native-input", action="store_true",
                           help="Expose mutation tools in addition to live read-only observation")
        if name == "audit":
            p.add_argument("--decode-images", action="store_true")
            p.add_argument("--private-report", type=Path, help="Contains private filenames; never commit or upload")
    args = parser.parse_args()
    catalog = None
    try:
        if args.command == "build":
            codecs = json.loads(args.encodings.read_text("utf-8")) if args.encodings else {}
            if not isinstance(codecs, dict) or not all(
                    isinstance(k, str) and isinstance(v, str) for k, v in codecs.items()):
                raise AuthoringError("encoding", "Expected path-to-codec object.")
            result = build(args.source, args.database, codecs)
        else:
            catalog = Catalog(args.database, args.source)
            native = None
            if getattr(args, "allow_native_input", False) and not getattr(args, "native_endpoint", None):
                raise AuthoringError("request", "--allow-native-input requires --native-endpoint.")
            if getattr(args, "native_endpoint", None):
                from tools.native_client import NativeClient
                native = NativeClient(args.native_endpoint)
            tools = ContentTools(catalog, native, allow_native_input=getattr(args, "allow_native_input", False))
            if args.command == "mcp":
                StdioServer(tools).serve(sys.stdin, sys.stdout)
                return 0
            if args.command == "audit":
                result, private = audit(catalog, decode_images=args.decode_images)
                if args.private_report:
                    with args.private_report.open("x", encoding="utf-8") as stream:
                        json.dump(private, stream, ensure_ascii=False, indent=2)
            else:
                request = json.load(sys.stdin)
                result = tools.call(request["name"], request.get("arguments", {}))
        print(json.dumps({"ok": True, "result": result}, ensure_ascii=False))
        return 0
    except (AuthoringError, OSError, ValueError, KeyError, TypeError, sqlite3.Error, zipfile.BadZipFile) as error:
        channel = sys.stderr if args.command == "mcp" else sys.stdout
        print(json.dumps({"ok": False, "error": {"code": getattr(error, "code", "io"),
                                               "message": str(error)}}, ensure_ascii=False), file=channel)
        return 2
    finally:
        if catalog is not None:
            catalog.close()

if __name__ == "__main__":
    raise SystemExit(main())
