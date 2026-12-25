"""Thin, safe wrappers around the git CLI.

Everything the studio does to a repository goes through this module so that the set
of permitted git operations is auditable in one place. Argument lists are always
passed as sequences -- never through a shell -- so a branch name from a ticket cannot
become a command injection.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

from studio_core.errors import StudioError


class GitError(StudioError):
    """A git command failed. The stderr tail is preserved for the audit record."""

    code = "studio.git"

    def __init__(self, argv: list[str], returncode: int, stderr: str) -> None:
        self.argv = argv
        self.returncode = returncode
        self.stderr = stderr
        super().__init__(f"git failed ({returncode}): {' '.join(argv)}: {stderr.strip()[-500:]}")


@dataclass(frozen=True, slots=True)
class GitResult:
    stdout: str
    stderr: str
    returncode: int

    @property
    def ok(self) -> bool:
        return self.returncode == 0


def run_git(
    cwd: Path,
    *args: str,
    check: bool = True,
    timeout: float = 120.0,
    env: dict[str, str] | None = None,
) -> GitResult:
    """Run one git command in ``cwd``.

    ``GIT_TERMINAL_PROMPT=0`` is forced so a credential prompt can never hang the
    orchestrator, and ``GIT_CONFIG_NOSYSTEM`` keeps host-level config from changing
    behaviour between machines.
    """
    argv = ["git", *args]
    environ = {
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_ASKPASS": "true",
        "GIT_CONFIG_NOSYSTEM": "1",
        "LC_ALL": "C",
    }
    if env:
        environ.update(env)
    try:
        # Safe: ``argv`` is a list, so no shell parses it and a branch name such as
        # ``x; rm -rf /`` stays a single argument. Never add shell=True here.
        proc = subprocess.run(  # noqa: S603 - fixed "git" argv, never a shell string
            argv,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            env={**__import__("os").environ, **environ},
        )
    except subprocess.TimeoutExpired as exc:
        raise GitError(argv, -1, f"timed out after {timeout}s") from exc
    result = GitResult(stdout=proc.stdout, stderr=proc.stderr, returncode=proc.returncode)
    if check and not result.ok:
        raise GitError(argv, result.returncode, result.stderr)
    return result


def rev_parse(cwd: Path, rev: str = "HEAD") -> str:
    """Resolve a revision to a full object id."""
    return run_git(cwd, "rev-parse", rev).stdout.strip()


def current_branch(cwd: Path) -> str:
    r = run_git(cwd, "rev-parse", "--abbrev-ref", "HEAD", check=False)
    return r.stdout.strip() or "HEAD"


def default_branch(cwd: Path) -> str:
    """Best-effort detection of the repository's default branch."""
    r = run_git(cwd, "symbolic-ref", "refs/remotes/origin/HEAD", check=False)
    if r.ok and "/" in r.stdout:
        return r.stdout.strip().rsplit("/", 1)[-1]
    for candidate in ("main", "master"):
        if run_git(cwd, "rev-parse", "--verify", candidate, check=False).ok:
            return candidate
    return "main"


def is_clean(cwd: Path) -> bool:
    """True when the working tree has no staged or unstaged changes."""
    return run_git(cwd, "status", "--porcelain").stdout.strip() == ""


def diff_stat(cwd: Path, base: str) -> str:
    return run_git(cwd, "diff", "--stat", f"{base}...HEAD").stdout


def diff_text(cwd: Path, base: str) -> str:
    """The full unified diff between ``base`` and the working tree."""
    return run_git(cwd, "diff", "--no-color", base).stdout


def changed_files(cwd: Path, base: str) -> list[str]:
    """Files differing from ``base``, including untracked ones.

    Untracked files matter: a Builder that creates a brand-new module and never stages
    it would otherwise look like it changed nothing.
    """
    tracked = run_git(cwd, "diff", "--name-only", base).stdout.splitlines()
    untracked = run_git(cwd, "ls-files", "--others", "--exclude-standard").stdout.splitlines()
    return sorted({p for p in (*tracked, *untracked) if p.strip()})


def numstat(cwd: Path, base: str) -> tuple[int, int]:
    """``(added, deleted)`` line counts against ``base``, for the appetite cap.

    Untracked files are counted too. ``git diff`` alone ignores them, so a Builder that
    writes a brand-new module and never stages it would register zero changed lines and
    slip past ``max_diff_lines`` -- exactly the case the cap exists to catch.
    """
    added = deleted = 0
    for line in run_git(cwd, "diff", "--numstat", base).stdout.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        a, d = parts[0], parts[1]
        if a.isdigit():
            added += int(a)
        if d.isdigit():
            deleted += int(d)

    for rel in run_git(cwd, "ls-files", "--others", "--exclude-standard").stdout.splitlines():
        rel = rel.strip()
        if not rel:
            continue
        target = cwd / rel
        if not target.is_file():
            continue
        try:
            rel_text = target.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        added += len(rel_text.splitlines())
    return added, deleted


def apply_three_way(cwd: Path, patch_path: Path) -> GitResult:
    """Apply a patch with 3-way merge so an offset hunk still lands."""
    return run_git(cwd, "apply", "--3way", "--whitespace=nowarn", str(patch_path), check=False)


def commit_all(cwd: Path, message: str) -> str:
    """Stage everything and create a commit; returns the new commit id."""
    run_git(cwd, "add", "-A")
    run_git(cwd, "commit", "--no-verify", "-m", message)
    return rev_parse(cwd)


def stash_push(cwd: Path) -> bool:
    """Stash uncommitted work. Returns True when something was stashed."""
    if is_clean(cwd):
        return False
    run_git(cwd, "stash", "push", "--include-untracked", "-m", "studio-autostash")
    return True


def stash_pop(cwd: Path) -> None:
    run_git(cwd, "stash", "pop", check=False)
