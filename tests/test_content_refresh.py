"""Content refresh regressions use only original neutral text and bytes."""
from __future__ import annotations
import hashlib
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile

from tools.authoring.document import AuthoringError, Edit
from tools.authoring.workspace import Workspace
from tools.content import catalog as implementation
from tools.content.catalog import Catalog, build, refresh
from tools.content.agent import ContentTools
from tools.content.source import Bundle


class RefreshTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.game = self.root / "game"
        self.write("CSV/Chara1.csv", "番号,1\n名前,旅人\n")
        self.write("ERB/ANCHOR.ERB", "@TITLE\nPRINTL 测试\n")
        self.kojo = "ERB/口上/HELLO.ERB"
        self.write(self.kojo, "@M_KOJO_MESSAGE_COM_K1_300\nPRINTL 早上好\n"
                             "@M_KOJO_MESSAGE_COM_K1_300\nPRINTL 晚上好\n")
        self.write("resources/list.csv", "风,ANIME,8,8\n风,p.png,0,0,8,8,0,0,100\n")
        self.write("resources/p.png", b"original-test-bytes")
        self.database = self.root / "old.sqlite"
        self.initial = build(self.game, self.database)
        self.old = self.open(self.database)
        self.target = self.root / "next.sqlite"

    def write(self, path, value):
        p = self.game / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(value.encode("utf-8") if isinstance(value, str) else value)
        return p

    def open(self, database, source=None):
        catalog = Catalog(database, source)
        self.addCleanup(catalog.close)
        return catalog

    def update(self, **kwargs):
        return refresh(self.old, self.target, generation=self.old.generation, **kwargs)

    def assert_equivalent(self, database):
        full = self.root / "full.sqlite"
        full.unlink(missing_ok=True)
        build(self.game, full, self.open(database).meta["encoding_overrides"])
        def rows(p, table):
            with closing(sqlite3.connect(p)) as db:
                cols = [c[1] for c in db.execute("PRAGMA table_info(" + table + ")") if c[1] != "id"]
                return sorted(db.execute("SELECT " + ",".join(cols) + " FROM " + table).fetchall(),
                              key=repr)
        for table in ("files", "entries"):
            self.assertEqual(rows(full, table), rows(database, table), table)

    def test_noop_reuses_every_file_and_does_not_publish(self):
        with patch.object(implementation, "_file_record", side_effect=AssertionError("reparsed")):
            result = self.update()
        self.assertFalse(result["changed"])
        self.assertEqual(self.old.generation, result["generation"])
        self.assertEqual(self.initial["file_count"], result["refresh"]["reused"])
        self.assertEqual(0, result["refresh"]["parsed"])
        self.assertFalse(self.target.exists())

    def test_one_file_edit_preserves_other_ids_and_old_database(self):
        before = self.database.read_bytes()
        unchanged = self.old.search(query="ANCHOR")["items"]
        old_ids = {r["id"] for r in self.old.search(kind="kojo")["items"]}
        self.write(self.kojo, "@M_KOJO_MESSAGE_COM_K1_300\nPRINTL 更新🙂\n")
        result = self.update()
        current = self.open(self.target)
        self.assertEqual(1, result["refresh"]["changed"])
        self.assertEqual(1, result["refresh"]["parsed"])
        self.assertEqual(unchanged, current.search(query="ANCHOR")["items"])
        self.assertTrue(old_ids.isdisjoint({r["id"] for r in current.search(kind="kojo")["items"]}))
        self.assertEqual(before, self.database.read_bytes())
        self.assert_equivalent(self.target)

    def test_add_delete_rename_and_all_duplicate_variants(self):
        self.write("ERB/NEW.ERB", "@M_KOJO_MESSAGE_COM_K1_300\nPRINTL 新变体\n")
        (self.game / self.kojo).rename(self.game / "ERB/renamed.ERB")
        (self.game / "resources/p.png").unlink()
        result = self.update()
        current = self.open(self.target)
        self.assertEqual(2, result["refresh"]["added"])
        self.assertEqual(2, result["refresh"]["removed"])
        self.assertEqual(3, len(current.search(kind="kojo")["items"]))
        self.assert_equivalent(self.target)

    def test_removed_highest_id_is_never_reused_across_refreshes(self):
        self.write("resources/z.csv", "附加,p.png,0,0,8,8\n")
        self.update()
        middle = self.open(self.target)
        high = middle.meta["high_water_id"]
        (self.game / "resources/z.csv").unlink()
        removed = self.root / "removed.sqlite"
        refresh(middle, removed, generation=middle.generation)
        old_removed = self.open(removed)
        self.write("resources/z.csv", "另一条,p.png,0,0,8,8\n")
        new = self.root / "again.sqlite"
        refresh(old_removed, new, generation=old_removed.generation)
        self.assertGreater(self.open(new).resources(name="另一条")["items"][0]["id"], high)

    def test_generation_rejects_stale_cursor_in_refresh_enabled_tools(self):
        tools = ContentTools(self.open(self.database), refresh_directory=self.root / "cache")
        self.addCleanup(tools.close)
        generation = tools.catalog.generation
        first = tools.call("search_content", {"limit": 1, "generation": generation})
        self.write(self.kojo, "@HELLO\nPRINTL 新内容\n")
        result = tools.call("refresh_content", {"generation": generation})
        self.assertTrue(result["adopted"])
        self.assertFalse(result["game_reloaded"])
        with self.assertRaises(AuthoringError) as stale:
            tools.call("search_content", {"after": first["next_after"], "generation": generation})
        self.assertEqual("generation", stale.exception.code)
        status = tools.call("content_status", {})
        page = tools.call("search_content", {"generation": status["generation"], "query": "HELLO"})
        self.assertTrue(page["items"])

    def test_readonly_default_has_no_refresh_and_legacy_calls_work(self):
        tools = ContentTools(self.old)
        self.assertNotIn("refresh_content", {t["name"] for t in tools.descriptors()})
        self.assertTrue(tools.call("search_content", {})["items"])
        with self.assertRaises(AuthoringError):
            tools.call("refresh_content", {"generation": self.old.generation})

    def test_enabled_tools_require_generation_except_status_and_native(self):
        tools = ContentTools(self.old, refresh_directory=self.root / "cache")
        for d in tools.descriptors():
            if d["name"] != "content_status":
                self.assertIn("generation", d["inputSchema"]["required"])
        with self.assertRaises(AuthoringError):
            tools.call("search_content", {})
        self.assertFalse(next(t for t in tools.descriptors() if t["name"] == "refresh_content")[
            "annotations"]["readOnlyHint"])

    def test_default_descriptors_not_mutated_by_refresh_service(self):
        ContentTools(self.old, refresh_directory=self.root / "cache")
        read_only = ContentTools(self.old)
        for d in read_only.descriptors():
            self.assertNotIn("generation", d["inputSchema"]["required"])

    def test_native_tools_do_not_require_content_generation(self):
        class Native:
            def request(self, operation, **args):
                return {"ok": True, "operation": operation}
        tools = ContentTools(self.old, Native(), refresh_directory=self.root / "cache")
        self.assertEqual("observe", tools.call("native_observe", {})["operation"])

    def test_source_changed_after_index_rejected_before_refresh(self):
        row = self.old.search(kind="kojo")["items"][0]
        self.write(self.kojo, "@HELLO\nPRINTL 修改\n")
        with self.assertRaises(AuthoringError) as ctx:
            self.old.read(id=row["id"], revision=row["revision"])
        self.assertEqual("conflict", ctx.exception.code)
        self.update()
        # An independent old reader still has old metadata, never new IDs with old text.
        self.assertEqual(2, len(self.old.search(kind="kojo")["items"]))
        with self.assertRaises(AuthoringError):
            self.old.read(id=row["id"], revision=row["revision"])

    def test_unknown_encoding_and_broken_xml_remain_diagnostics(self):
        self.write("ERB/unknown.erb", b"\x81\xff")
        self.write("resources/broken.xml", "<broken")
        self.update()
        new = self.open(self.target)
        self.assertEqual(2, new.status()["read_errors"])
        self.assert_equivalent(self.target)

    def test_encoding_policy_changes_even_when_bytes_do_not(self):
        self.write("ERB/legacy.erb", "@HELLO\nPRINTL 日本語\n".encode("cp932"))
        self.update()
        first = self.open(self.target)
        self.assertEqual(1, first.status()["read_errors"])
        destination = self.root / "codecs.sqlite"
        result = refresh(first, destination, generation=first.generation,
                         encodings={"ERB/legacy.erb": "cp932"})
        self.assertNotEqual(first.generation, result["generation"])
        self.assertEqual(1, result["refresh"]["parsed"])
        self.assertEqual(first.meta["fingerprint"], result["fingerprint"])
        current = self.open(destination)
        self.assertEqual(0, current.status()["read_errors"])
        row = current.search(query="legacy.erb")["items"][0]
        self.assertIn("日本語", current.read(id=row["id"], revision=row["revision"])["text"])

    def test_utf16_bom_and_multiline_offsets_match_full_build(self):
        self.write(self.kojo, b"\xff\xfe" + (
            "@M_KOJO_MESSAGE_COM_K1_300\r\nPRINTL 中文🙂\r\nIF FLAG:0\r\nENDIF\r\n").encode("utf-16-le"))
        self.update()
        self.assert_equivalent(self.target)

    def test_parser_version_invalidates_all_cached_rows(self):
        with patch.object(implementation, "INDEXER_VERSION", implementation.INDEXER_VERSION + 1):
            result = self.update()
        self.assertEqual(0, result["refresh"]["reused"])
        self.assertEqual(self.initial["refresh"]["parsed"], result["refresh"]["parsed"])

    def test_legacy_format2_without_generation_migrates_once(self):
        legacy = self.root / "legacy.sqlite"
        shutil.copyfile(self.database, legacy)
        with closing(sqlite3.connect(legacy)) as db, db:
            db.execute("DELETE FROM meta WHERE key IN ('generation','indexer_version','encoding_overrides','high_water_id')")
        previous = self.open(legacy)
        result = refresh(previous, self.target, generation=previous.generation)
        self.assertTrue(previous.generation.startswith("legacy-"))
        self.assertFalse(result["generation"].startswith("legacy-"))
        self.assertEqual(0, result["refresh"]["reused"])
        self.assert_equivalent(self.target)

    def test_invalid_codec_policy_and_wrong_generation_publish_nothing(self):
        for encodings in ({"ERB/a.erb": "missing-codec"}, {"../escape": "utf-8"}, [], {"ERB/a.erb": 1}):
            with self.assertRaises(AuthoringError):
                self.update(encodings=encodings)
            self.assertFalse(self.target.exists())
        with self.assertRaises(AuthoringError):
            refresh(self.old, self.target, generation="old")
        self.assertFalse(self.target.exists())

    def test_target_in_game_and_existing_target_rejected(self):
        self.target.write_bytes(b"preserve")
        with self.assertRaises(AuthoringError):
            self.update()
        self.assertEqual(b"preserve", self.target.read_bytes())
        with self.assertRaises(AuthoringError):
            refresh(self.old, self.game / "cache.sqlite", generation=self.old.generation)
        with self.assertRaises(AuthoringError):
            ContentTools(self.old, refresh_directory=self.game / ".cache")

    def test_parse_failure_keeps_old_catalog_and_removes_temporary(self):
        self.write(self.kojo, "@CHANGED\nPRINTL 新\n")
        with patch.object(implementation, "_file_record", side_effect=OSError("read failure")):
            with self.assertRaises(OSError):
                self.update()
        self.assertFalse(self.target.exists())
        self.assertFalse(list(self.root.glob(".catalog-*")))
        self.assertEqual(self.initial["counts"], self.old.status()["counts"])

    def test_source_write_during_refresh_is_detected_even_with_same_mtime(self):
        original = Bundle.read
        fired = False
        def unstable(bundle, path):
            nonlocal fired
            data = original(bundle, path)
            if not fired and path == self.kojo:
                fired = True
                target = self.game / path
                old_stat = target.stat()
                target.write_bytes(data.replace("早".encode(), "新".encode()))
                os.utime(target, ns=(old_stat.st_atime_ns, old_stat.st_mtime_ns))
            return data
        with patch.object(Bundle, "read", unstable):
            with self.assertRaises(AuthoringError) as ctx:
                self.update()
        self.assertEqual("conflict", ctx.exception.code)
        self.assertFalse(self.target.exists())

    def test_file_added_after_enumeration_prevents_partial_publication(self):
        original = Bundle.read
        fired = False
        def unstable(bundle, path):
            nonlocal fired
            data = original(bundle, path)
            if not fired:
                fired = True
                self.write("ERB/LATE.ERB", "@LATE\n")
            return data
        with patch.object(Bundle, "read", unstable), self.assertRaises(AuthoringError):
            self.update()
        self.assertFalse(self.target.exists())

    def test_noop_still_detects_mutation_not_just_timestamps(self):
        target = self.game / self.kojo
        old_stat = target.stat()
        target.write_bytes(target.read_bytes().replace("早".encode(), "新".encode()))
        os.utime(target, ns=(old_stat.st_atime_ns, old_stat.st_mtime_ns))
        result = self.update()
        self.assertTrue(result["changed"])
        self.assertEqual(1, result["refresh"]["parsed"])

    def test_publish_failure_does_not_switch_service(self):
        tools = ContentTools(self.open(self.database), refresh_directory=self.root / "cache")
        self.addCleanup(tools.close)
        generation = tools.catalog.generation
        self.write(self.kojo, "@CHANGED\n")
        with patch.object(implementation, "publish_new", side_effect=OSError("no space")):
            with self.assertRaises(OSError):
                tools.call("refresh_content", {"generation": generation})
        self.assertEqual(generation, tools.catalog.generation)
        self.assertFalse(list((self.root / "cache").glob("*")))

    def test_candidate_open_failure_keeps_service_on_old_snapshot(self):
        tools = ContentTools(self.open(self.database), refresh_directory=self.root / "cache")
        self.addCleanup(tools.close)
        generation = tools.catalog.generation
        self.write(self.kojo, "@CHANGED\n")
        with patch("tools.content.agent.Catalog", side_effect=OSError("candidate unavailable")):
            with self.assertRaises(OSError):
                tools.call("refresh_content", {"generation": generation})
        self.assertEqual(generation, tools.catalog.generation)
        self.assertTrue(tools.call("content_status", {})["counts"])
        self.assertEqual(1, len(list((self.root / "cache").glob("*.sqlite"))))

    def test_two_publishers_keep_one_complete_generation(self):
        self.write(self.kojo, "@CHANGED\n")
        barrier = threading.Barrier(2)
        publish = implementation.publish_new
        results, errors = [], []
        def synchronized(source, target):
            barrier.wait(timeout=10)
            return publish(source, target)
        def worker():
            old = Catalog(self.database)
            try:
                results.append(refresh(old, self.target, generation=old.generation))
            except Exception as exc:
                errors.append(exc)
            finally:
                old.close()
        with patch.object(implementation, "publish_new", synchronized):
            threads = [threading.Thread(target=worker) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(15)
            self.assertFalse(any(t.is_alive() for t in threads))
        self.assertEqual(1, len(results))
        self.assertEqual(1, len(errors))
        self.assertIsInstance(errors[0], FileExistsError)
        self.assert_equivalent(self.target)

    def test_zip_stamp_compares_file_identity_without_mixing_ctime_sources(self):
        from types import SimpleNamespace

        path = self.root / "source.zip"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("ERB/main.erb", "@TITLE")
            archive.writestr("CSV/test.csv", "1")
        other = self.root / "other.zip"
        shutil.copy2(path, other)
        with Bundle(path) as bundle:
            opened = os.fstat(bundle.archive.fp.fileno())
            # Emulate CPython/Windows: path and handle disagree only on ctime.
            by_path = SimpleNamespace(st_dev=opened.st_dev, st_ino=opened.st_ino,
                                      st_size=opened.st_size, st_mtime_ns=opened.st_mtime_ns,
                                      st_ctime_ns=opened.st_ctime_ns + 100)
            with patch.object(Path, "stat", return_value=by_path):
                implementation._stamp(bundle)
            # Model path replacement without renaming an open file on Windows.
            bundle.location = other
            with self.assertRaises(AuthoringError) as failed:
                implementation._stamp(bundle)
            self.assertEqual(failed.exception.code, "conflict")

    def test_zip_new_version_preserves_variant_and_exact_case(self):
        def pack(path):
            with zipfile.ZipFile(path, "w") as archive:
                for name in Bundle(self.game).names:
                    archive.write(self.game / name, "bundle/" + name)
                archive.writestr("bundle/resources/P.PNG", b"distinct case-sensitive member")
        old_zip = self.root / "old.zip"
        pack(old_zip)
        zip_db = self.root / "zip.sqlite"
        build(old_zip, zip_db)
        previous = self.open(zip_db)
        self.write(self.kojo, "@M_KOJO_MESSAGE_COM_K1_300\nPRINTL 新\n")
        next_zip = self.root / "new.zip"
        pack(next_zip)
        refresh(previous, self.target, generation=previous.generation, source=next_zip)
        current = self.open(self.target)
        self.assertEqual(2, len(current.bundle.resolve("resources/p.PnG")["candidates"]))
        self.assertEqual(1, len(current.search(kind="kojo")["items"]))

    def test_cli_refresh_can_relocate_after_old_root_is_removed(self):
        relocated = self.root / "moved"
        shutil.move(self.game, relocated)
        proc = subprocess.run([sys.executable, "-m", "tools.content", "refresh",
                               "--database", str(self.database), "--output", str(self.target),
                               "--source", str(relocated)], capture_output=True, text=True, timeout=15)
        self.assertEqual(0, proc.returncode, proc.stderr)
        result = json.loads(proc.stdout)["result"]
        self.assertTrue(result["changed"])
        self.assertEqual(self.initial["counts"], result["counts"])

    def test_mcp_subprocess_refresh_edit_restore_and_continue(self):
        proc = subprocess.Popen([sys.executable, "-m", "tools.content", "mcp",
                                 "--database", str(self.database),
                                 "--refresh-directory", str(self.root / "mcp-cache")],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, encoding="utf-8")
        def stop():
            if proc.poll() is None:
                proc.kill()
            proc.communicate(timeout=5)
        self.addCleanup(stop)
        identity = 0
        def rpc(method, params):
            nonlocal identity
            identity += 1
            proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": identity,
                                        "method": method, "params": params}) + "\n")
            proc.stdin.flush()
            value = json.loads(proc.stdout.readline())
            self.assertEqual(identity, value["id"])
            return value["result"]
        rpc("initialize", {"protocolVersion": "2025-06-18", "clientInfo": {"name":"refresh-test"},
                           "capabilities": {}})
        proc.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        proc.stdin.flush()
        def call(name, args=None):
            return rpc("tools/call", {"name": name, "arguments": args or {}})
        self.assertIn("refresh_content", {d["name"] for d in rpc("tools/list", {})["tools"]})
        generation = call("content_status")["structuredContent"]["generation"]
        rows = call("search_content", {"kind":"kojo", "generation":generation})["structuredContent"]["items"]
        original = (self.game / self.kojo).read_bytes()
        author = Workspace(self.game, writable=True)
        doc = author.read(self.kojo)
        edit = Edit(len(original), len(original), "", "; backend refresh test\n")
        author.apply(self.kojo, doc.revision, [edit])
        result = call("refresh_content", {"generation":generation})
        self.assertFalse(result["isError"])
        next_generation = result["structuredContent"]["generation"]
        stale = call("read_source", {"id":rows[0]["id"], "revision":rows[0]["revision"],
                                    "generation":generation})
        self.assertTrue(stale["isError"])
        fresh = call("search_content", {"kind":"kojo", "generation":next_generation})
        self.assertEqual(2, len(fresh["structuredContent"]["items"]))
        changed_doc = author.read(self.kojo)
        author.apply(self.kojo, changed_doc.revision,
                     [Edit(len(original), len(changed_doc.data), "; backend refresh test\n", "")])
        result = call("refresh_content", {"generation":next_generation})["structuredContent"]
        self.assertEqual(self.initial["fingerprint"], result["fingerprint"])
        self.assertEqual(original, (self.game / self.kojo).read_bytes())
        proc.stdin.close()
        proc.stdin = None
        self.assertEqual(0, proc.wait(timeout=10))
        self.assertEqual("", proc.stderr.read())

    def test_random_edit_sequence_matches_full_rebuild_after_each_generation(self):
        import random
        rng = random.Random(2931)
        current = self.old
        for step in range(24):
            path = "ERB/generated-" + str(rng.randrange(6)) + ".erb"
            target = self.game / path
            if rng.randrange(3) == 0 and target.exists():
                target.unlink()
            else:
                self.write(path, ("@SHARED\nPRINTL 文字🙂\n" * rng.randrange(1, 4))
                           + "; generation " + str(step) + "\n")
            destination = self.root / ("random-" + str(step) + ".sqlite")
            result = refresh(current, destination, generation=current.generation)
            current = self.open(Path(result["database"]))
            self.assert_equivalent(current.database)

    def test_encoding_override_is_inherited_and_can_be_reset(self):
        legacy = self.write("ERB/legacy.erb", "@HELLO\nPRINTL 日本語\n".encode("cp932"))
        result = self.update(encodings={"ERB/legacy.erb": "cp932"})
        current = self.open(self.target)
        noop = refresh(current, self.root / "noop.sqlite", generation=current.generation)
        self.assertFalse(noop["changed"])
        legacy.write_bytes(b"\xff\xfe" + "@HELLO\nPRINTL 新内容\n".encode("utf-16-le"))
        reset = self.root / "reset.sqlite"
        refresh(current, reset, generation=current.generation, encodings={})
        self.assertEqual(0, self.open(reset).status()["read_errors"])
        self.assert_equivalent(reset)

    def test_noop_mcp_does_not_change_generation_or_close_reader(self):
        tools = ContentTools(self.old, refresh_directory=self.root / "cache")
        result = tools.call("refresh_content", {"generation":self.old.generation})
        self.assertFalse(result["changed"])
        self.assertIs(self.old, tools.catalog)
        self.assertTrue(tools.call("search_content", {"generation":self.old.generation})["items"])
        self.assertFalse(list((self.root / "cache").glob("*.sqlite")))

    def test_failed_archive_read_keeps_previous_snapshot(self):
        archive = self.root / "corrupt.zip"
        archive.write_bytes(b"not a zip")
        with self.assertRaises(zipfile.BadZipFile):
            self.update(source=archive)
        self.assertFalse(self.target.exists())
        self.assertEqual(self.initial["counts"], self.old.status()["counts"])

    def test_same_size_binary_resource_change_is_not_reused(self):
        path = self.game / "resources/p.png"
        old = path.read_bytes()
        path.write_bytes(b"x" * len(old))
        result = self.update()
        current = self.open(self.target)
        self.assertEqual(1, result["refresh"]["changed"])
        self.assertEqual(0, result["refresh"]["parsed"])
        row = current.resources(name="风")["items"][1]["file_snapshot"]
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), row["revision"])
        self.assert_equivalent(self.target)

    def test_sqlite_open_failure_cleans_unpublished_candidate(self):
        with patch.object(implementation.sqlite3, "connect", side_effect=sqlite3.OperationalError("open failed")):
            with self.assertRaises(sqlite3.OperationalError):
                self.update()
        self.assertFalse(self.target.exists())
        self.assertFalse(list(self.root.glob(".catalog-*")))

    def test_elapsed_time_includes_publication(self):
        self.write(self.kojo, "@CHANGED\n")
        now = [10.0]
        publish = implementation.publish_new
        def delayed(source, destination):
            now[0] += 2.0
            publish(source, destination)
        with patch.object(implementation.time, "perf_counter", side_effect=lambda: now[0]), \
                patch.object(implementation, "publish_new", delayed):
            result = self.update()
        self.assertEqual(2.0, result["elapsed_seconds"])

    def test_unchanged_metadata_cannot_hide_midscan_content_change(self):
        original = Bundle.read
        fired = False
        def unstable(bundle, path):
            nonlocal fired
            data = original(bundle, path)
            if not fired and path == self.kojo:
                fired = True
                (self.game / path).write_bytes(data.replace("早".encode(), "新".encode()))
            return data
        with patch.object(implementation, "_stamp", return_value="unchanged"), \
                patch.object(Bundle, "read", unstable):
            with self.assertRaises(AuthoringError) as ctx:
                self.update()
        self.assertEqual("conflict", ctx.exception.code)
        self.assertFalse(self.target.exists())
