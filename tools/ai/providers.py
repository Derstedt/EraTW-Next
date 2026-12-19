"""Small explicit wire adapters. No SDK dependency, retries, or prompt logging."""
from __future__ import annotations

from dataclasses import dataclass
import os
import time
import urllib.error
import urllib.parse
import urllib.request

from .context import canonical, digest, parse_json


class ProviderFailure(Exception):
    """Public error codes deliberately omit remote bodies, keys and private prompts."""
    def __init__(self, code: str, usage: dict | None = None):
        super().__init__(code)
        self.code, self.usage = code, usage


@dataclass(frozen=True)
class ProviderConfig:
    endpoint: str
    model: str
    wire: str = "chat"
    key_env: str = ""
    cache: str = "default"
    timeout: float = 15.0
    max_output_tokens: int = 512
    max_input_bytes: int = 32768
    max_response_bytes: int = 1048576

    def __post_init__(self):
        parsed = urllib.parse.urlsplit(self.endpoint)
        if (parsed.scheme not in {"https", "http"} or not parsed.hostname or
                parsed.username or parsed.password or parsed.fragment or parsed.query):
            raise ValueError("Use an exact HTTP(S) endpoint without credentials, query or fragment.")
        if parsed.scheme == "http" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("Remote endpoints require HTTPS; local HTTP is supported.")
        if not isinstance(self.model, str) or not self.model:
            raise ValueError("An explicit model is required.")
        if self.wire not in {"chat", "responses", "anthropic", "gemini"}:
            raise ValueError("Unknown wire protocol.")
        allowed = {"chat": {"default", "key"}, "responses": {"default", "explicit-30m", "explicit-12h"},
                   "anthropic": {"default", "explicit-5m", "explicit-1h"}, "gemini": {"default"}}
        if self.cache not in allowed[self.wire]:
            raise ValueError("Unsupported cache capability for this wire protocol.")
        if (type(self.timeout) not in (float, int) or not 0 < self.timeout <= 300 or
                any(type(n) is not int or n <= 0 for n in
                    (self.max_output_tokens, self.max_input_bytes, self.max_response_bytes))):
            raise ValueError("Request budgets must be positive.")
        if not isinstance(self.key_env, str):
            raise ValueError("key_env must name an environment variable, not contain a key.")


def request_body(config: ProviderConfig, prompt: tuple[str, str, str], namespace: str) -> dict:
    rules, stable, dynamic = prompt
    common = {"model": config.model}
    if config.wire == "chat":
        body = {**common, "messages": [{"role": "system", "content": rules},
                 {"role": "user", "content": stable}, {"role": "user", "content": dynamic}],
                "max_completion_tokens": config.max_output_tokens, "stream": False}
        if config.cache == "key":
            body["prompt_cache_key"] = digest([namespace, config.model, rules, stable])
    elif config.wire == "responses":
        static_block = {"type": "input_text", "text": stable}
        body = {**common, "store": False, "max_output_tokens": config.max_output_tokens,
                "input": [{"role": "developer", "content": [{"type": "input_text", "text": rules}]},
                          {"role": "user", "content": [static_block]},
                          {"role": "user", "content": [{"type": "input_text", "text": dynamic}]}]}
        if config.cache.startswith("explicit-"):
            body["prompt_cache_options"] = {"mode": "explicit", "ttl": config.cache.split("-")[1]}
            static_block["prompt_cache_breakpoint"] = {"mode": "explicit"}
    elif config.wire == "anthropic":
        static_block = {"type": "text", "text": stable}
        body = {**common, "system": rules, "max_tokens": config.max_output_tokens,
                "messages": [{"role": "user", "content": [
                    static_block, {"type": "text", "text": dynamic}]}]}
        if config.cache.startswith("explicit-"):
            static_block["cache_control"] = {"type": "ephemeral", "ttl": config.cache.split("-")[1]}
    else:
        # Gemini Interactions API; no explicit cached-content objects on this path.
        body = {**common, "store": False, "system_instruction": rules,
                "input": [{"type": "text", "text": stable}, {"type": "text", "text": dynamic}],
                "generation_config": {"max_output_tokens": config.max_output_tokens}}
    if len(canonical(body).encode("utf-8")) > config.max_input_bytes:
        raise ProviderFailure("input_budget")
    return body


def usage_counts(wire: str, response: dict) -> dict:
    raw = response.get("usage")
    if not isinstance(raw, dict):
        return {"reported": False, "input": None, "output": None, "cached": None, "written": None}
    def count(source, key):
        value = source.get(key)
        return value if type(value) is int and value >= 0 else None
    if wire == "anthropic":
        plain, cached, written = (count(raw, k) for k in
                                 ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        total = None if plain is None else plain + (cached or 0) + (written or 0)
        output = count(raw, "output_tokens")
    elif wire == "gemini":
        total, output, cached, written = (count(raw, k) for k in
            ("total_input_tokens", "total_output_tokens", "total_cached_tokens", "total_cache_write_tokens"))
    else:
        is_chat = wire == "chat"
        total = count(raw, "prompt_tokens" if is_chat else "input_tokens")
        output = count(raw, "completion_tokens" if is_chat else "output_tokens")
        details = raw.get("prompt_tokens_details" if is_chat else "input_tokens_details") or {}
        if not isinstance(details, dict):
            details = {}
        cached, written = count(details, "cached_tokens"), count(details, "cache_write_tokens")
    return {"reported": total is not None and output is not None, "input": total,
            "output": output, "cached": cached, "written": written}


def response_text(wire: str, response: dict) -> str:
    if not isinstance(response, dict):
        raise ProviderFailure("invalid_response")
    usage = usage_counts(wire, response)
    try:
        if wire == "chat":
            choice = response["choices"][0]
            if choice.get("finish_reason") != "stop" or choice["message"].get("refusal"):
                raise ProviderFailure("refused_or_incomplete", usage)
            text = choice["message"]["content"]
        elif wire == "responses":
            if response.get("status") != "completed":
                raise ProviderFailure("refused_or_incomplete", usage)
            blocks = [b for item in response.get("output", []) if item.get("type") == "message"
                      for b in item.get("content", [])]
            if any(b.get("type") == "refusal" for b in blocks):
                raise ProviderFailure("refused_or_incomplete", usage)
            text = "".join(b["text"] for b in blocks if b.get("type") == "output_text")
        elif wire == "anthropic":
            if response.get("stop_reason") != "end_turn":
                raise ProviderFailure("refused_or_incomplete", usage)
            text = "".join(b["text"] for b in response["content"] if b.get("type") == "text")
        else:
            if response.get("status") != "completed":
                raise ProviderFailure("refused_or_incomplete", usage)
            text = "".join(b["text"] for step in response.get("steps", [])
                           if step.get("type") == "model_output"
                           for b in step.get("content", []) if b.get("type") == "text")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("No complete text output.")
        return text
    except (KeyError, IndexError, TypeError, ValueError, AttributeError) as exc:
        raise ProviderFailure("invalid_response", usage) from exc


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Provider:
    def __init__(self, config: ProviderConfig):
        self.config = config
        self._opener = urllib.request.build_opener(NoRedirect())

    def generate(self, prompt: tuple[str, str, str], namespace: str) -> tuple[object, dict]:
        config = self.config
        body = request_body(config, prompt, namespace)
        key = os.environ.get(config.key_env, "") if config.key_env else ""
        if config.key_env and not key:
            raise ProviderFailure("no_key")
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if config.wire == "anthropic":
            headers["anthropic-version"] = "2023-06-01"
            if key: headers["x-api-key"] = key
        elif config.wire == "gemini":
            if key: headers["x-goog-api-key"] = key
        elif key:
            headers["Authorization"] = "Bearer " + key
        request = urllib.request.Request(config.endpoint, canonical(body).encode("utf-8"), headers)
        start = time.perf_counter()
        try:
            with self._opener.open(request, timeout=config.timeout) as stream:
                data = stream.read(config.max_response_bytes + 1)
            if len(data) > config.max_response_bytes:
                raise ProviderFailure("response_budget")
            response = parse_json(data.decode("utf-8"))
            if not isinstance(response, dict):
                raise ProviderFailure("invalid_response")
            usage = usage_counts(config.wire, response)
            usage["elapsed_ms"] = (time.perf_counter() - start) * 1000
            text = response_text(config.wire, response)
            try:
                return parse_json(text), usage
            except (ValueError, TypeError) as exc:
                raise ProviderFailure("invalid_json", usage) from exc
        except urllib.error.HTTPError as exc:
            code = exc.code
            exc.close()
            raise ProviderFailure("http_" + str(code)) from None
        except (urllib.error.URLError, TimeoutError, OSError):
            raise ProviderFailure("transport") from None
        except (UnicodeError, ValueError, TypeError):
            raise ProviderFailure("invalid_response") from None
