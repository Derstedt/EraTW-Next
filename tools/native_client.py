"""Explicit local native-player control. Does not call a language-model provider."""
from __future__ import annotations
import argparse
import json
import socket
import sys
from pathlib import Path


class NativeClient:
    def __init__(self, endpoint_file: Path, *, timeout: float = 15.0):
        endpoint = json.loads(endpoint_file.read_text(encoding="utf-8"))
        if endpoint.get("protocol") != "eratw-native-local/1-experimental":
            raise ValueError("Unknown native-control protocol.")
        if endpoint.get("host") != "127.0.0.1":
            raise ValueError("Native control must be explicitly local.")
        port = endpoint.get("port")
        token = endpoint.get("token")
        if type(port) is not int or not 0 < port < 65536 or not isinstance(token, str) or len(token) != 64:
            raise ValueError("Malformed native-control endpoint.")
        self._address = ("127.0.0.1", port)
        self._token = token
        self.timeout = timeout

    def request(self, operation: str, **arguments) -> dict:
        if "token" in arguments or "operation" in arguments:
            raise ValueError("Reserved request fields.")
        message = {"operation": operation, "token": self._token, **arguments}
        data = json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n"
        if len(data) > 1024 * 1024:
            raise ValueError("Native control request exceeds the transport's 1 MiB limit.")
        # No automatic retries: a lost reply does not prove an input was not queued.
        with socket.create_connection(self._address, timeout=self.timeout) as connection:
            connection.sendall(data)
            with connection.makefile("rb") as response:
                line = response.readline()
        if not line.endswith(b"\n"):
            raise ConnectionError("Native host ended before a complete response.")
        result = json.loads(line)
        if not isinstance(result, dict):
            raise ValueError("Malformed native-control response.")
        return result

    def observe(self) -> dict:
        return self.request("observe")

    def submit(self, frame: dict, value: str) -> dict:
        if not isinstance(value, str):
            raise TypeError("Native input must be a string.")
        return self.request("input", session=frame["SessionId"], request=frame["RequestId"],
                            revision=frame["Revision"], value=value)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint", type=Path, required=True)
    args = parser.parse_args()
    client = NativeClient(args.endpoint)
    # One application-level request on stdin, exactly one response on stdout.
    request = json.load(sys.stdin.buffer)
    operation = request.pop("operation")
    result = client.request(operation, **request)
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False) + "\n").encode("utf-8"))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
