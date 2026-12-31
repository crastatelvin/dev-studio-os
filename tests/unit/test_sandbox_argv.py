"""The sandbox's containment is a property of its argv, asserted without Docker.

The behavioural tests in ``tests/contract/test_gate_runner.py`` are the real proof that a
container is isolated, but they are skipped wherever no daemon is available -- so on a
developer machine or a CI runner without Docker, nothing at all checks the hardening. The
docstring on ``DockerRunner`` made a detailed security claim that only a human reading it
could verify. These tests turn that claim into assertions that run everywhere.

Every flag here was already present when this was written. The point is that removing one
now fails a test instead of quietly widening the sandbox.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from studio_core.config import SandboxConfig
from studio_core.errors import SandboxError
from studio_evals.gate import DockerRunner, FirecrackerRunner, make_sandbox_runner


def _argv(tmp_path: Path, **overrides: object) -> list[str]:
    config = SandboxConfig(**{"network": "none", **overrides})
    runner = DockerRunner(config=config, worktree=tmp_path)
    return runner._argv("echo hi")


def _pairs(argv: list[str], flag: str) -> list[str]:
    """Values of every ``flag value`` occurrence, in order."""
    return [argv[i + 1] for i, token in enumerate(argv) if token == flag and i + 1 < len(argv)]


def test_network_is_disabled(tmp_path: Path) -> None:
    """DS-04: a networked sandbox lets a compromised build phone home."""
    assert _pairs(_argv(tmp_path), "--network") == ["none"]


def test_capabilities_are_dropped(tmp_path: Path) -> None:
    assert "ALL" in _pairs(_argv(tmp_path), "--cap-drop")


def test_privilege_escalation_is_blocked(tmp_path: Path) -> None:
    assert "no-new-privileges" in _pairs(_argv(tmp_path), "--security-opt")


def test_root_filesystem_is_read_only(tmp_path: Path) -> None:
    argv = _argv(tmp_path)
    assert "--read-only" in argv
    # The only writable path in the container is an in-memory tmpfs.
    assert any(value.startswith("/tmp:") for value in _pairs(argv, "--tmpfs"))


def test_resources_are_capped(tmp_path: Path) -> None:
    """Unbounded memory, CPU or PIDs lets one bad build take down the host."""
    argv = _argv(tmp_path)
    assert _pairs(argv, "--memory")
    assert _pairs(argv, "--cpus")
    assert _pairs(argv, "--pids-limit")


def test_worktree_is_the_only_writable_host_mount(tmp_path: Path) -> None:
    """A second read-write mount would be a way out of the worktree."""
    argv = _argv(tmp_path)
    mounts = _pairs(argv, "-v")
    writable = [m for m in mounts if m.endswith(":rw")]
    assert len(writable) == 1
    assert writable[0].startswith(str(tmp_path.resolve()))


def test_container_starts_in_the_worktree(tmp_path: Path) -> None:
    argv = _argv(tmp_path)
    assert _pairs(argv, "-w") == ["/work"]
    # HOME must point at writable space: every tool that caches touches it.
    assert any(value.startswith("HOME=") for value in _pairs(argv, "-e"))


def test_missing_seccomp_profile_refuses_to_run(tmp_path: Path) -> None:
    """A requested profile that cannot be loaded must stop the run, not downgrade it."""
    with pytest.raises(FileNotFoundError, match="seccomp profile not found"):
        _argv(tmp_path, seccomp_profile=str(tmp_path / "nope.json"))


def test_configured_seccomp_profile_is_passed_absolutely(tmp_path: Path) -> None:
    """Docker resolves a relative profile against the daemon's cwd, not the caller's."""
    profile = tmp_path / "seccomp.json"
    profile.write_text("{}")
    argv = _argv(tmp_path, seccomp_profile=str(profile))
    assert f"seccomp={profile.resolve()}" in _pairs(argv, "--security-opt")


def test_network_cannot_be_configured_away(tmp_path: Path) -> None:
    """DS-04 is enforced at the config layer, before argv is ever built."""
    with pytest.raises(ValueError, match="network must be 'none'"):
        SandboxConfig(network="bridge")


def test_runsc_driver_selects_gvisor_runtime_with_same_hardening(tmp_path: Path) -> None:
    runner = DockerRunner(config=SandboxConfig(driver="runsc", network="none"), worktree=tmp_path)
    argv = runner._argv("echo hi")
    assert "runsc" in _pairs(argv, "--runtime")
    assert _pairs(argv, "--network") == ["none"]
    assert "ALL" in _pairs(argv, "--cap-drop")


def test_factory_returns_configured_driver(tmp_path: Path) -> None:
    docker = make_sandbox_runner(SandboxConfig(network="none"), tmp_path)
    assert isinstance(docker, DockerRunner)
    runsc = make_sandbox_runner(SandboxConfig(driver="runsc", network="none"), tmp_path)
    assert isinstance(runsc, DockerRunner) and runsc.config.driver == "runsc"
    firecracker = make_sandbox_runner(
        SandboxConfig(
            driver="firecracker",
            network="none",
            firecracker_kernel="/tmp/vmlinux",
            firecracker_rootfs="/tmp/rootfs.ext4",
            firecracker_snapshot="/tmp/warm.snap",
        ),
        tmp_path,
    )
    assert isinstance(firecracker, FirecrackerRunner)


def test_firecracker_vm_has_no_network_interface_and_can_restore_snapshot(tmp_path: Path) -> None:
    runner = FirecrackerRunner(
        config=SandboxConfig(
            driver="firecracker",
            network="none",
            firecracker_kernel="/tmp/vmlinux",
            firecracker_rootfs="/tmp/rootfs.ext4",
            firecracker_snapshot="/tmp/warm.snap",
        ),
        worktree=tmp_path,
    )
    argv = runner._argv("echo hi")
    assert argv[0] == "firecracker"
    assert "--restore-from-snapshot" in argv
    config_path = Path(argv[argv.index("--config-file") + 1])
    vm_config = json.loads(config_path.read_text())
    assert "network-interfaces" not in vm_config
    assert vm_config["machine-config"]["smt"] is False


def test_firecracker_refuses_to_start_without_kernel_and_rootfs(tmp_path: Path) -> None:
    runner = FirecrackerRunner(
        config=SandboxConfig(driver="firecracker", network="none"), worktree=tmp_path
    )
    with pytest.raises(SandboxError, match="requires"):
        runner._argv("echo hi")


def test_unknown_driver_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SandboxError, match="no runner implementation"):
        make_sandbox_runner(SandboxConfig(driver="none", network="none"), tmp_path)
