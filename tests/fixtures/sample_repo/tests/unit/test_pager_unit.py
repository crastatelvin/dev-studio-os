"""Unit tests (NOT sealed — Builder may extend these)."""
from sample.pager import page_bounds, page_count


def test_page_count_exact_multiple():
    assert page_count(50, 25) == 2


def test_page_bounds_first_page():
    assert page_bounds(1, 30, 10) == (0, 10)
