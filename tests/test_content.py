"""Original neutral fixtures; no game dialogue, artwork or private bundles."""
import hashlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from contextlib import closing
from unittest.mock import patch

from tools.authoring.document import AuthoringError
from tools.content.source import Bundle
from tools.content.catalog import build, Catalog
from tools.content.agent import ContentTools, StdioServer
from tools.content.audit import audit


class ContentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.game = self.root / "game"
        self.game.mkdir()
        self.files = {
            "CSV/Chara/Chara1.csv": "番号,1\n名前,旅人\n呼び名,旅人\n",
            "CSV/Train.csv": "300,会話\n;301,未使用\n",
            "ERB/口上/【1】A/HELLO.ERB":
                "@M_KOJO_MESSAGE_COM_K1_300\nPRINTL 早上好🙂\n"
                "IF FLAG:0\nPRINTL 风起了。\nENDIF\n"
                "@M_KOJO_MESSAGE_COM_K1_300\nPRINTL 再见\n",
            "ERB/口上/【1】B/HELLO.ERB": "@M_KOJO_OTHER_MESSAGE_COM_K1_300\nPRINTL 你好\n",
            "ERB/MOVEMENTS/物件関連/00村/MAP_00.ERB":
                "@MAP_CAN_MOVE_0(ARG)\nIF FLAG:0\nRETURNF 0\nENDIF\nRETURNF 1\n",
            "ERB/コマンド関連/COMF300.ERB": "@COMF300\nCALL DYNAMIC_RULE\n",
            "resources/list.csv":
                "旅人,portrait.png,0,0,20,20\n"
                "旅人別,portrait.png,0,0,10,10\n"
                "风,ANIME,20,20\n风,portrait.png,0,0,10,10,0,0,100\n"
                "风,portrait.png,10,0,10,10,0,0,100\n"
                "空,missing.png,0,0,10,10\n"
                "大小写,Portrait.png,0,0,10,10\n",
            "resources/variant.csv": "旅人,other.png,0,0,20,20\n",
            "resources/old.xml": '<sprites><i name="旧图" src="old.png" param="0,0,10,10"/></sprites>',
            "history/ERB/OLD.ERB": "@M_KOJO_OLD\n",
        }
        for p, text in self.files.items():
            target = self.game / p
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(text.encode("utf-8"))
        # Bytes are deliberately not images; only the decode-specific test requests decoding.
        (self.game / "resources/portrait.png").write_bytes(b"not-an-image")
        (self.game / "resources/other.png").write_bytes(b"not-an-image")
        self.db = self.root / "index.sqlite"
        self.result = build(self.game, self.db)
        self.catalog = Catalog(self.db)
        self.tools = ContentTools(self.catalog)

    def tearDown(self):
        self.catalog.close()
        self.tmp.cleanup()

    def test_zip_and_directory_have_same_content_identity(self):
        archive = self.root / "game.zip"
        with zipfile.ZipFile(archive, "w") as z:
            for p in self.game.rglob("*"):
                if p.is_file():
                    z.write(p, "bundle/" + p.relative_to(self.game).as_posix())
        result = build(archive, self.root / "zip.sqlite")
        self.assertEqual(self.result["fingerprint"], result["fingerprint"])
        self.assertEqual(self.result["counts"], result["counts"])

    def test_historical_patches_are_not_active_definitions(self):
        self.assertFalse(self.catalog.search(kind="kojo", query="M_KOJO_OLD")["items"])
        self.assertEqual(self.result["counts"]["kojo"], 3)

    def test_variants_and_duplicate_functions_are_not_overwritten(self):
        rows = self.catalog.search(kind="kojo", character="1", event="300")["items"]
        self.assertEqual(3, len(rows))
        self.assertEqual(2, len({r["path"] for r in rows}))
        self.assertEqual({0, 1}, {r["data"]["occurrence"] for r in rows})

    def test_native_locator_preserves_definition_and_original_byte_identity(self):
        rows = self.catalog.search(kind="kojo", character="1", event="300")["items"]
        first, second = [r for r in rows if r["path"].endswith("A/HELLO.ERB")]
        for row in (first, second):
            result = self.tools.call("locate_native_source", {
                "path": row["path"], "revision": row["revision"].upper(),
                "function": row["name"], "definition_line": row["line"], "line": row["line"]+1})
            data = (self.game/row["path"]).read_bytes()
            self.assertEqual(data[result["start"]:result["end"]].decode("utf-8"),
                             self.files[row["path"]].splitlines(keepends=True)[row["line"]])
            self.assertEqual(result["occurrence"], row["data"]["occurrence"])
            self.assertEqual(result["id"], row["id"])
        for kind, name in (("map", "MAP_CAN_MOVE_0"), ("interaction", "COMF300")):
            row = self.catalog.search(kind=kind, query=name)["items"][0]
            joined = self.catalog.locate_native(path=row["path"], revision=row["revision"],
                function=row["name"], definition_line=row["line"], line=row["line"]+1)
            self.assertEqual(joined["id"], row["id"])
        with self.assertRaises(AuthoringError):
            self.catalog.locate_native(path=first["path"], revision=first["revision"],
                function=first["name"], definition_line=first["line"], line=second["line"]+1)
        with self.assertRaises(AuthoringError):
            self.catalog.locate_native(path=first["path"], revision=first["revision"],
                function="M_KOJO_OTHER_MESSAGE_COM_K1_300", definition_line=first["line"], line=2)
        source = self.game/first["path"]
        source.write_bytes(source.read_bytes().replace(b"\n", b"\r\n"))
        with self.assertRaises(AuthoringError):
            self.catalog.locate_native(path=first["path"], revision=first["revision"],
                function=first["name"], definition_line=first["line"], line=2)

    def test_native_locator_preserves_current_source_identity(self):
        row = self.catalog.search(kind="kojo", character="1", event="300")["items"][0]
        path, revision, function = row["path"], row["revision"], row["name"]
        line = row["line"]
        source = self.game / path
        original = source.read_bytes()
        expect = self.files[path].splitlines(keepends=True)[line]
        located = self.catalog.locate_native(path=path, revision=revision.upper(), function=function,
                                             definition_line=line, line=line + 1)
        self.assertEqual(original[located["start"]:located["end"]].decode("utf-8"), expect)
        self.assertEqual(located["offset_unit"], "byte")
        source.write_bytes(b"; moved definition by one line\n" + original)
        with self.assertRaises(AuthoringError) as old:
            self.catalog.locate_native(path=path, revision=revision, function=function,
                                       definition_line=line, line=line + 1)
        self.assertEqual(old.exception.code, "conflict")
        moved_index = self.root / "moved.sqlite"
        build(self.game, moved_index)
        with closing(Catalog(moved_index)) as current:
            changed = current.document(path, hashlib.sha256(source.read_bytes()).hexdigest())
            with self.assertRaises(AuthoringError) as stale_line:
                current.locate_native(path=path, revision=changed.revision, function=function,
                                      definition_line=line, line=line + 1)
            self.assertEqual(stale_line.exception.code, "ambiguous")
            moved = current.locate_native(path=path, revision=changed.revision, function=function,
                                          definition_line=line + 1, line=line + 2)
            self.assertEqual(changed.data[moved["start"]:moved["end"]].decode("utf-8"), expect)

    def test_keyset_pagination_is_complete(self):
        all_rows = self.catalog.search(limit=500)["items"]
        rows, cursor = [], 0
        while True:
            page = self.catalog.search(limit=2, after=cursor)
            rows.extend(page["items"])
            if page["next_after"] is None:
                break
            cursor = page["next_after"]
        self.assertEqual([r["id"] for r in all_rows], [r["id"] for r in rows])

    def test_utf8_pages_reconstruct_original_exactly(self):
        row = self.catalog.search(kind="kojo")["items"][0]
        chunks, cursor = [], None
        while True:
            page = self.catalog.read(id=row["id"], revision=row["revision"], start=cursor, byte_limit=4)
            chunks.append(page["text"].encode(page["encoding"]))
            if page["next_start"] is None:
                break
            cursor = page["next_start"]
        expected = (self.game / row["path"]).read_bytes()[row["start"]:row["end"]]
        self.assertEqual(expected, b"".join(chunks))

    def test_utf16_and_cp932_explicit_decoding(self):
        p = self.game / "ERB/old.erb"
        p.write_bytes("@HELLO\nPRINTL 朝\n".encode("cp932"))
        q = self.game / "ERB/wide.erb"
        q.write_bytes(b"\xff\xfe" + "@WIDE\nPRINTL 早🙂\n".encode("utf-16-le"))
        result = build(self.game, self.root / "encoded.sqlite", {"ERB/old.erb": "cp932"})
        self.assertEqual(0, result["read_errors"])
        c = Catalog(self.root / "encoded.sqlite")
        try:
            for name in ("HELLO", "WIDE"):
                row = next(r for r in c.search(kind="function", query=name)["items"] if r["name"] == name)
                page = c.read(id=row["id"], revision=row["revision"])
                self.assertIn("PRINTL", page["text"])
        finally:
            c.close()

    def test_source_change_rejects_stale_index_and_proposal(self):
        row = self.catalog.search(kind="kojo")["items"][0]
        (self.game / row["path"]).write_bytes(b"@CHANGED\n")
        with self.assertRaises(AuthoringError):
            self.catalog.read(id=row["id"], revision=row["revision"])
        with self.assertRaises(AuthoringError):
            self.tools.call("propose_patch", {"path": row["path"], "revision": row["revision"], "edits": []})

    def test_bad_byte_cursor_is_not_silently_shifted(self):
        row = self.catalog.search(kind="kojo")["items"][0]
        raw = (self.game / row["path"]).read_bytes()
        cursor = raw.index("早".encode()) + 1
        with self.assertRaises(AuthoringError):
            self.catalog.read(id=row["id"], revision=row["revision"], start=cursor)

    def test_resource_resolution_exact_name_and_all_definitions(self):
        page = self.catalog.resources(name="旅人")
        self.assertEqual(2, len(page["items"]))
        self.assertTrue(all(r["name"] == "旅人" for r in page["items"]))
        self.assertEqual("case_mismatch", self.catalog.resources(name="大小写")["items"][0]["resolution"]["status"])
        self.assertEqual("missing", self.catalog.resources(name="空")["items"][0]["resolution"]["status"])

    def test_all_animation_frames_and_offsets_preserved(self):
        rows = self.catalog.resources(name="风")["items"]
        self.assertEqual(["animation", "frame", "frame"], [r["data"]["role"] for r in rows])
        self.assertEqual("100", rows[1]["data"]["parameters"][-1])
        self.assertEqual("10", rows[2]["data"]["parameters"][0])

    def test_map_context_does_not_claim_dynamic_legality(self):
        data = self.tools.call("build_context", {"character": "1", "event": "300", "map_id": "0", "limit": 1})
        self.assertTrue(data["kojo"]["next_after"])
        self.assertEqual("MAP_CAN_MOVE_0", data["map"]["items"][0]["name"])
        self.assertIn("native VM", data["live_state"])

    def test_proposal_reuses_author_validation_and_never_writes(self):
        row = self.catalog.search(kind="kojo")["items"][0]
        raw = (self.game / row["path"]).read_bytes()
        start = raw.index("早上好".encode())
        result = self.tools.call("propose_patch", {"path": row["path"], "revision": row["revision"],
            "edits": [{"start": start, "end": start + len("早上好".encode()),
                       "expected": "早上好", "replacement": "早安"}]})
        self.assertTrue(result["changed"])
        self.assertFalse(result["writes"])
        self.assertEqual(raw, (self.game / row["path"]).read_bytes())

    def test_unknown_encoding_stays_visible(self):
        (self.game / "ERB/bad.erb").write_bytes(b"\x80\x81")
        result = build(self.game, self.root / "bad.sqlite")
        self.assertEqual(1, result["read_errors"])
        c = Catalog(self.root / "bad.sqlite")
        try:
            self.assertEqual("ERB/bad.erb", c.diagnostics()["items"][0]["path"])
        finally:
            c.close()

    def test_malformed_xml_retains_document_without_partial_resource_rows(self):
        (self.game / "resources/invalid.xml").write_text(
            '<sprites><i name="partial" src="x.png"/><unexpected/></sprites>', encoding="utf-8")
        build(self.game, self.root / "xml.sqlite")
        c = Catalog(self.root / "xml.sqlite")
        try:
            self.assertFalse(c.resources(name="partial")["items"])
            self.assertTrue(c.search(kind="document", query="invalid.xml")["items"])
            self.assertTrue(c.diagnostics()["items"])
        finally:
            c.close()

    def test_invalid_root_and_traversal_rejected(self):
        for member in ("../evil", "/evil", "x\\evil"):
            archive = self.root / "unsafe.zip"
            with zipfile.ZipFile(archive, "w") as z:
                # ZipInfo's constructor normalizes backslashes on Windows.
                # Set the actual directory name after construction so this is
                # truly an unsafe ZIP on every host.
                info = zipfile.ZipInfo("unsafe")
                info.filename = member
                z.writestr(info, "data")
                z.writestr("ERB/a.erb", "@A")
                z.writestr("CSV/Train.csv", "300,Talk")
            with self.assertRaises(AuthoringError):
                Bundle(archive)
        with self.assertRaises(FileNotFoundError):
            Bundle(self.root / "missing")

    def test_index_not_published_when_source_read_fails(self):
        out = self.root / "failed.sqlite"
        with patch.object(Bundle, "read", side_effect=OSError("read failed")):
            with self.assertRaises(OSError):
                build(self.game, out)
        self.assertFalse(out.exists())

    def test_existing_index_and_game_directory_not_overwritten(self):
        original = self.db.read_bytes()
        with self.assertRaises(AuthoringError):
            build(self.game, self.db)
        self.assertEqual(original, self.db.read_bytes())
        with self.assertRaises(AuthoringError):
            build(self.game, self.game / "out.sqlite")

    def test_tool_schema_rejects_wrong_types_and_unknown_fields(self):
        for args in [{"limit": True}, {"after": -1}, {"limit": 0}, {"extra": "field"}]:
            with self.assertRaises(AuthoringError):
                self.tools.call("search_content", args)

    def test_readonly_audit_reports_missing_without_silent_fallback(self):
        result, detail = audit(self.catalog)
        self.assertEqual(2, result["raster_decoding"]["not-run"])
        self.assertTrue(result["resource_resolution"]["csv:missing"])
        self.assertTrue(detail["resources"])
        self.assertEqual("not-run", result["runtime_execution"])

    def test_mcp_lifecycle_errors_and_unknown_method(self):
        server = StdioServer(self.tools)
        def call(method, params=None):
            return server.handle({"jsonrpc":"2.0","id":1,"method":method,"params":params or {}})
        self.assertIn("error", call("tools/list"))
        self.assertIn("error", call("initialize"))
        self.assertIn("result", call("initialize", {"protocolVersion":"2025-06-18",
                                                  "clientInfo":{"name":"test","version":"1"},"capabilities":{}}))
        self.assertIsNone(server.handle({"jsonrpc":"2.0","method":"notifications/initialized"}))
        self.assertEqual(9, len(call("tools/list")["result"]["tools"]))
        self.assertEqual(-32601, call("not-a-method")["error"]["code"])
        self.assertTrue(call("tools/call", {"name":"read_source","arguments":{}})["result"]["isError"])

    def test_mcp_real_subprocess_roundtrip_and_stdout_is_only_json(self):
        messages = [
            {"jsonrpc":"2.0","id":1,"method":"initialize","params":{
                "protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"test","version":"1"}}},
            {"jsonrpc":"2.0","method":"notifications/initialized"},
            {"jsonrpc":"2.0","id":2,"method":"tools/list"},
            {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"search_content","arguments":{
                "kind":"kojo","character":"1","event":"300"}}},
        ]
        proc = subprocess.run([sys.executable,"-m","tools.content","mcp","--database",str(self.db)],
                              input="\n".join(json.dumps(m) for m in messages)+"\n", text=True,
                              encoding="utf-8", capture_output=True, timeout=20)
        self.assertEqual(0, proc.returncode, proc.stderr)
        responses = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual([1,2,3], [r["id"] for r in responses])
        self.assertEqual(3, len(responses[-1]["result"]["structuredContent"]["items"]))

    def test_bad_json_does_not_end_stdio_session(self):
        server = StdioServer(self.tools)
        writer = io.StringIO()
        server.serve(io.StringIO('not json\n{"jsonrpc":"2.0","id":9,"method":"ping"}\n'), writer)
        rows = [json.loads(s) for s in writer.getvalue().splitlines()]
        self.assertEqual(-32700, rows[0]["error"]["code"])
        self.assertEqual(9, rows[1]["id"])


    def test_simple_keyset_query_does_not_sort_the_whole_catalog(self):
        plan = self.catalog.db.execute(
            "EXPLAIN QUERY PLAN SELECT id FROM entries WHERE kind=? AND id>? ORDER BY id LIMIT ?",
            ("kojo", 0, 20)).fetchall()
        self.assertFalse(any("TEMP B-TREE" in r[3] for r in plan))

    def test_binary_pages_reconstruct_real_original_bytes(self):
        import base64
        path = "resources/portrait.png"
        raw = bytes(range(256)) * 30
        (self.game / path).write_bytes(raw)
        build(self.game, self.root / "blob.sqlite")
        c = Catalog(self.root / "blob.sqlite")
        try:
            rev = hashlib.sha256(raw).hexdigest()
            output, start = [], 0
            while True:
                page = ContentTools(c).call("read_blob", {"path": path, "revision": rev,
                                                         "start": start, "byte_limit": 401})
                output.append(base64.b64decode(page["data"]))
                start = page["next_start"]
                if start is None:
                    break
            self.assertEqual(raw, b"".join(output))
            (self.game / path).write_bytes(raw + b"x")
            with self.assertRaises(AuthoringError):
                c.blob(path=path, revision=rev)
        finally:
            c.close()

    def test_undecoded_source_is_readable_as_bytes(self):
        import base64
        path = "ERB/license.txt"
        raw = b"\x80\x81\x82"
        (self.game / path).write_bytes(raw)
        build(self.game, self.root / "raw.sqlite")
        c = Catalog(self.root / "raw.sqlite")
        try:
            result = c.blob(path=path, revision=hashlib.sha256(raw).hexdigest())
            self.assertEqual(raw, base64.b64decode(result["data"]))
        finally:
            c.close()

    def test_csv_character_identity_not_guessed_from_filename(self):
        path = self.game / "CSV/Chara/Chara999.csv"
        path.write_text("番号,17\n名前,旅人\n", encoding="utf-8")
        build(self.game, self.root / "chara.sqlite")
        c = Catalog(self.root / "chara.sqlite")
        try:
            self.assertEqual(2, len(c.search(kind="character", character="17")["items"]))
            self.assertFalse(c.search(kind="character", character="999")["items"])
        finally:
            c.close()

    def test_optional_resource_candidates_preserved_without_activation(self):
        path = self.game / "resources/options.csv"
        path.write_text(";普通注释\n;备选,portrait.png,0,0,10,10\n", encoding="utf-8")
        build(self.game, self.root / "optional.sqlite")
        c = Catalog(self.root / "optional.sqlite")
        try:
            row = c.resources(name="备选")["items"][0]
            self.assertEqual("resource_candidate", row["kind"])
            self.assertEqual("commented-runtime-specific", row["data"]["activation"])
        finally:
            c.close()

    def test_stale_resource_descriptor_rejected(self):
        (self.game / "resources/list.csv").write_text("replacement,x.png\n", encoding="utf-8")
        with self.assertRaises(AuthoringError):
            self.catalog.resources(name="旅人")

    def test_lowercase_zip_root_is_supported(self):
        archive = self.root / "lower.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("game/erb/a.erb", "@A\n")
            z.writestr("game/csv/train.csv", "300,Talk\n")
        with Bundle(archive) as bundle:
            self.assertIn("erb/a.erb", bundle.names)

    def test_ambiguous_case_not_selected(self):
        # ZIP names are case sensitive even when the host filesystem is not.
        archive = self.root / "ambiguous.zip"
        with zipfile.ZipFile(archive, "w") as z:
            for file in sorted(self.game.rglob("*")):
                if file.is_file():
                    z.write(file, file.relative_to(self.game).as_posix())
            z.writestr("resources/portrait.PNG", b"other")
        with zipfile.ZipFile(archive) as z:
            self.assertIn("resources/portrait.png", z.namelist())
            self.assertIn("resources/portrait.PNG", z.namelist())
        build(archive, self.root / "case.sqlite")
        c = Catalog(self.root / "case.sqlite")
        try:
            row = c.resources(name="大小写")["items"][0]
            self.assertEqual("case_ambiguous", row["resolution"]["status"])
            self.assertIsNone(row["file_snapshot"])
        finally:
            c.close()

    def test_path_normalization_does_not_resolve_absolute_source(self):
        from tools.content.readers import resource_path
        self.assertEqual("resources/img.png", resource_path("resources/a", "..\\img.png"))
        for value in ("C:\\art.png", "/outside.png", "\\\\server\\share.png", "../../outside.png"):
            resolution = self.catalog.bundle.resolve(resource_path("resources", value))
            self.assertEqual("unsafe_path", resolution["status"])

    def test_resource_case_fallback_keeps_physical_revision(self):
        row = self.catalog.resources(name="大小写")["items"][0]
        self.assertEqual("resources/portrait.png", row["file_snapshot"]["path"])
        self.assertEqual(hashlib.sha256(b"not-an-image").hexdigest(), row["file_snapshot"]["revision"])

    def test_archive_changed_during_build_is_not_published(self):
        archive = self.root / "changing.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("ERB/a.erb", "@A\n")
            z.writestr("CSV/train.csv", "300,Talk\n")
        from tools.content import catalog
        original = catalog.source_hash
        def change(path):
            value = original(path)
            with path.open("ab") as f:
                f.write(b"x")
            return value
        out = self.root / "changing.sqlite"
        with patch.object(catalog, "source_hash", change), self.assertRaises(AuthoringError):
            build(archive, out)
        self.assertFalse(out.exists())

    def test_csv_and_xml_unknown_resource_paths_remain_diagnosable(self):
        path = self.game / "resources/unsafe.csv"
        path.write_text("bad,C:\\outside.png,0,0,10,10\n", encoding="utf-8")
        build(self.game, self.root / "unsafe.sqlite")
        c = Catalog(self.root / "unsafe.sqlite")
        try:
            self.assertEqual("unsafe_path", c.resources(name="bad")["items"][0]["resolution"]["status"])
        finally:
            c.close()


    def test_localization_is_included_in_active_inventory(self):
        (self.game / "lang").mkdir()
        (self.game / "lang/ui.csv").write_text("welcome,欢迎\n", encoding="utf-8")
        build(self.game, self.root / "lang.sqlite")
        c = Catalog(self.root / "lang.sqlite")
        try:
            self.assertEqual(1, len(c.search(kind="document", query="lang/ui.csv")["items"]))
        finally:
            c.close()

    def test_optional_comment_does_not_hide_next_animation_frame(self):
        path = self.game / "resources/animation.csv"
        path.write_text("动画,ANIME,20,20\n;备用,x.png,0,0,20,20\n"
                        "动画,portrait.png,0,0,10,10,0,0,100\n", encoding="utf-8")
        build(self.game, self.root / "animation.sqlite")
        c = Catalog(self.root / "animation.sqlite")
        try:
            rows = c.resources(name="动画")["items"]
            self.assertEqual(["animation", "frame"], [r["data"]["role"] for r in rows])
        finally:
            c.close()

    def test_xml_animation_preserves_size_frames_offsets_and_timing(self):
        (self.game / "resources/frames.xml").write_text(
            '<sprites><a name="雨" width="20" height="30">'
            '<f src="portrait.png" param="0,0,10,10,2,3,100"/>'
            '<f src="portrait.png" param="10,0,10,10,4,5,200"/>'
            '</a></sprites>', encoding="utf-8")
        build(self.game, self.root / "frames.sqlite")
        c = Catalog(self.root / "frames.sqlite")
        try:
            rows = c.resources(name="雨")["items"]
            self.assertEqual(["animation", "frame", "frame"], [r["data"]["role"] for r in rows])
            self.assertEqual(["20", "30"], rows[0]["data"]["parameters"])
            self.assertEqual(["4", "5", "200"], rows[-1]["data"]["parameters"][-3:])
            self.assertEqual(2, rows[-1]["data"]["frame_index"])
        finally:
            c.close()

    def test_broken_xml_frame_does_not_leave_partial_animation(self):
        (self.game / "resources/broken.xml").write_text(
            '<sprites><a name="坏帧" width="20" height="30"><f src="portrait.png"/>'
            '<unknown/></a></sprites>', encoding="utf-8")
        build(self.game, self.root / "bad-frame.sqlite")
        c = Catalog(self.root / "bad-frame.sqlite")
        try:
            self.assertFalse(c.resources(name="坏帧")["items"])
            self.assertTrue(c.diagnostics()["items"])
        finally:
            c.close()

    def test_unicode_path_query_uses_same_normalization_as_function_names(self):
        path = self.game / "ERB/Été/a.erb"
        path.parent.mkdir()
        path.write_text("@NEUTRAL\n", encoding="utf-8")
        build(self.game, self.root / "unicode.sqlite")
        c = Catalog(self.root / "unicode.sqlite")
        try:
            self.assertEqual(1, len(c.search(kind="function", query="été")["items"]))
        finally:
            c.close()

    def test_corrupt_blob_tool_error_does_not_kill_mcp_connection(self):
        server = StdioServer(self.tools)
        server.initialized = server.ready = True
        with patch.object(self.catalog, "blob", side_effect=zipfile.BadZipFile("CRC mismatch")):
            result = server.handle({"jsonrpc":"2.0","id":1,"method":"tools/call",
                "params":{"name":"read_blob","arguments":{"path":"resources/portrait.png","revision":"x"}}})
        self.assertTrue(result["result"]["isError"])
        self.assertIn("result", server.handle({"jsonrpc":"2.0","id":2,"method":"ping"}))

if __name__ == "__main__":
    unittest.main()
