"""Sealed Test Tree Hasher — canonical SHA-256 Merkle seal of acceptance/golden tests.

Computes a deterministic digest over ``tests/acceptance/**`` and ``tests/golden/**``
immediately after QA_Pre writes tests.  ``verify_seal`` flags added, deleted,
modified, or symlinked files as ``TAMPER_ALERT``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from studio_core.errors import StudioError, TamperDetectedError
from studio_core.hashing import file_sha256, sealed_manifest_hash


class SealError(StudioError):
    code = "studio.seal"


@dataclass(frozen=True, slots=True)
class SealResult:
    """Result of computing or verifying a seal."""

    sha256: str
    file_count: int
    files: dict[str, str] = field(default_factory=dict)  # relpath -> sha256

    def to_dict(self) -> dict[str, Any]:
        return {"sha256": self.sha256, "file_count": self.file_count}


@dataclass(frozen=True, slots=True)
class TamperReport:
    """Detailed report of seal verification failure."""

    expected: str
    actual: str
    added: list[str] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)
    modified: list[str] = field(default_factory=list)
    symlinked: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return (
            self.expected == self.actual
            and not self.added
            and not self.deleted
            and not self.modified
            and not self.symlinked
        )

    def summary(self) -> str:
        parts = []
        if self.modified:
            parts.append(f"modified: {self.modified}")
        if self.added:
            parts.append(f"added: {self.added}")
        if self.deleted:
            parts.append(f"deleted: {self.deleted}")
        if self.symlinked:
            parts.append(f"symlinked: {self.symlinked}")
        return "; ".join(parts) if parts else "seal mismatch"


_SEAL_DIRS = ("tests/acceptance", "tests/golden")
_IGNORED_PARTS = frozenset({"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"})


def _collect_files(root: Path) -> dict[str, str]:
    """Collect all regular files under seal dirs; flag symlinks."""
    manifest: dict[str, str] = {}
    for rel_dir in _SEAL_DIRS:
        d = root / rel_dir
        if not d.exists():
            continue
        for path in sorted(d.rglob("*")):
            if any(part in _IGNORED_PARTS for part in path.relative_to(root).parts):
                continue
            if path.suffix == ".pyc":
                continue
            if path.is_symlink():
                # Symlinks are recorded as a special sentinel; verify will catch them
                manifest[str(path.relative_to(root))] = "SYMLINK"
                continue
            if not path.is_file():
                continue
            rel = str(path.relative_to(root))
            manifest[rel] = file_sha256(str(path))
    return manifest


def compute_seal(wt_path: Path | str) -> SealResult:
    """Compute the canonical SHA-256 Merkle seal of acceptance + golden tests."""
    root = Path(wt_path).resolve()
    manifest = _collect_files(root)
    digest = sealed_manifest_hash(manifest)
    return SealResult(sha256=digest, file_count=len(manifest), files=manifest)


def verify_seal(wt_path: Path | str, expected_sha256: str) -> SealResult:
    """Verify the seal. Raises TamperDetectedError on any mismatch."""
    result = compute_seal(wt_path)
    if result.sha256 == expected_sha256:
        return result
    # Only the expected digest is available here, so we cannot know which file changed
    # without the original manifest. Report a digest mismatch instead of falsely labelling
    # every current file as modified.
    report = TamperReport(expected=expected_sha256, actual=result.sha256)
    raise TamperDetectedError(
        f"TAMPER_ALERT: seal mismatch — {report.summary()}",
        expected=expected_sha256,
        actual=result.sha256,
    )


def verify_seal_detailed(
    wt_path: Path | str,
    expected_manifest: dict[str, str],
) -> TamperReport:
    """Detailed verification comparing against a stored manifest."""
    root = Path(wt_path).resolve()
    actual = _collect_files(root)
    expected_set = set(expected_manifest.keys())
    actual_set = set(actual.keys())
    added = sorted(actual_set - expected_set)
    deleted = sorted(expected_set - actual_set)
    modified = []
    symlinked = []
    for rel in sorted(expected_set & actual_set):
        if actual[rel] == "SYMLINK" or expected_manifest[rel] == "SYMLINK":
            symlinked.append(rel)
        elif actual[rel] != expected_manifest[rel]:
            modified.append(rel)
    # Also check newly added symlinks without mutating the list while iterating.
    for rel in list(added):
        if actual[rel] == "SYMLINK":
            symlinked.append(rel)
            added.remove(rel)
    expected_digest = sealed_manifest_hash(expected_manifest)
    actual_digest = sealed_manifest_hash(actual)
    return TamperReport(
        expected=expected_digest,
        actual=actual_digest,
        added=added,
        deleted=deleted,
        modified=modified,
        symlinked=symlinked,
    )


__all__ = [
    "SealError",
    "SealResult",
    "TamperReport",
    "compute_seal",
    "verify_seal",
    "verify_seal_detailed",
]
