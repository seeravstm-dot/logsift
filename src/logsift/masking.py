"""Replace the parts of a line that are values, not words.

One alternation is scanned once per line. The order matters: a UUID contains
hex runs and an address contains numbers, so the specific shapes come first.
"""

from __future__ import annotations

import re

WILDCARD = "<*>"

_PATTERNS: tuple[tuple[str, str], ...] = (
    ("uuid", r"\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b"),
    ("time", r"\b\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d(?:[.,]\d+)?(?:Z|[+-]\d\d:?\d\d)?"),
    ("email", r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),
    ("ip", r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b"),
    ("hex", r"\b0x[0-9a-fA-F]+\b|\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{8,}\b"),
    ("num", r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?=(?:ms|us|ns|s|m|h|[KMGT]?i?B|%)?(?![\w]))"),
)
_MASK = re.compile("|".join(f"(?P<{name}>{pattern})" for name, pattern in _PATTERNS))


def _replace(match: re.Match[str]) -> str:
    return f"<{match.lastgroup}>"


def mask(text: str) -> str:
    """`took 41ms for 10.0.0.7` becomes `took <num>ms for <ip>`."""
    return _MASK.sub(_replace, text)
