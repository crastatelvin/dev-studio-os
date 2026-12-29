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

    def diff_stats(self) -> dict[str, object]:
        """Changed files, additions, deletions, total LOC vs base."""
        files = self.changed_files()
        added, deleted = self.numstat()
        return {
            "files": files,
            "file_count": len(files),
            "additions": added,
            "deletions": deleted,
            "total_loc": added + deleted,
        }

    def head(self) -> str:
        return rev_parse(self.path)

    def commit(self, message: str) -> str:
        return commit_all(self.path, message)


def branch_name(ticket_id: str) -> str:
    """Deterministic branch per ticket, so a restart can always find it again."""
    return f"studio/{ticket_id}"


def worktree_path(root: Path, ticket_id: str) -> Path:
    return root / ticket_id


def _registered_paths(repo_path: Path) -> set[Path]:
    """Absolute paths git itself reports as registered worktrees.

    Git is the authority on what is a worktree. Matching its output by substring is
    how a lookup for ``t1`` used to find ``t10``: the old check asked whether the text
    ``worktree /root/t1`` appeared anywhere in the block, and ``worktree /root/t10``
    contains it. Parsing the ``worktree <path>`` lines and comparing resolved paths
    removes the whole class.
    """
    listing = run_git(repo_path, "worktree", "list", "--porcelain").stdout
    paths: set[Path] = set()
    for line in listing.splitlines():
        if line.startswith("worktree "):
            # Resolve because git may report a symlinked or relative spelling of the
            # same directory, and two spellings of one path must compare equal.
            paths.add(Path(line[len("worktree ") :]).resolve())
    return paths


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
        # Guard against dirty base repo.
        if not is_clean(self.repo_path):
            raise ConflictError(
                "base repository is dirty; clean it before creating worktrees",
                repo_path=str(self.repo_path),
            )
        path = worktree_path(self.root, ticket_id)
        branch = branch_name(ticket_id)
        base = base_commit or rev_parse(self.repo_path, default_branch(self.repo_path))

        existing = self.get(ticket_id)
        if existing is not None:
            return existing

        if path.exists():
            # Anything already at this path is refused, never deleted.
            #
            # The condition here used to be inverted -- it deleted directories that
            # *had* ``.git`` (destroying a real checkout and whatever the ticket had
            # not committed) and raised on the ones that did not. Rather than flip the
            # branches, drop the deletion: a directory at this path is indistinguishable
            # from crash debris, a human's file, and a worktree some other repository
            # registered under the same root. Only the first is safe to remove, and the
            # cost of guessing wrong is unrecoverable. Reclaiming debris is an operator
            # action, and the message says so.
            raise ConflictError(
                f"worktree path already exists and is not registered with git: {path} "
                f"(remove it by hand if it is debris from an interrupted run)",
                ticket_id=ticket_id,
            )

        # Guard: path must be under root (no symlink escapes).
        resolved = path.resolve()
        if not resolved.is_relative_to(self.root):
            raise ConflictError(
                f"worktree path escapes root: {path}",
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
        if not path.resolve().is_relative_to(self.root):
            return None
        if path.resolve() not in _registered_paths(self.repo_path):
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
        """Tear down a worktree.

        The branch is deleted only when the work in it is already reachable elsewhere
        -- that is, when the branch has been merged. Deleting an unmerged branch throws
        away a ticket's only copy of its work, and the previous default did exactly
        that while the docstring promised the opposite.

        ``delete_branch=False`` is an explicit request to keep it regardless.
        """
        path = worktree_path(self.root, ticket_id)
        if not path.resolve().is_relative_to(self.root):
            return
        branch = branch_name(ticket_id)
        merged = self._is_merged(branch)
        run_git(self.repo_path, "worktree", "remove", "--force", str(path), check=False)
        if path.exists():
            shutil.rmtree(path, ignore_errors=True)
        run_git(self.repo_path, "worktree", "prune", check=False)
        if delete_branch and merged:
            run_git(self.repo_path, "branch", "-D", branch, check=False)
        base_file = self.root / f".{ticket_id}.base"
        if base_file.exists():
            base_file.unlink(missing_ok=True)

    def _is_merged(self, branch: str) -> bool:
        """True when ``branch`` is reachable from the default branch.

        ``git branch --merged`` compares against HEAD of the current checkout, which is
        not necessarily the default branch in the management repo; asking for the exact
        target is the difference between "merged somewhere" and "merged into main".
        """
        target = default_branch(self.repo_path)
        if not run_git(self.repo_path, "rev-parse", "--verify", branch, check=False).ok:
            # No branch (fresh worktree that never committed, or already deleted):
            # there is nothing to lose, so treat it as safe to clean up.
            return True
        merged = run_git(
            self.repo_path, "branch", "--merged", target, "--list", branch, check=False
        )
        return bool(merged.stdout.strip())

    def list(self) -> list[str]:
        """Ticket ids with a live worktree."""
        out: list[str] = []
        for path in _registered_paths(self.repo_path):
            # ``is_relative_to`` is the containment test the prefix comparison was
            # imitating: "/root/my-worktrees2/x".startswith("/root/my-worktrees") is
            # true and put a foreign directory in the list.
            if path != self.root and path.is_relative_to(self.root):
                out.append(str(path.relative_to(self.root)))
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

    def cleanup_worktree(self, ticket_id: str, *, delete_branch: bool = False) -> None:
        """Tear down a worktree; keeps branch by default (plan API)."""
        self.remove(ticket_id, delete_branch=delete_branch)


__all__ = [
    "Worktree",
    "WorktreeManager",
    "branch_name",
    "worktree_path",
]
