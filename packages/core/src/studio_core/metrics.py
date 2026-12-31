"""Process-level counters that have no database row of their own (D-4.7)."""

from __future__ import annotations

_egress_dropped_total = 0


def record_egress_dropped(count: int = 1) -> None:
    """Record sandbox network attempts dropped by the default-deny boundary."""
    global _egress_dropped_total
    _egress_dropped_total += max(0, count)


def egress_dropped_total() -> int:
    return _egress_dropped_total


def reset_egress_dropped() -> None:
    global _egress_dropped_total
    _egress_dropped_total = 0


__all__ = ["egress_dropped_total", "record_egress_dropped", "reset_egress_dropped"]
