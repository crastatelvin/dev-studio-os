"""Time-sortable identifiers.

A UUIDv7 (or ULID) sorts lexicographically by creation time, which keeps primary keys
index-friendly and lets the CLI show tickets in the order they arrived without relying
on a timestamp column.
"""

from __future__ import annotations

import os
import time

_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def _base32(value: int, length: int) -> str:
    out = []
    for _ in range(length):
        out.append(_CROCKFORD[value & 0x1F])
        value >>= 5
    return "".join(reversed(out))


def ulid(*, at: float | None = None) -> str:
    """Generate a ULID: 48-bit millisecond timestamp + 80 bits of randomness.

    Implemented locally instead of using :func:`uuid.uuid7` because that function only
    exists from Python 3.14 and this project supports 3.12.
    """
    millis = int((time.time() if at is None else at) * 1000) & ((1 << 48) - 1)
    randomness = int.from_bytes(os.urandom(10), "big")
    return _base32(millis, 10) + _base32(randomness, 16)


def ulid_time(value: str) -> float:
    """Recover the millisecond timestamp encoded in a ULID (seconds, float)."""
    millis = 0
    for ch in value[:10]:
        millis = (millis << 5) | _CROCKFORD.index(ch)
    return millis / 1000.0


def new_id() -> str:
    """Primary-key generator used by every table."""
    return ulid()
