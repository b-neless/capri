"""Builds providers from settings and routes requests (primary → permitted fallback)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from capri.core.models.anthropic import ANTHROPIC_URL, AnthropicProvider
from capri.core.models.base import ModelProvider, ProviderError
from capri.core.models.http import HttpTransport
from capri.core.models.ollama import DEFAULT_URL as OLLAMA_URL
from capri.core.models.ollama import OllamaProvider
from capri.core.models.openai_compat import OPENAI_URL, OpenAICompatibleProvider
from capri.core.security.credentials import CredentialStore

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProviderPreset:
    kind: str
    label: str
    default_url: str
    needs_key: bool
    local: bool
    help: str


PRESETS: dict[str, ProviderPreset] = {
    p.kind: p
    for p in (
        ProviderPreset("ollama", "Ollama (local, free)", OLLAMA_URL, False, True,
                       "Runs models on this PC. Install from ollama.com, then pull a tool-capable model."),
        ProviderPreset("lmstudio", "LM Studio (local, free)", "http://localhost:1234/v1", False, True,
                       "Start LM Studio's local server and load a model."),
        ProviderPreset("llamacpp", "llama.cpp server (local)", "http://localhost:8080/v1", False, True,
                       "Run llama-server with --jinja so tool calling works."),
        ProviderPreset("anthropic", "Anthropic Claude (API key)", ANTHROPIC_URL, True, False,
                       "Needs an API key from console.anthropic.com. A Claude.ai subscription is not an API key."),
        ProviderPreset("openai", "OpenAI (API key)", OPENAI_URL, True, False,
                       "Needs an API key from platform.openai.com. A ChatGPT subscription is not an API key."),
        ProviderPreset("gemini", "Google Gemini (API key)",
                       "https://generativelanguage.googleapis.com/v1beta/openai", True, False,
                       "Uses Gemini's OpenAI-compatible endpoint with a Google AI Studio API key."),
        ProviderPreset("openai_compatible", "Custom OpenAI-compatible endpoint", "http://localhost:8000/v1",
                       False, False, "Any server implementing /v1/chat/completions."),
    )
}

CLOUD_KINDS = {"anthropic", "openai", "gemini"}


def credential_name(kind: str) -> str:
    return f"provider:{kind}:api_key"


def build_provider(config: Any, transport: HttpTransport, credentials: CredentialStore) -> ModelProvider:
    """``config`` is a ``ProviderConfig`` (kind, base_url, model, timeout_s)."""
    kind = config.kind
    preset = PRESETS.get(kind)
    if preset is None:
        raise ProviderError("unsupported", f"Unknown provider type '{kind}'.")
    url = config.base_url or preset.default_url
    key = credentials.get(credential_name(kind)) if preset.needs_key or kind == "openai_compatible" else None
    if preset.needs_key and not key:
        raise ProviderError("auth", f"{preset.label} needs an API key. Add it in Settings → Intelligence.")
    timeout = float(getattr(config, "timeout_s", 120.0))
    if kind == "ollama":
        return OllamaProvider(url, transport=transport, timeout=timeout)
    if kind == "anthropic":
        return AnthropicProvider(transport=transport, api_key=key, base_url=url, timeout=timeout)
    is_local = preset.local or url.startswith(("http://localhost", "http://127.0.0.1"))
    return OpenAICompatibleProvider(url, transport=transport, api_key=key, timeout=timeout, is_local=is_local,
                                    display_name=preset.label)


@dataclass
class Route:
    provider: ModelProvider
    model: str
    label: str


class ModelManager:
    """Resolves which provider/model handles a request, honouring local/hybrid/cloud mode."""

    def __init__(self, settings: Callable[[], Any], transport_factory: Callable[[], HttpTransport],
                 credentials: CredentialStore) -> None:
        self._settings = settings
        self._transport_factory = transport_factory
        self._credentials = credentials
        self._transport: HttpTransport | None = None

    def _transport_instance(self) -> HttpTransport:
        if self._transport is None:
            self._transport = self._transport_factory()
        return self._transport

    def configured(self) -> bool:
        models = self._settings().models
        return models.primary is not None and bool(models.primary.model)

    def routes(self) -> list[Route]:
        """Primary first, then fallback, filtered by the privacy mode."""
        models = self._settings().models
        routes: list[Route] = []
        for config in (models.primary, models.fallback):
            if config is None or not config.model:
                continue
            if models.mode == "local" and config.kind in CLOUD_KINDS:
                continue
            try:
                provider = build_provider(config, self._transport_instance(), self._credentials)
            except ProviderError as exc:
                log.info("Skipping provider %s: %s", config.kind, exc)
                continue
            if models.mode == "local" and not provider.is_local:
                continue
            routes.append(Route(provider, config.model, f"{provider.display_name} · {config.model}"))
        return routes

    def describe(self) -> str:
        if not self.configured():
            return "No intelligence model configured — offline commands only."
        routes = self.routes()
        if not routes:
            return "The configured model can't be used in the current privacy mode or is missing its key."
        return routes[0].label

    def test(self, config: Any) -> tuple[bool, str]:
        try:
            provider = build_provider(config, self._transport_instance(), self._credentials)
        except ProviderError as exc:
            return False, str(exc)
        return provider.health_check()

    def list_models(self, config: Any) -> list[str]:
        provider = build_provider(config, self._transport_instance(), self._credentials)
        return provider.list_models()
