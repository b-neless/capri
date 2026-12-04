"""Ollama native API adapter (https://docs.ollama.com/api)."""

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

DEFAULT_URL = "http://localhost:11434"


class OllamaProvider(ModelProvider):
    provider_id = "ollama"
    display_name = "Ollama"
    is_local = True

    def __init__(self, base_url: str = DEFAULT_URL, *, transport: HttpTransport, timeout: float = 120.0) -> None:
        self.base_url = (base_url or DEFAULT_URL).rstrip("/")
        self._http = transport
        self._timeout = timeout
        self._capabilities: dict[str, ModelCapabilities] = {}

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
            raise ProviderError("bad_request", "No Ollama model is selected. Choose one in Settings → Intelligence.")
        options: dict[str, Any] = {"num_predict": max_tokens}
        if temperature is not None:
            options["temperature"] = temperature
        body: dict[str, Any] = {
            "model": model,
            "messages": [self._message(m) for m in messages],
            "stream": on_text is not None,
            "options": options,
        }
        if tools:
            body["tools"] = [{"type": "function", "function": t} for t in tools]
        url = f"{self.base_url}/api/chat"
        if on_text is None:
            data = self._http.post_json(url, body, headers={}, timeout=self._timeout)
            return self._parse(data, data.get("message", {}).get("content", ""), data.get("message", {}))

        content_parts: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        final: dict[str, Any] = {}
        for line in self._http.post_lines(url, body, headers={}, timeout=self._timeout, cancel=cancel):
            chunk = json.loads(line)
            if chunk.get("error"):
                raise ProviderError("server", str(chunk["error"]))
            message = chunk.get("message") or {}
            piece = message.get("content") or ""
            if piece:
                content_parts.append(piece)
                on_text(piece)
            tool_calls.extend(message.get("tool_calls") or [])
            if chunk.get("done"):
                final = chunk
        return self._parse(final, "".join(content_parts), {"tool_calls": tool_calls})

    def _parse(self, envelope: dict[str, Any], content: str, message: dict[str, Any]) -> ModelResponse:
        calls = []
        for raw in message.get("tool_calls") or []:
            function = raw.get("function") or {}
            arguments = function.get("arguments") or {}
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except ValueError:
                    arguments = {"_raw": arguments}
            calls.append(ToolCall(id=str(raw.get("id") or f"call_{uuid.uuid4().hex[:8]}"),
                                  name=str(function.get("name", "")), arguments=arguments))
        usage = Usage(int(envelope.get("prompt_eval_count") or 0), int(envelope.get("eval_count") or 0))
        stop = "tool_use" if calls else str(envelope.get("done_reason") or "stop")
        return ModelResponse(content=content, tool_calls=calls, usage=usage, stop_reason=stop)

    @staticmethod
    def _message(message: ChatMessage) -> dict[str, Any]:
        out: dict[str, Any] = {"role": message.role, "content": message.content}
        if message.role == "assistant" and message.tool_calls:
            out["tool_calls"] = [{"function": {"name": c.name, "arguments": c.arguments}} for c in message.tool_calls]
        if message.role == "tool" and message.name:
            out["tool_name"] = message.name
        return out

    def list_models(self) -> list[str]:
        data = self._http.get_json(f"{self.base_url}/api/tags", headers={}, timeout=10)
        return sorted(str(m.get("name") or m.get("model")) for m in data.get("models", []))

    def capabilities(self, model: str) -> ModelCapabilities:
        if model in self._capabilities:
            return self._capabilities[model]
        try:
            data = self._http.post_json(f"{self.base_url}/api/show", {"model": model}, headers={}, timeout=10)
        except ProviderError:
            return ModelCapabilities(tool_calling=True, local=True)
        caps = set(data.get("capabilities") or [])
        context = None
        for key, value in (data.get("model_info") or {}).items():
            if key.endswith(".context_length"):
                context = int(value)
        result = ModelCapabilities(
            text="completion" in caps or not caps,
            tool_calling="tools" in caps or not caps,
            vision="vision" in caps,
            embeddings="embedding" in caps,
            context_window=context,
            local=True,
        )
        self._capabilities[model] = result
        return result

    def health_check(self) -> tuple[bool, str]:
        try:
            version = self._http.get_json(f"{self.base_url}/api/version", headers={}, timeout=5).get("version", "?")
            models = self.list_models()
        except ProviderError as exc:
            return False, f"{exc} Install Ollama from ollama.com and make sure it is running."
        if not models:
            return True, f"Ollama {version} is running but has no models yet. Pull one, e.g. `ollama pull qwen3`."
        return True, f"Ollama {version} — {len(models)} model(s) available."
