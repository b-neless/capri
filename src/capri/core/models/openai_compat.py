"""OpenAI Chat Completions adapter.

Also used for any OpenAI-compatible server: LM Studio, llama.cpp ``llama-server``,
vLLM, Ollama's ``/v1`` endpoint and Google Gemini's OpenAI-compatible endpoint.
"""

from __future__ import annotations

import json
import uuid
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

OPENAI_URL = "https://api.openai.com/v1"


class OpenAICompatibleProvider(ModelProvider):
    provider_id = "openai_compatible"
    display_name = "OpenAI-compatible"

    def __init__(
        self,
        base_url: str,
        *,
        transport: HttpTransport,
        api_key: str | None = None,
        timeout: float = 120.0,
        is_local: bool = False,
        display_name: str | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._http = transport
        self._api_key = api_key
        self._timeout = timeout
        self.is_local = is_local
        if display_name:
            self.display_name = display_name

    @property
    def _is_official_openai(self) -> bool:
        return self.base_url.startswith("https://api.openai.com")

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._api_key}"} if self._api_key else {}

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
            raise ProviderError("bad_request", "No model is selected. Choose one in Settings → Intelligence.")
        body: dict[str, Any] = {"model": model, "messages": [self._message(m) for m in messages]}
        # OpenAI's newer models only accept max_completion_tokens; most compatible servers use max_tokens.
        body["max_completion_tokens" if self._is_official_openai else "max_tokens"] = max_tokens
        if temperature is not None and not self._is_official_openai:
            body["temperature"] = temperature
        if tools:
            body["tools"] = [{"type": "function", "function": t} for t in tools]
        url = f"{self.base_url}/chat/completions"
        if on_text is None:
            data = self._http.post_json(url, body, headers=self._headers(), timeout=self._timeout)
            return self._parse(data)
        body["stream"] = True
        body["stream_options"] = {"include_usage": True}
        return self._stream(url, body, on_text, cancel)

    def _stream(self, url: str, body: dict[str, Any], on_text: TextCallback,
                cancel: CancellationToken | None) -> ModelResponse:
        content: list[str] = []
        calls: dict[int, dict[str, Any]] = {}
        usage = Usage()
        finish = ""
        for line in self._http.post_lines(url, body, headers=self._headers(), timeout=self._timeout, cancel=cancel):
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if payload == "[DONE]":
                break
            chunk = json.loads(payload)
            if chunk.get("usage"):
                usage = Usage(int(chunk["usage"].get("prompt_tokens") or 0),
                              int(chunk["usage"].get("completion_tokens") or 0))
            for choice in chunk.get("choices") or []:
                delta = choice.get("delta") or {}
                piece = delta.get("content") or ""
                if piece:
                    content.append(piece)
                    on_text(piece)
                for call in delta.get("tool_calls") or []:
                    slot = calls.setdefault(int(call.get("index", 0)), {"id": "", "name": "", "arguments": ""})
                    slot["id"] = call.get("id") or slot["id"]
                    function = call.get("function") or {}
                    slot["name"] += function.get("name") or ""
                    slot["arguments"] += function.get("arguments") or ""
                finish = choice.get("finish_reason") or finish
        tool_calls = [self._tool_call(slot["id"], slot["name"], slot["arguments"]) for _, slot in sorted(calls.items())]
        return ModelResponse("".join(content), tool_calls, usage, "tool_use" if tool_calls else finish or "stop")

    def _parse(self, data: dict[str, Any]) -> ModelResponse:
        choices = data.get("choices") or []
        if not choices:
            raise ProviderError("server", "The provider returned no answer.")
        message = choices[0].get("message") or {}
        calls = [
            self._tool_call(c.get("id", ""), (c.get("function") or {}).get("name", ""),
                            (c.get("function") or {}).get("arguments", "{}"))
            for c in message.get("tool_calls") or []
        ]
        raw_usage = data.get("usage") or {}
        usage = Usage(int(raw_usage.get("prompt_tokens") or 0), int(raw_usage.get("completion_tokens") or 0))
        finish = "tool_use" if calls else str(choices[0].get("finish_reason") or "stop")
        return ModelResponse(str(message.get("content") or ""), calls, usage, finish)

    @staticmethod
    def _tool_call(call_id: str, name: str, arguments: Any) -> ToolCall:
        if isinstance(arguments, str):
            try:
                parsed = json.loads(arguments) if arguments.strip() else {}
            except ValueError:
                parsed = {"_raw": arguments}
        else:
            parsed = arguments or {}
        return ToolCall(id=call_id or f"call_{uuid.uuid4().hex[:8]}", name=name, arguments=parsed)

    @staticmethod
    def _message(message: ChatMessage) -> dict[str, Any]:
        if message.role == "tool":
            return {"role": "tool", "tool_call_id": message.tool_call_id or "", "content": message.content}
        out: dict[str, Any] = {"role": message.role, "content": message.content}
        if message.role == "assistant" and message.tool_calls:
            out["content"] = message.content or None
            out["tool_calls"] = [
                {"id": c.id, "type": "function",
                 "function": {"name": c.name, "arguments": json.dumps(c.arguments)}}
                for c in message.tool_calls
            ]
        return out

    def list_models(self) -> list[str]:
        data = self._http.get_json(f"{self.base_url}/models", headers=self._headers(), timeout=15)
        return sorted(str(m.get("id")) for m in data.get("data", []) if m.get("id"))

    def capabilities(self, model: str) -> ModelCapabilities:
        return ModelCapabilities(tool_calling=True, structured_output=True, local=self.is_local)
