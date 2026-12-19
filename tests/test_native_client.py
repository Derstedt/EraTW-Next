from __future__ import annotations
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import unittest

from tools.native_client import NativeClient

class NativeClientTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "endpoint.json"
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen()
        self.listener.settimeout(5)
        self.config = {"protocol": "eratw-native-local/1-experimental", "host": "127.0.0.1",
                       "port": self.listener.getsockname()[1], "token": "a"*64}
        self.path.write_text(json.dumps(self.config))
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(self.listener.close)

    def serve(self, response):
        received, errors = [], []
        def worker():
            try:
                with self.listener.accept()[0] as connection:
                    connection.settimeout(5)
                    with connection.makefile("rb") as reader:
                        received.append(json.loads(reader.readline()))
                    if response is not None:
                        connection.sendall(response)
            except Exception as error:
                errors.append(error)
        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        return thread, received, errors

    def test_snapshot_identity_and_unicode_are_sent_exactly(self):
        thread, received, errors = self.serve(b'{"ok":true,"queued":true,"execution":"pending"}\n')
        frame = {"SessionId":"session", "RequestId":17, "Revision":28}
        result = NativeClient(self.path).submit(frame, "早安\U0001f642")
        thread.join(5)
        self.assertFalse(errors)
        self.assertEqual({"token":"a"*64,"operation":"input","session":"session","request":17,
                          "revision":28,"value":"早安\U0001f642"}, received[0])
        self.assertEqual("pending", result["execution"])

    def test_lost_reply_never_retries_a_mutation(self):
        thread, received, errors = self.serve(None)
        with self.assertRaises(ConnectionError):
            NativeClient(self.path).request("input", value="x")
        thread.join(5)
        self.assertEqual(1, len(received))
        self.assertFalse(errors)

    def test_error_response_is_not_reported_as_executed(self):
        thread, _, _ = self.serve(b'{"ok":false,"error":"invalid request"}\n')
        self.assertFalse(NativeClient(self.path).observe()["ok"])
        thread.join(5)

    def test_malformed_and_unterminated_replies(self):
        for response in (b"[]\n", b"bad\n", b'{"ok":true}'):
            with self.subTest(response=response):
                thread, _, _ = self.serve(response)
                with self.assertRaises((ValueError, ConnectionError)):
                    NativeClient(self.path).observe()
                thread.join(5)

    def test_endpoint_is_explicit_local_protocol(self):
        for key,value in (("host","example.org"),("host","0.0.0.0"),("port",True),("port",0),
                          ("port",65536),("token","short"),("protocol","other")):
            with self.subTest(key=key,value=value):
                self.path.write_text(json.dumps({**self.config,key:value}))
                with self.assertRaises(ValueError):
                    NativeClient(self.path)

    def test_reserved_fields_and_oversized_transport_do_not_connect(self):
        client = NativeClient(self.path)
        with self.assertRaises(ValueError): client.request("input",token="wrong")
        with self.assertRaises(ValueError): client.request("input",value="x"*(1024*1024))
        with self.assertRaises(TypeError): client.submit({}, 1)

    def test_cli_returns_one_json_response(self):
        thread, received, errors = self.serve(b'{"ok":true,"frame":null}\n')
        result = subprocess.run([sys.executable,"-m","tools.native_client","--endpoint",str(self.path)],
                                input='{"operation":"observe"}', text=True, capture_output=True, timeout=10)
        thread.join(5)
        self.assertEqual(0,result.returncode,result.stderr)
        self.assertEqual({"ok":True,"frame":None},json.loads(result.stdout))
        self.assertFalse(errors)
        self.assertEqual("observe",received[0]["operation"])


    def test_cli_uses_utf8_regardless_of_console_encoding(self):
        value = "\u65e9\u5b89\U0001f642"
        reply = {"ok": True, "queued": True, "detail": value}
        thread, received, errors = self.serve((json.dumps(reply, ensure_ascii=False) + "\n").encode())
        request = {"operation": "choose", "context": "observed", "value": value}
        result = subprocess.run([sys.executable, "-m", "tools.native_client", "--endpoint", str(self.path)],
                                input=json.dumps(request, ensure_ascii=False).encode(), capture_output=True,
                                env={**os.environ, "PYTHONIOENCODING": "ascii"}, timeout=10)
        thread.join(5)
        self.assertFalse(errors)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual([{"token": "a" * 64, **request}], received)
        self.assertEqual(reply, json.loads(result.stdout.decode("utf-8")))


class NativeMcpTests(unittest.TestCase):
    def native(self):
        class Transport:
            def __init__(self): self.calls=[]
            def request(self, op, **args):
                self.calls.append((op,args))
                return {"ok":True,"queued":True,"execution":"pending"} if op in {"input","choose"} else {"ok":True,"frame":None}
        return Transport()

    def test_read_only_native_tool_discovery_and_permission(self):
        from tools.content.agent import ContentTools
        from tools.authoring.document import AuthoringError
        native=self.native()
        tools=ContentTools(None,native)
        names={d["name"] for d in tools.descriptors()}
        self.assertIn("native_observe",names)
        self.assertNotIn("native_input",names)
        self.assertNotIn("native_choose",names)
        with self.assertRaises(AuthoringError):
            tools.call("native_input",{"session":"s","request":1,"revision":1,"value":"10"})
        self.assertEqual([],native.calls)
        self.assertEqual({"ok":True,"frame":None},tools.call("native_observe",{}))

    def test_explicit_write_calls_existing_transport_without_retries(self):
        from tools.content.agent import ContentTools
        native=self.native()
        tools=ContentTools(None,native,allow_native_input=True)
        desc=next(d for d in tools.descriptors() if d["name"]=="native_input")
        self.assertFalse(desc["annotations"]["readOnlyHint"])
        args={"session":"s","request":1,"revision":2,"value":"10"}
        self.assertEqual("pending",tools.call("native_input",args)["execution"])
        self.assertEqual([("input",args)],native.calls)

    def test_native_tools_use_existing_mcp_lifecycle(self):
        from tools.content.agent import ContentTools,StdioServer
        native=self.native()
        server=StdioServer(ContentTools(None,native,allow_native_input=True))
        server.handle({"jsonrpc":"2.0","id":1,"method":"initialize","params":{
            "protocolVersion":"2025-06-18","clientInfo":{"name":"test","version":"1"},"capabilities":{}}})
        server.handle({"jsonrpc":"2.0","method":"notifications/initialized"})
        result=server.handle({"jsonrpc":"2.0","id":2,"method":"tools/call","params":{
            "name":"native_input","arguments":{"session":"s","request":1,"revision":2,"value":"10"}}})
        self.assertFalse(result["result"]["isError"])
        self.assertEqual("pending",result["result"]["structuredContent"]["execution"])
        self.assertEqual(1,len(native.calls))
        rejected=server.handle({"jsonrpc":"2.0","id":3,"method":"tools/call","params":{
            "name":"native_input","arguments":{"session":"s","request":1,"revision":True,"value":"10"}}})
        self.assertTrue(rejected["result"]["isError"])
        self.assertEqual(1,len(native.calls))


class GuardedChoiceMcpTests(unittest.TestCase):
    def test_guarded_choice_is_explicit_mutation_and_not_retried(self):
        from tools.content.agent import ContentTools
        from unittest.mock import Mock
        native = Mock()
        native.request.return_value = {"ok": True, "queued": False, "execution": "not-submitted"}
        tools = ContentTools(None, native, allow_native_input=True)
        descriptor = next(x for x in tools.descriptors() if x["name"] == "native_choose")
        self.assertFalse(descriptor["annotations"]["readOnlyHint"])
        args = {"context": "observed", "value": "10"}
        self.assertFalse(tools.call("native_choose", args)["queued"])
        native.request.assert_called_once_with("choose", **args)


class NativeFixtureTests(unittest.TestCase):
    def test_generated_png_has_real_signature_crc_and_scanlines(self):
        import struct
        import zlib
        from tools.compose_gemuera import fixture_image
        data = fixture_image()
        self.assertEqual(b"\x89PNG\r\n\x1a\n", data[:8])
        at, kinds, compressed = 8, [], b""
        while at < len(data):
            size = struct.unpack_from(">I", data, at)[0]
            kind, payload = data[at+4:at+8], data[at+8:at+8+size]
            crc = struct.unpack_from(">I", data, at+8+size)[0]
            self.assertEqual(zlib.crc32(kind + payload), crc)
            if kind == b"IHDR":
                self.assertEqual((2,2,8,6,0,0,0), struct.unpack(">IIBBBBB",payload))
            if kind == b"IDAT":
                compressed += payload
            kinds.append(kind)
            at += 12 + size
        self.assertEqual(len(data), at)
        self.assertEqual([b"IHDR",b"IDAT",b"IEND"], kinds)
        self.assertEqual(18, len(zlib.decompress(compressed)))
