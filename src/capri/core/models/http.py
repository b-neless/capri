"""Minimal HTTP transport for model providers (injectable for tests)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any, Protocol

from capri.core.cancellation import CancellationToken
from capri.core.models.base import ProviderError


class HttpTransport(Protocol):
    def get_json(self, url: str, *, headers: dict[str, str], timeout: float) -> Any: ...

    def post_json(self, url: str, body: dict[str, Any], *, headers: dict[str, str], timeout: float) -> Any: ...

    def post_lines(
        self,
        url: str,
        body: dict[str, Any],
        *,
        headers: dict[str, str],
        timeout: float,
        cancel: CancellationToken | None = None,
    ) -> Iterator[str]: ...


class RequestsTransport:
    def __init__(self) -> None:
        import requests

        self._requests = requests
        self._session = requests.Session()
        self._session.headers["User-Agent"] = "CAPRI"

    def get_json(self, url: str, *, headers: dict[str, str], timeout: float) -> Any:
        response = self._send("GET", url, headers=headers, timeout=timeout)
        return _decode(response.text)

    def post_json(self, url: str, body: dict[str, Any], *, headers: dict[str, str], timeout: float) -> Any:
        response = self._send("POST", url, headers=headers, timeout=timeout, json=body)
        return _decode(response.text)

    def post_lines(
        self,
        url: str,
        body: dict[str, Any],
        *,
        headers: dict[str, str],
        timeout: float,
        cancel: CancellationToken | None = None,
    ) -> Iterator[str]:
        response = self._send("POST", url, headers=headers, timeout=timeout, json=body, stream=True)
        try:
            for line in response.iter_lines(decode_unicode=True):
                if cancel is not None and cancel.cancelled:
                    raise ProviderError("cancelled", "Cancelled.")
                if line:
                    yield line
        finally:
            response.close()

    def _send(self, method: str, url: str, **kwargs: Any) -> Any:
        requests = self._requests
        try:
            response = self._session.request(method, url, **kwargs)
        except requests.exceptions.Timeout as exc:
            raise ProviderError("timeout", f"The model server at {url} did not respond in time.") from exc
        except requests.exceptions.ConnectionError as exc:
            raise ProviderError("unavailable", f"Couldn't connect to {_origin(url)}. Is it running?") from exc
        except requests.exceptions.RequestException as exc:
            raise ProviderError("server", f"Request to {_origin(url)} failed: {type(exc).__name__}") from exc
        if response.status_code >= 400:
            raise error_for_status(response.status_code, response.text, url)
        return response


def error_for_status(status: int, text: str, url: str) -> ProviderError:
    detail = _error_detail(text)
    if status in (401, 403):
        return ProviderError("auth", f"The provider rejected the API key ({status}). {detail}".strip())
    if status == 404:
        return ProviderError("not_found", f"Not found at {_origin(url)} ({status}). {detail}".strip())
    if status == 429:
        return ProviderError("rate_limit", f"Rate limited by the provider. {detail}".strip())
    if 400 <= status < 500:
        return ProviderError("bad_request", f"The provider rejected the request ({status}). {detail}".strip())
    return ProviderError("server", f"The provider had an error ({status}). {detail}".strip())


def _error_detail(text: str) -> str:
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return text[:200]
    if isinstance(data, dict):
        error = data.get("error")
        if isinstance(error, dict):
            return str(error.get("message", ""))[:300]
        if isinstance(error, str):
            return error[:300]
        if "message" in data:
            return str(data["message"])[:300]
    return ""


def _decode(text: str) -> Any:
    try:
        return json.loads(text) if text else {}
    except ValueError as exc:
        raise ProviderError("server", "The provider returned a response CAPRI couldn't read.") from exc


def _origin(url: str) -> str:
    from urllib.parse import urlsplit

    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}" if parts.netloc else url
