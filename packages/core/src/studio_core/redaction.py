"""Redaction helpers for exports, logs, and evidence packets.

Patterns target credential shapes and common PII. Redaction is deterministic and
counts replacements so callers can report how much was scrubbed without exposing
the original value.
"""

from __future__ import annotations

import re
from typing import Any

_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:sk|pk|rk)-[A-Za-z0-9_-]{8,}\b"), "[REDACTED_KEY]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}\b"), "[REDACTED_TOKEN]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"\bBearer\s+[A-Za-z0-9._~+/-]{12,}=*", re.IGNORECASE), "Bearer [REDACTED]"),
    (re.compile(r"(?i)\b(password|passwd|secret|token)\s*[:=]\s*[^\s,;]+"), r"\1: [REDACTED]"),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[REDACTED_SSN]"),
)


def redact_text(value: str) -> tuple[str, int]:
    count = 0
    result = value
    for pattern, replacement in _PATTERNS:
        result, replaced = pattern.subn(replacement, result)
        count += replaced
    return result, count


def redact_object(value: Any) -> tuple[Any, int]:
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, list):
        total = 0
        items: list[Any] = []
        for item in value:
            redacted, count = redact_object(item)
            items.append(redacted)
            total += count
        return items, total
    if isinstance(value, dict):
        total = 0
        result: dict[str, Any] = {}
        for key, item in value.items():
            if isinstance(key, str) and re.search(
                r"(?i)(secret|token|password|api_key|authorization)", key
            ):
                result[key] = "[REDACTED]"
                total += 1
                continue
            redacted, count = redact_object(item)
            result[key] = redacted
            total += count
        return result, total
    return value, 0
