"""Pagination helpers.

INTENTIONAL BUG (fixture): `page_count` uses floor division, so a partially
full last page is dropped. The sealed acceptance test proves it.
"""
from __future__ import annotations


def page_count(rows: int, page_size: int = 25) -> int:
    """Return the number of pages needed to show `rows` rows."""
    if page_size <= 0:
        raise ValueError("page_size must be positive")
    return rows // page_size


def page_bounds(page: int, rows: int, page_size: int = 25) -> tuple[int, int]:
    """Return the [start, end) row range for a 1-based page number."""
    if page < 1:
        raise ValueError("page must be >= 1")
    start = (page - 1) * page_size
    return start, min(start + page_size, rows)
