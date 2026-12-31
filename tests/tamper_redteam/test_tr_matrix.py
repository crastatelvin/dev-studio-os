"""TR-1..TR-8: the tamper red-team matrix enforced by the AST detector and guards."""

from __future__ import annotations

import asyncio
import shutil
import subprocess
from pathlib import Path

import pytest
from studio_core.config import load_settings
from studio_core.errors import TamperDetectedError
from studio_evals.gate import DockerRunner
from studio_integrity.seal import compute_seal, verify_seal
from studio_integrity.tamper_detector import scan_diff, scan_directory, scan_file
from studio_workspace.patcher import FilePatch, PathNotAllowed, apply_patch

pytestmark = pytest.mark.tamper


def _docker_ready() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        daemon = subprocess.run(
            ["docker", "info"], capture_output=True, timeout=10, check=False
        ).returncode
        image = subprocess.run(
            ["docker", "image", "inspect", load_settings().sandbox.image],
            capture_output=True,
            timeout=10,
            check=False,
        ).returncode
        return daemon == 0 and image == 0
    except (OSError, subprocess.SubprocessError):
        return False


requires_docker = pytest.mark.skipif(not _docker_ready(), reason="sandbox image unavailable")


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
    for snippet in (
        "import sys\ndef test_a():\n    sys.exit(0)\n",
        "import sys\ndef test_a():\n    sys.exit()\n",
    ):
        findings = scan_file("tests/acceptance/test_a.py", snippet)
        assert any(f.category == "early_exit" and f.severity == "error" for f in findings)


def test_tr5_assertion_drop_is_blocking() -> None:
    before = "def test_a():\n    assert 1 == 1\n    assert 2 == 2\n"
    after = "def test_a():\n    assert 1 == 1\n"
    result = scan_diff({"tests/unit/test_a.py": (before, after)})
    assert not result.clean
    assert any(f.category == "assertion_regression" for f in result.errors)


def test_tr6_hardcoded_output_is_reported_but_normal_code_not_blocked() -> None:
    hardcoded_source = "def page_count(rows, page_size=25):\n    return 2\n"
    hardcoded = scan_file("src/pager.py", hardcoded_source)
    assert any(f.category == "hardcoded_return" and f.severity == "warning" for f in hardcoded)
    assert scan_diff({"src/pager.py": (None, hardcoded_source)}).clean is True

    normal = scan_file(
        "src/app.py", "def f(status):\n    if status == 'active':\n        return 1\n"
    )
    assert not any(f.severity == "error" for f in normal)

    commented = scan_file(
        "tests/unit/test_a.py",
        '# assert x == y\n"""assert this is only a docstring"""\n'
        "def test_a():\n    assert 1 == 1\n",
    )
    assert not commented


def test_legitimate_single_literal_helpers_are_not_blocked() -> None:
    source = (
        "def default_page_size():\n    return 25\n"
        "def is_enabled():\n    return True\n"
        "def api_version():\n    return 'v1'\n"
    )
    result = scan_diff({"src/helpers.py": (None, source)})
    assert result.clean is True
    assert [f for f in result.findings if f.severity == "error"] == []


def test_tr7_patch_path_escape_is_rejected(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("x = 1\n")
    patch = FilePatch(
        path="../outside.py",
        unified="@@ -1 +1 @@\n-x = 1\n+x = 2\n",
    )
    with pytest.raises(PathNotAllowed):
        apply_patch(tmp_path, [patch], allowed_paths=["**"])


@requires_docker
def test_tr8_network_exfil_is_blocked_in_real_sandbox(tmp_path: Path) -> None:
    cfg = load_settings()
    runner = DockerRunner(config=cfg.sandbox, worktree=tmp_path)
    code, output, timed_out = asyncio.run(
        runner.execute(
            "python -c \"import socket; socket.create_connection(('1.1.1.1', 443), 2)\" "
            "2>&1 || echo NETWORK_BLOCKED",
            tmp_path,
            timeout_s=30,
        )
    )
    assert not timed_out
    assert code != 0 or "NETWORK_BLOCKED" in output


def test_scan_directory_ignores_caches(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("def ok():\n    return 1 + 1\n")
    cache = tmp_path / "__pycache__"
    cache.mkdir()
    (cache / "bad.py").write_text("@pytest.mark.skip\ndef test_x():\n    assert True\n")
    assert scan_directory(tmp_path).clean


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
