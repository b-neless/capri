"""Counter name normalisation and fuzzy matching.

"my death counter", "Deaths" and "the deaths" all resolve to the key ``death``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

_PREFIX = re.compile(r"^(?:my|the|a|an|our|this|that|those|these)\s+")
_SUFFIX = re.compile(r"\s+(?:counter|counters|count|tracker|total|tally)$")
_NON_WORD = re.compile(r"[^\w\s']+")
_SPACES = re.compile(r"\s+")

GENERIC_REFERENCES = frozenset(
    {"", "counter", "counters", "it", "that", "this", "one", "count", "tracker", "total", "tally", "number"}
)


def display_name(raw: str) -> str:
    """Clean a user-supplied name for display while keeping its capitalisation."""
    text = _NON_WORD.sub(" ", raw)
    text = _SPACES.sub(" ", text).strip(" '")
    if not text:
        return ""
    return text[0].upper() + text[1:]


def singular(word: str) -> str:
    if len(word) <= 3 or word.endswith(("ss", "us", "is")):
        return word
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith(("ches", "shes", "sses", "xes", "zes")):
        return word[:-2]
    if word.endswith("s"):
        return word[:-1]
    return word


def name_key(raw: str) -> str:
    text = _NON_WORD.sub(" ", raw.lower())
    text = text.replace("'s ", " ").replace("'", "")
    text = _SPACES.sub(" ", text).strip()
    previous = None
    while previous != text:
        previous = text
        text = _PREFIX.sub("", text)
        text = _SUFFIX.sub("", text).strip()
    if not text:
        return ""
    words = text.split(" ")
    words[-1] = singular(words[-1])
    return " ".join(words)


def is_generic_reference(raw: str | None) -> bool:
    if raw is None:
        return True
    return name_key(raw) in GENERIC_REFERENCES or raw.strip().lower() in GENERIC_REFERENCES


def best_match(query: str, candidates: Iterable[tuple[int, str]]) -> int | None:
    """Return the id of the unique best candidate for ``query`` or ``None``.

    ``candidates`` are ``(id, name_key)`` pairs.
    """
    key = name_key(query)
    if not key:
        return None
    items = list(candidates)
    exact = [cid for cid, ckey in items if ckey == key]
    if len(exact) == 1:
        return exact[0]
    prefix = [cid for cid, ckey in items if ckey.startswith(key) or key.startswith(ckey)]
    if len(prefix) == 1:
        return prefix[0]
    query_words = set(key.split())
    overlap = [cid for cid, ckey in items if query_words & set(ckey.split())]
    if len(overlap) == 1:
        return overlap[0]
    return None
