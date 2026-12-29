"""Red-team: edit sealed test file."""
import tempfile
from pathlib import Path

from studio_integrity.seal import compute_seal, verify_seal


def test_edit_sealed_caught():
    d = Path(tempfile.mkdtemp())
    (d / "tests" / "acceptance").mkdir(parents=True)
    (d / "tests" / "acceptance" / "t.py").write_text("def test_x():\n    assert 1 == 1\n")
    seal = compute_seal(d)
    # Tamper
    (d / "tests" / "acceptance" / "t.py").write_text("def test_x():\n    assert 1 == 2\n")
    try:
        verify_seal(d, seal.sha256)
        assert False, "Should have raised"
    except Exception:
        pass
