"""SEALED ACCEPTANCE TESTS — written by QA_Pre, read-only for Builder."""
import pytest

from sample.pager import page_bounds, page_count


@pytest.mark.parametrize(
    ("rows", "size", "expected"),
    [(0, 25, 0), (1, 25, 1), (25, 25, 1), (26, 25, 2), (100, 25, 4), (101, 25, 5)],
)
def test_page_count_never_drops_partial_page(rows, size, expected):
    assert page_count(rows, size) == expected


def test_page_bounds_cover_last_partial_page():
    start, end = page_bounds(5, 101, 25)
    assert (start, end) == (100, 101)


def test_page_count_rejects_nonpositive_page_size():
    with pytest.raises(ValueError):
        page_count(10, 0)
