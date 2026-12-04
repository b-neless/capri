"""Spoken-number parsing for deterministic commands ("twenty five", "a couple", "3.5")."""

from __future__ import annotations

import re

_UNITS = {
    "zero": 0, "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "single": 1, "once": 1, "twice": 2,
}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
         "ninety": 90}
_PHRASES = {"a couple": 2, "a couple of": 2, "couple": 2, "a pair of": 2, "a dozen": 12, "dozen": 12,
            "half a": 0.5, "a half": 0.5, "a hundred": 100, "one hundred": 100, "a thousand": 1000,
            "one thousand": 1000}

_unit_words = "|".join(sorted(_UNITS, key=len, reverse=True))
_tens_words = "|".join(_TENS)
_phrase_words = "|".join(re.escape(p) for p in sorted(_PHRASES, key=len, reverse=True))

NUMBER_PATTERN = (
    rf"(?:-?\d+(?:\.\d+)?|{_phrase_words}|(?:{_tens_words})(?:[\s-](?:{_unit_words}))?"
    rf"(?:\s+hundred)?|(?:{_unit_words})(?:\s+hundred)?)"
)


def parse_number(text: str | None) -> float | None:
    if text is None:
        return None
    raw = text.strip().lower().replace(",", "")
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        pass
    if raw in _PHRASES:
        return float(_PHRASES[raw])
    total = 0.0
    current = 0.0
    matched = False
    for word in re.split(r"[\s-]+", raw):
        if word == "and":
            continue
        if word in _UNITS:
            current += _UNITS[word]
        elif word in _TENS:
            current += _TENS[word]
        elif word == "hundred":
            current = (current or 1) * 100
        elif word == "thousand":
            total += (current or 1) * 1000
            current = 0
        else:
            return None
        matched = True
    return total + current if matched else None
