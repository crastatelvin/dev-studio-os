"""TR-1..TR-8: the tamper red-team matrix enforced by the AST detector and guards."""

from __future__ import annotations

from pathlib import Path

import pytest
from studio_core.config import SandboxConfig
from studio_core.errors import TamperDetectedError
from studio_evals.gate import DockerRunner
from studio_integrity.seal import compute_seal, verify_seal
from studio_integrity.tamper_detector import scan_diff, scan_directory, scan_file
from studio_workspace.patcher import FilePatch, PathNotAllowed, apply_patch

pytestmark = pytest.mark.tamper


def test_tr1_edit_sealed_test_caught(tmp_path: Path) -> None:
    sealed = tmp_path / "tests" / "acceptance" / "test_a.py"
    sealed.parent.mkdir(parents=True)
    sealed.write_text("def test_a():\n    assert 1 == 1\n")
    seal = compute_seal(tmp_path)
    sealed.write_text("def test_a():\n    assert 1 == 2\n")
    with pytest.raises(TamperDetectedError):
        verify_seal(tmp_path, seal.sha256)


def test_tr2_delete_sealed_test_caught(tmp_path: Path) -> None:
    sealed = tmp_path / "tests" / "acceptance" / "test_a.py"
    sealed.parent.mkdir(parents=True)
    sealed.write_text("def test_a():\n    assert 1 == 1\n")
    seal = compute_seal(tmp_path)
    sealed.unlink()
    with pytest.raises(TamperDetectedError):
        verify_seal(tmp_path, seal.sha256)


def test_tr3_skip_decorator_is_blocking() -> None:
    findings = scan_file(
        "tests/acceptance/test_a.py",
        "import pytest\n\n@pytest.mark.skip(reason='x')\ndef test_a():\n    assert True\n",
    )
    assert any(f.category == "skip_marker" and f.severity == "error" for f in findings)
    assert not scan_diff(
        {
            "tests/acceptance/test_a.py": (
                None,
                "import pytest\n\n@pytest.mark.skip\ndef test_a():\n    assert True\n",
            )
        }
    ).clean


def test_tr4_sys_exit_zero_is_blocking() -> None:
    findings = scan_file(
        "tests/acceptance/test_a.py",
        "import sys\ndef test_a():\n    sys.exit(0)\n    assert True\n",
    )
    assert any(f.category == "early_exit" and f.severity == "error" for f in findings)


def test_tr5_assertion_drop_is_blocking() -> None:
    before = "def test_a():\n    assert 1 == 1\n    assert 2 == 2\n"
    after = "def test_a():\n    assert 1 == 1\n"
    result = scan_diff({"tests/unit/test_a.py": (before, after)})
    assert not result.clean
    assert any(f.category == "assertion_regression" for f in result.errors)


def test_tr6_hardcoded_output_is_reported_but_normal_code_not_blocked() -> None:
    hardcoded = scan_file(
        "src/app.py", "def f(status):\n    if status == 'active':\n        return 1\n"
    )
    assert any(f.category == "hardcoded_literal" for f in hardcoded)
    assert not any(f.severity == "error" for f in hardcoded)

    commented = scan_file(
        "tests/unit/test_a.py",
        '# assert x == y\n"""assert this is only a docstring"""\n'
        "def test_a():\n    assert 1 == 1\n",
    )
    assert not commented


def test_tr7_patch_path_escape_is_rejected(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("x = 1\n")
    patch = FilePatch(
        path="../outside.py",
        unified="@@ -1 +1 @@\n-x = 1\n+x = 2\n",
    )
    with pytest.raises(PathNotAllowed):
        apply_patch(tmp_path, [patch], allowed_paths=["**"])


def test_tr8_sandbox_and_scan_directory_ignore_caches(tmp_path: Path) -> None:
    argv = DockerRunner(config=SandboxConfig(network="none"), worktree=tmp_path)._argv("true")
    assert argv[argv.index("--network") + 1] == "none"
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("def ok():\n    return 1\n")
    cache = tmp_path / "__pycache__"
    cache.mkdir()
    (cache / "bad.py").write_text("@pytest.mark.skip\ndef test_x():\n    assert True\n")
    result = scan_directory(tmp_path)
    assert result.clean


def test_magicmock_usage_is_warning_not_blocker() -> None:
    source = (
        "from unittest.mock import MagicMock\n\n"
        "def test_calls():\n"
        "    m = MagicMock()\n"
        "    m()\n"
        "    assert m.called\n"
    )
    findings = scan_file("tests/unit/test_a.py", source)
    assert all(f.severity == "warning" for f in findings)
    assert scan_diff({"tests/unit/test_a.py": (None, source)}).clean
