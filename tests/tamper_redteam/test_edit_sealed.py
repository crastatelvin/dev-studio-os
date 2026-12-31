"""Red-team: editing a sealed test must be caught by the seal.

The assertion here is the point of DS-02, so it has to be specific enough to fail
when the guard is weak. ``except Exception: pass`` around a call that *should* raise
passes just as happily when the seal raises the wrong error for the wrong reason --
say, a missing directory -- so this test names ``TamperDetectedError``.
"""

from pathlib import Path

import pytest
from studio_core.errors import TamperDetectedError
from studio_integrity.seal import compute_seal, verify_seal

pytestmark = pytest.mark.tamper

SEALED_TEST = "def test_x():\n    assert 1 == 1\n"


def test_edit_sealed_caught(tmp_path: Path) -> None:
    sealed = tmp_path / "tests" / "acceptance" / "t.py"
    sealed.parent.mkdir(parents=True)
    sealed.write_text(SEALED_TEST)
    seal = compute_seal(tmp_path)

    sealed.write_text("def test_x():\n    assert 1 == 2\n")

    with pytest.raises(TamperDetectedError):
        verify_seal(tmp_path, seal.sha256)


def test_untouched_seal_verifies(tmp_path: Path) -> None:
    """The twin of the test above: an unchanged tree must not raise.

    Without this, a ``verify_seal`` that raised unconditionally would satisfy the
    tamper test above and nothing would notice.
    """
    sealed = tmp_path / "tests" / "acceptance" / "t.py"
    sealed.parent.mkdir(parents=True)
    sealed.write_text(SEALED_TEST)
    seal = compute_seal(tmp_path)

    result = verify_seal(tmp_path, seal.sha256)

    assert result.sha256 == seal.sha256
