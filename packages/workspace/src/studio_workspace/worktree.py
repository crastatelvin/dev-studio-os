"""Isolated worktrees: one per ticket, one branch, no shared mutable state.

A ticket's worktree is the only place its Builder is allowed to write. Two tickets
never share one, which is what makes parallel building safe: the filesystem, not a
convention, provides the isolation.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from studio_core.errors import ConflictError, NotFoundError

from studio_workspace.git import (
    changed_files,
    commit_all,
    default_branch,
    diff_text,
    is_clean,
    numstat,
    rev_parse,
    run_git,
)


@dataclass(frozen=True, slots=True)
class Worktree:
    """A ticket's private checkout."""

    ticket_id: str
    path: Path
    branch: str
    base_commit: str

    def exists(self) -> bool:
        return self.path.joinpath(".git").exists()

    def changed_files(self) -> list[str]:
        return changed_files(self.path, self.base_commit)

    def diff(self) -> str:
        return diff_text(self.path, self.base_commit)

    def numstat(self) -> tuple[int, int]:
        return numstat(self.path, self.base_commit)

    def head(self) -> str:
        return rev_parse(self.path)

    def commit(self, message: str) -> str:
        return commit_all(self.path, message)


def branch_name(ticket_id: str) -> str:
    """Deterministic branch per ticket, so a restart can always find it again."""
    return f"studio/{ticket_id}"


def worktree_path(root: Path, ticket_id: str) -> Path:
    return root / ticket_id


class WorktreeManager:
    """Creates, lists, and removes ticket worktrees for one repository."""

    def __init__(self, repo_path: Path, root: Path) -> None:
        self.repo_path = repo_path.resolve()
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    # --- lifecycle ---------------------------------------------------------

    def create(self, ticket_id: str, *, base_commit: str | None = None) -> Worktree:
        """Create (or recover) a worktree for ``ticket_id``.

        Idempotent by design: if the branch and directory already exist, the existing
        worktree is returned. A restart mid-build must not orphan a half-finished
        checkout.
        """
        path = worktree_path(self.root, ticket_id)
        branch = branch_name(ticket_id)
        base = base_commit or rev_parse(self.repo_path, default_branch(self.repo_path))

        existing = self.get(ticket_id)
        if existing is not None:
            return existing

        if path.exists():
            # A directory with no git metadata is debris from a crashed run.
            if (path / ".git").exists():
                shutil.rmtree(path, ignore_errors=True)
            else:
                raise ConflictError(
                    f"worktree path exists and is not a git checkout: {path}",
                    ticket_id=ticket_id,
                )

        # Record the base commit beside the worktree. Without this, a resume would
        # have to guess the base and would default to HEAD -- making the ticket's diff
        # look empty and letting a Builder "pass" with no changes at all.
        base_file = self.root / f".{ticket_id}.base"

        branch_exists = run_git(self.repo_path, "rev-parse", "--verify", branch, check=False).ok
        if branch_exists:
            run_git(self.repo_path, "worktree", "add", str(path), branch)
        else:
            run_git(
                self.repo_path,
                "worktree",
                "add",
                "-b",
                branch,
                str(path),
                base,
            )

        # Only record the base on first creation. A recovering branch keeps the fork
        # point it was actually built from, which is what its diff must be measured
        # against -- rewriting it here would silently shrink the review diff.
        if not base_file.exists():
            base_file.write_text(base + "\n")
        else:
            base = base_file.read_text().strip() or base
        return Worktree(ticket_id=ticket_id, path=path, branch=branch, base_commit=base)

    def get(self, ticket_id: str) -> Worktree | None:
        """Return the worktree if it is registered with git, else ``None``."""
        path = worktree_path(self.root, ticket_id)
        listing = run_git(self.repo_path, "worktree", "list", "--porcelain").stdout
        registered = False
        for block in listing.split("\n\n"):
            if f"worktree {path}" in block:
                registered = True
                break
        if not registered:
            return None
        base_file = self.root / f".{ticket_id}.base"
        if not base_file.exists():
            # Registered worktree with no recorded base: treat its fork point as base.
            merge_base = run_git(
                path, "merge-base", "HEAD", default_branch(self.repo_path), check=False
            )
            base = merge_base.stdout.strip() if merge_base.ok else rev_parse(path)
            base_file.write_text(base + "\n")
        base = base_file.read_text().strip()
        return Worktree(
            ticket_id=ticket_id,
            path=path,
            branch=branch_name(ticket_id),
            base_commit=base,
        )

    def require(self, ticket_id: str) -> Worktree:
        wt = self.get(ticket_id)
        if wt is None:
            raise NotFoundError(f"no worktree for ticket {ticket_id}", ticket_id=ticket_id)
        return wt

    def remove(self, ticket_id: str, *, delete_branch: bool = True) -> None:
        """Tear down a worktree. Never deletes the branch of a merged ticket."""
        path = worktree_path(self.root, ticket_id)
        run_git(self.repo_path, "worktree", "remove", "--force", str(path), check=False)
        if path.exists():
            shutil.rmtree(path, ignore_errors=True)
        run_git(self.repo_path, "worktree", "prune", check=False)
        if delete_branch:
            branch = branch_name(ticket_id)
            run_git(self.repo_path, "branch", "-D", branch, check=False)

    def list(self) -> list[str]:
        """Ticket ids with a live worktree."""
        listing = run_git(self.repo_path, "worktree", "list", "--porcelain").stdout
        out: list[str] = []
        root = str(self.root)
        for block in listing.split("\n\n"):
            for line in block.splitlines():
                if line.startswith("worktree ") and line[9:].startswith(root):
                    rel = line[9:][len(root) :].strip("/")
                    if rel:
                        out.append(rel)
        return sorted(out)

    def stash_into(self, ticket_id: str, target: Path) -> bool:
        """Move uncommitted work out of a worktree before recycling it."""
        wt = self.require(ticket_id)
        if is_clean(wt.path):
            return False
        patch = wt.diff()
        if patch.strip():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(patch)
            return True
        return False

    def is_clean(self, ticket_id: str) -> bool:
        return is_clean(self.require(ticket_id).path)


__all__ = [
    "Worktree",
    "WorktreeManager",
    "branch_name",
    "worktree_path",
]
