"""Anthropic Messages API adapter (https://docs.claude.com/en/api/messages)."""

from __future__ import annotations

import json
from typing import Any

from capri.core.cancellation import CancellationToken
from capri.core.models.base import (
    ChatMessage,
    ModelCapabilities,
    ModelProvider,
    ModelResponse,
    ProviderError,
    TextCallback,
    ToolCall,
    Usage,
)
from capri.core.models.http import HttpTransport

ANTHROPIC_URL = "https://api.anthropic.com"
API_VERSION = "2023-06-01"


class AnthropicProvider(ModelProvider):
    provider_id = "anthropic"
    display_name = "Anthropic Claude"

    def __init__(self, *, transport: HttpTransport, api_key: str | None, base_url: str = ANTHROPIC_URL,
                 timeout: float = 120.0) -> None:
        self.base_url = (base_url or ANTHROPIC_URL).rstrip("/")
        self._http = transport
        self._api_key = api_key
        self._timeout = timeout

    def _headers(self) -> dict[str, str]:
        if not self._api_key:
            raise ProviderError("auth", "No Anthropic API key is set. Add one in Settings → Intelligence.")
        return {"x-api-key": self._api_key, "anthropic-version": API_VERSION}

    def chat(
        self,
        messages: list[ChatMessage],
        *,
        model: str,
        tools: list[dict[str, Any]] | None = None,
        on_text: TextCallback | None = None,
        cancel: CancellationToken | None = None,
        max_tokens: int = 1024,
        temperature: float | None = 0.3,
    ) -> ModelResponse:
        if not model:
            raise ProviderError("bad_request", "No Claude model is selected. Choose one in Settings → Intelligence.")
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        body: dict[str, Any] = {"model": model, "max_tokens": max_tokens, "messages": self._convert(messages)}
        if system:
            body["system"] = system
        if temperature is not None:
            body["temperature"] = temperature
        if tools:
            body["tools"] = [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]}
                             for t in tools]
        url = f"{self.base_url}/v1/messages"
        if on_text is None:
            return self._parse(self._http.post_json(url, body, headers=self._headers(), timeout=self._timeout))
        body["stream"] = True
        return self._stream(url, body, on_text, cancel)

    @staticmethod
    def _convert(messages: list[ChatMessage]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for message in messages:
            if message.role == "system":
                continue
            if message.role == "tool":
                block = {"type": "tool_result", "tool_use_id": message.tool_call_id or "", "content": message.content}
                # Consecutive tool results must share one user turn.
                if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list) and all(
                    b.get("type") == "tool_result" for b in out[-1]["content"]
                ):
                    out[-1]["content"].append(block)
                else:
                    out.append({"role": "user", "content": [block]})
                continue
            if message.role == "assistant" and message.tool_calls:
                blocks: list[dict[str, Any]] = []
                if message.content:
                    blocks.append({"type": "text", "text": message.content})
                blocks.extend({"type": "tool_use", "id": c.id, "name": c.name, "input": c.arguments}
                              for c in message.tool_calls)
                out.append({"role": "assistant", "content": blocks})
                continue
            out.append({"role": message.role, "content": message.content or " "})
        return out

    @staticmethod
    def _parse(data: dict[str, Any]) -> ModelResponse:
        texts: list[str] = []
        calls: list[ToolCall] = []
        for block in data.get("content") or []:
            if block.get("type") == "text":
                texts.append(str(block.get("text", "")))
            elif block.get("type") == "tool_use":
                calls.append(ToolCall(str(block.get("id")), str(block.get("name")), dict(block.get("input") or {})))
        raw = data.get("usage") or {}
        usage = Usage(int(raw.get("input_tokens") or 0), int(raw.get("output_tokens") or 0))
        return ModelResponse("".join(texts), calls, usage, str(data.get("stop_reason") or ""))

    def _stream(self, url: str, body: dict[str, Any], on_text: TextCallback,
                cancel: CancellationToken | None) -> ModelResponse:
        texts: list[str] = []
        blocks: dict[int, dict[str, Any]] = {}
        usage = Usage()
        stop = ""
        for line in self._http.post_lines(url, body, headers=self._headers(), timeout=self._timeout, cancel=cancel):
            if not line.startswith("data:"):
                continue
            event = json.loads(line[5:].strip())
            kind = event.get("type")
            if kind == "message_start":
                raw = (event.get("message") or {}).get("usage") or {}
                usage.input_tokens = int(raw.get("input_tokens") or 0)
            elif kind == "content_block_start":
                block = dict(event.get("content_block") or {})
                block["partial_json"] = ""
                blocks[int(event.get("index", 0))] = block
            elif kind == "content_block_delta":
                delta = event.get("delta") or {}
                block = blocks.setdefault(int(event.get("index", 0)), {"type": "text", "partial_json": ""})
                if delta.get("type") == "text_delta":
                    piece = str(delta.get("text", ""))
                    texts.append(piece)
                    on_text(piece)
                elif delta.get("type") == "input_json_delta":
                    block["partial_json"] += str(delta.get("partial_json", ""))
            elif kind == "message_delta":
                stop = str((event.get("delta") or {}).get("stop_reason") or stop)
                usage.output_tokens = int((event.get("usage") or {}).get("output_tokens") or usage.output_tokens)
            elif kind == "error":
                raise ProviderError("server", str((event.get("error") or {}).get("message", "Stream error")))
        calls = []
        for _, block in sorted(blocks.items()):
            if block.get("type") == "tool_use":
                raw_json = block.get("partial_json") or ""
                try:
                    arguments = json.loads(raw_json) if raw_json else dict(block.get("input") or {})
                except ValueError:
                    arguments = {"_raw": raw_json}
                calls.append(ToolCall(str(block.get("id")), str(block.get("name")), arguments))
        return ModelResponse("".join(texts), calls, usage, stop)

    def list_models(self) -> list[str]:
        data = self._http.get_json(f"{self.base_url}/v1/models?limit=100", headers=self._headers(), timeout=15)
        return [str(m.get("id")) for m in data.get("data", []) if m.get("id")]

    def capabilities(self, model: str) -> ModelCapabilities:
        return ModelCapabilities(tool_calling=True, structured_output=True, vision=True, context_window=200_000)
