"""Credential storage.

API keys are stored in the operating system's credential vault (Windows
Credential Manager via ``keyring``). They are never written to settings files,
the database, logs or model context. If the vault is unavailable CAPRI refuses
to store the secret rather than falling back to plaintext.
"""

from __future__ import annotations

import logging
from typing import Protocol

log = logging.getLogger(__name__)

SERVICE_NAME = "CAPRI"


class CredentialStoreUnavailable(RuntimeError):
    pass


class CredentialStore(Protocol):
    def get(self, name: str) -> str | None: ...

    def set(self, name: str, secret: str) -> None: ...

    def delete(self, name: str) -> None: ...

    def available(self) -> bool: ...


class KeyringCredentialStore:
    def __init__(self, service: str = SERVICE_NAME) -> None:
        self._service = service

    def _keyring(self):  # type: ignore[no-untyped-def]
        try:
            import keyring
            from keyring.backends import fail
        except Exception as exc:  # pragma: no cover - depends on environment
            raise CredentialStoreUnavailable("The system credential store is not available.") from exc
        if isinstance(keyring.get_keyring(), fail.Keyring):
            raise CredentialStoreUnavailable("No secure credential store is available on this system.")
        return keyring

    def available(self) -> bool:
        try:
            self._keyring()
        except CredentialStoreUnavailable:
            return False
        return True

    def get(self, name: str) -> str | None:
        try:
            return self._keyring().get_password(self._service, name)
        except CredentialStoreUnavailable:
            return None
        except Exception:  # pragma: no cover - backend specific
            log.warning("Could not read credential %s", name)
            return None

    def set(self, name: str, secret: str) -> None:
        self._keyring().set_password(self._service, name, secret)

    def delete(self, name: str) -> None:
        keyring = self._keyring()
        try:
            keyring.delete_password(self._service, name)
        except Exception:  # missing entries are fine
            pass


class MemoryCredentialStore:
    """In-process store used by tests and the self-test mode. Never persisted."""

    def __init__(self) -> None:
        self._values: dict[str, str] = {}

    def available(self) -> bool:
        return True

    def get(self, name: str) -> str | None:
        return self._values.get(name)

    def set(self, name: str, secret: str) -> None:
        self._values[name] = secret

    def delete(self, name: str) -> None:
        self._values.pop(name, None)
