"""Glob semantics drive lane routing, sealing and path locks -- they must be exact."""

from __future__ import annotations

import pytest
from studio_core.globs import matches, overlaps, specificity


@pytest.mark.parametrize(
    ("path", "glob", "expected"),
    [
        ("tests/acceptance/test_a.py", "tests/acceptance/**", True),
        ("tests/acceptance/deep/nested/test_a.py", "tests/acceptance/**", True),
        ("tests/unit/test_a.py", "tests/acceptance/**", False),
        ("docs/a.md", "docs/**/*.md", True),
        ("docs/x/y/a.md", "docs/**/*.md", True),
        ("docs/a.rst", "docs/**/*.md", False),
        ("src/a.py", "src/**", True),
        ("src/deep/a.py", "src/**", True),
        ("apps/web/src/main.ts", "apps/**", True),
        ("CHANGELOG.md", "CHANGELOG.md", True),
        ("README.md", "CHANGELOG.md", False),
        ("src/a.py", "src/*.py", True),
        ("src/deep/a.py", "src/*.py", False),
        ("a.py", "?.py", True),
        ("ab.py", "?.py", False),
    ],
)
def test_matches(path: str, glob: str, expected: bool) -> None:
    assert matches(path, glob) is expected


def test_star_does_not_cross_separator() -> None:
    assert not matches("src/deep/x.py", "src/*.py")


def test_double_star_crosses_separators() -> None:
    assert matches("src/deep/nested/x.py", "src/**/x.py")


def test_overlaps_detects_containment() -> None:
    assert overlaps("src/**", "src/a.py")
    assert overlaps("src/a.py", "src/**")


def test_overlaps_rejects_disjoint_trees() -> None:
    assert not overlaps("src/**", "tests/**")
    assert not overlaps("src/**/x.py", "docs/**")


def test_overlaps_is_conservative() -> None:
    # Two broad globs at the same root could collide, so this must say True.
    assert overlaps("src/**/*.py", "src/**")


def test_specificity_ranks_deeper_globs_higher() -> None:
    assert specificity("docs/**/*.md") > specificity("docs/**")
    assert specificity("tests/unit/**") > specificity("tests/**")
