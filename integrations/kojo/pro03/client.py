"""Thin client of the existing authoring CLI; existing directories stay read-only.

Only a newly created neutral practice copy gains apply/restore capability for
this client lifetime. This is a local experiment, not a hostile-process sandbox.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading

REPO = Path(__file__).resolve().parents[3]
READ_OPERATIONS = frozenset({"index", "read", "propose", "recoveries"})
WRITE_OPERATIONS = frozenset({"apply", "restore"})
PRACTICE_DOCUMENT = "ERB/LANTERN.ERB"


class PanelError(Exception):
    def __init__(self, code: str, message: str, returncode: int | None = None,
                 details: dict | None = None):
        super().__init__(message)
        self.code, self.returncode, self.details = code, returncode, details


class AuthorClient:
    def __init__(self, workspace: Path):
        self.workspace = workspace.resolve(strict=True)
        if not self.workspace.is_dir():
            raise PanelError("path", "请选择独立作者副本目录。")
        self._lock = threading.Lock()
        self._process: subprocess.Popen | None = None
        self._closed = False
        self._practice = self._writing = False
        self.last_returncode: int | None = None

    @classmethod
    def new_practice(cls, destination: Path) -> "AuthorClient":
        # Exclusive creation; there is deliberately no grant for an existing root.
        from .__main__ import make_sample
        client = cls(make_sample(destination))
        client._practice = True
        return client

    @property
    def writable(self) -> bool:
        return self._practice and not self._closed

    def request(self, operation: str, **fields) -> dict:
        writing = operation in WRITE_OPERATIONS
        if operation not in READ_OPERATIONS and not (
                writing and self.writable and fields.get("path") == PRACTICE_DOCUMENT):
            raise PanelError("read_only", "已有目录只读；写回仅限本进程新建的原创练习文件。")
        request = json.dumps({"operation": operation, **fields}, ensure_ascii=False)
        command = [sys.executable, "-S", "-B", "-m", "tools.authoring",
                   "--workspace", str(self.workspace)]
        if writing:
            command.append("--allow-write")
        with self._lock:
            if self._closed:
                raise PanelError("closed", "作者副本已关闭。")
            if self._process is not None:
                raise PanelError("busy", "前一次操作尚未结束。")
            self.last_returncode = None
            process = subprocess.Popen(
                command, cwd=REPO, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True, encoding="utf-8",
                env={**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"})
            self._process, self._writing = process, writing
        context = {"operation": operation, "path": fields.get("path"),
                   "expected_revision": fields.get("expected_revision")}
        try:
            try:
                output, _stderr = process.communicate(request, timeout=30)
            except subprocess.TimeoutExpired as error:
                process.kill()
                process.communicate()
                raise PanelError("write_uncertain" if writing else "timeout",
                                 "服务超时；写入可能已发生，请检查恢复记录，禁止自动重试。" if writing
                                 else "只读服务超过 30 秒；未执行写入。",
                                 process.returncode, context) from error
            except (OSError, UnicodeError) as error:
                if process.poll() is None:
                    process.kill()
                process.wait()
                raise PanelError("write_uncertain" if writing else "protocol",
                                 "未取得完整服务响应；写请求须核查磁盘和恢复记录。",
                                 process.returncode, context) from error
            self.last_returncode = process.returncode
            try:
                response = json.loads(output)
                if not isinstance(response, dict) or type(response.get("ok")) is not bool:
                    raise ValueError("Invalid envelope")
                if not response["ok"]:
                    failure = response["error"]
                    if not isinstance(failure, dict) or not all(
                            isinstance(failure.get(k), str) for k in ("code", "message")):
                        raise ValueError("Invalid error")
                    raise PanelError(failure["code"], failure["message"],
                                     process.returncode, failure.get("details"))
                if process.returncode != 0 or not isinstance(response.get("result"), dict):
                    raise ValueError("Exit/result mismatch")
                result = response["result"]
                if writing and (type(result.get("changed")) is not bool or
                                not isinstance(result.get("revision"), str) or
                                not re.fullmatch(r"[0-9a-f]{64}", result["revision"]) or
                                "backup" not in result or
                                (result["changed"] and not isinstance(result["backup"], str))):
                    raise ValueError("Incomplete write receipt")
            except (ValueError, KeyError, TypeError) as error:
                raise PanelError("write_uncertain" if writing else "protocol",
                                 "作者服务响应无效；写请求可能已落盘，不能自动重试。" if writing
                                 else "作者服务未返回有效 JSON 结果。", process.returncode, context) from error
            return response["result"]
        finally:
            with self._lock:
                if self._process is process:
                    self._process = None
                    self._writing = False

    def close(self) -> bool:
        with self._lock:
            if self._writing:
                return False  # Never kill a writer merely because its UI closes.
            self._closed = True
            if self._process is not None and self._process.poll() is None:
                self._process.kill()
            return True


@dataclass(frozen=True)
class Line:
    number: int
    start: int
    end: int
    content: str
    ending: str

    @property
    def ending_name(self) -> str:
        return {"\r\n": "CRLF", "\r": "CR", "\n": "LF", "": "EOF"}[self.ending]


class SourceView:
    """A read response plus lossless, in-memory line selection; not an ERB parser."""
    def __init__(self, response: dict):
        self.revision = response["revision"]
        self.encoding = response["encoding"]
        self.bom_length = response["bom_length"]
        self.text = response["text"]
        self.functions = response["functions"]
        self.editable = False
        self.reason = ""
        self.lines: list[Line] = []
        bom = {"utf-8": b"\xef\xbb\xbf", "utf-16-le": b"\xff\xfe",
               "utf-16-be": b"\xfe\xff"}.get(self.encoding, b"")
        if not self.bom_length:
            bom = b""
        try:
            data = bom + self.text.encode(self.encoding, errors="strict")
            self.editable = (len(bom) == self.bom_length and
                             hashlib.sha256(data).hexdigest() == self.revision)
        except UnicodeError:
            self.editable = False
        if not self.editable:
            self.reason = "解码文本不能逐字节重建该 revision；保留只读，不猜测字节偏移。"
        cursor = self.bom_length
        # Only CR/LF delimit ERB lines. splitlines() would also split U+2028, etc.
        for match in re.finditer(r"[^\r\n]*(?:\r\n|\r|\n|$)", self.text):
            raw = match.group()
            if not raw:
                continue
            ending = "\r\n" if raw.endswith("\r\n") else raw[-1:] if raw[-1:] in "\r\n" else ""
            content = raw[:-len(ending)] if ending else raw
            # Unverified offsets never leave this view as edits.
            size = len(content.encode(self.encoding, errors="replace"))
            self.lines.append(Line(len(self.lines) + 1, cursor, cursor + size, content, ending))
            cursor += len(raw.encode(self.encoding, errors="replace"))

    def span(self, function: int | None) -> range:
        if function is None:
            return range(len(self.lines))
        first = self.functions[function]["line"] - 1
        last = (self.functions[function + 1]["line"] - 1
                if function + 1 < len(self.functions) else len(self.lines))
        return range(first, last)

    def fragment(self, function: int | None, line: int | None = None,
                 replacement: str = "") -> str:
        return "".join((replacement if i == line else self.lines[i].content) +
                       self.lines[i].ending for i in self.span(function))

    def edit(self, line: int, replacement: str) -> list[dict]:
        if not self.editable:
            raise PanelError("byte_mapping", self.reason)
        if not isinstance(replacement, str) or "\r" in replacement or "\n" in replacement:
            raise PanelError("single_line", "首片只改一行；不增删换行。多行编辑请留在原编辑器。")
        selected = self.lines[line]
        old = selected.content
        if old == replacement:
            return []
        # Minimal character range; never use Tk/UTF-16 cursor offsets as bytes.
        prefix = 0
        while prefix < min(len(old), len(replacement)) and old[prefix] == replacement[prefix]:
            prefix += 1
        suffix = 0
        while (suffix < min(len(old), len(replacement)) - prefix and
               old[-1 - suffix] == replacement[-1 - suffix]):
            suffix += 1
        end = len(old) - suffix
        return [{"start": selected.start + len(old[:prefix].encode(self.encoding)),
                 "end": selected.start + len(old[:end].encode(self.encoding)),
                 "expected": old[prefix:end],
                 "replacement": replacement[prefix:len(replacement) - suffix]}]
