"""DS-04: the sandbox must have no network and must not run as root.

These tests execute real containers, so they are marked ``sandbox`` and skipped when
no Docker daemon is reachable. The point is that every one of these assertions is a
statement about the *default* runtime flags the gate runner uses -- not about a
special-cased invocation.
"""

from __future__ import annotations

import shutil
import subprocess

import pytest
from studio_core.config import load_settings

pytestmark = [pytest.mark.contract, pytest.mark.sandbox]


def _docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        return (
            subprocess.run(
                ["docker", "info"], capture_output=True, timeout=10, check=False
            ).returncode
            == 0
        )
    except (OSError, subprocess.SubprocessError):
        return False


requires_docker = pytest.mark.skipif(not _docker_available(), reason="docker daemon not available")


@pytest.fixture(scope="module")
def cfg():
    return load_settings("studio.config.yaml")


@pytest.fixture(scope="module")
def image(cfg) -> str:
    return cfg.sandbox.image


def _run(image: str, script: str, *, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", "run", "--rm", "--network", "none", image, "-lc", script],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


@requires_docker
def test_config_declares_no_network(cfg) -> None:
    assert cfg.sandbox.network == "none"
    assert cfg.sandbox.driver == "docker"


@requires_docker
def test_dns_is_unreachable(image: str) -> None:
    r = _run(image, "getent hosts pypi.org || echo NO_DNS")
    assert "NO_DNS" in r.stdout, f"DNS resolved inside a --network none sandbox: {r.stdout}"


@requires_docker
def test_raw_tcp_is_unreachable(image: str) -> None:
    script = (
        "timeout 5 bash -c 'echo > /dev/tcp/1.1.1.1/443' 2>/dev/null "
        "&& echo TCP_OPEN || echo TCP_BLOCKED"
    )
    r = _run(image, script)
    assert "TCP_BLOCKED" in r.stdout, f"raw TCP egress was possible: {r.stdout}"


@requires_docker
def test_https_is_unreachable(image: str) -> None:
    script = (
        "timeout 8 curl -sS -o /dev/null https://pypi.org 2>/dev/null "
        "&& echo HTTP_OK || echo HTTP_BLOCKED"
    )
    r = _run(image, script)
    assert "HTTP_BLOCKED" in r.stdout, f"HTTPS egress was possible: {r.stdout}"


@requires_docker
def test_sandbox_does_not_run_as_root(image: str) -> None:
    r = _run(image, "id -u")
    assert r.stdout.strip() == "10001", f"expected non-root uid 10001, got {r.stdout.strip()}"


@requires_docker
def test_required_toolchain_is_present(image: str) -> None:
    """The gate runner shells out to these; a missing one becomes a silent SKIPPED."""
    r = _run(
        image,
        "python3 -V && ruff --version && mypy --version && node -v && git --version",
    )
    assert r.returncode == 0, f"toolchain missing: {r.stderr[-800:]}"
    out = r.stdout
    assert "Python 3.12" in out
    assert "ruff" in out
    assert "mypy" in out
    assert "v22" in out
    assert "git version" in out
