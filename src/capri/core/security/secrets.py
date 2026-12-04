"""Detect and redact credentials so they never reach memory, logs or model context."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class SecretMatch:
    kind: str
    start: int
    end: int


_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (kind, re.compile(pattern))
    for kind, pattern in (
        ("private_key", r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP |ENCRYPTED )?PRIVATE KEY-----"),
        ("anthropic_key", r"\bsk-ant-[A-Za-z0-9_\-]{20,}"),
        ("openai_key", r"\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_\-]{20,}"),
        ("github_token", r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{40,}"),
        ("aws_access_key", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
        ("google_api_key", r"\bAIza[0-9A-Za-z\-_]{35}\b"),
        ("slack_token", r"\bxox[abposr]-[A-Za-z0-9-]{10,}"),
        ("jwt", r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"),
        ("bearer_token", r"(?i)\bbearer\s+[A-Za-z0-9\-._~+/]{20,}=*"),
        (
            "password_statement",
            r"(?i)\b(?:password|passcode|passwd|pwd|pin(?:\s+code|\s+number)?|passphrase|"
            r"security\s+code|cvv|cvc|recovery\s+code)\b\s*(?:is|was|=|:)\s*[^\s\"'}\],]+",
        ),
        (
            "key_assignment",
            r"(?i)\b(?:api[_\s-]?key|secret[_\s-]?key|access[_\s-]?token|auth[_\s-]?token|"
            r"client[_\s-]?secret|private[_\s-]?key)\b\s*(?:is|=|:)\s*[^\s\"'}\],]{8,}",
        ),
    )
)

_CARD_CANDIDATE = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")


def _luhn_ok(digits: str) -> bool:
    total = 0
    for index, char in enumerate(reversed(digits)):
        number = int(char)
        if index % 2 == 1:
            number *= 2
            if number > 9:
                number -= 9
        total += number
    return total % 10 == 0


def find_secrets(text: str) -> list[SecretMatch]:
    matches: list[SecretMatch] = []
    for kind, pattern in _PATTERNS:
        for match in pattern.finditer(text):
            matches.append(SecretMatch(kind, match.start(), match.end()))
    for match in _CARD_CANDIDATE.finditer(text):
        digits = re.sub(r"\D", "", match.group())
        if 13 <= len(digits) <= 19 and _luhn_ok(digits):
            matches.append(SecretMatch("payment_card", match.start(), match.end()))
    matches.sort(key=lambda m: m.start)
    return matches


def contains_secret(text: str) -> bool:
    return bool(find_secrets(text))


def describe(kind: str) -> str:
    return {
        "private_key": "a private key",
        "anthropic_key": "an API key",
        "openai_key": "an API key",
        "github_token": "an access token",
        "aws_access_key": "an access key",
        "google_api_key": "an API key",
        "slack_token": "an access token",
        "jwt": "an authentication token",
        "bearer_token": "an authentication token",
        "password_statement": "a password or PIN",
        "key_assignment": "a secret key",
        "payment_card": "a payment card number",
    }.get(kind, "a credential")


def redact(text: str, replacement: str = "[REDACTED]") -> str:
    matches = find_secrets(text)
    if not matches:
        return text
    pieces: list[str] = []
    cursor = 0
    for match in matches:
        if match.start < cursor:
            continue
        pieces.append(text[cursor : match.start])
        pieces.append(replacement)
        cursor = match.end
    pieces.append(text[cursor:])
    return "".join(pieces)


def redact_value(value: object) -> object:
    """Recursively redact strings inside JSON-like structures."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {k: redact_value(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [redact_value(v) for v in value]
    return value
