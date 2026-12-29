"""Worktree isolation, tested against a real throwaway git repository.

These are not mocks: the whole point of the worktree manager is that the filesystem
provides isolation, so the test has to exercise the real thing.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from studio_core.errors import ConflictError, NotFoundError
from studio_workspace.git import (
    changed_files,
    is_clean,
    numstat,
    rev_parse,
    run_git,
)
from studio_workspace.worktree import WorktreeManager, branch_name


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=str(cwd), capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    """A repository with one commit on ``main``."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "studio@example.invalid")
    _git(root, "config", "user.name", "Studio Test")
    (root / "README.md").write_text("# repo\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    return root


@pytest.fixture()
def manager(repo: Path, tmp_path: Path) -> WorktreeManager:
    return WorktreeManager(repo_path=repo, root=tmp_path / "worktrees")


@pytest.mark.unit
def test_create_gives_an_isolated_checkout(manager: WorktreeManager, repo: Path) -> None:
    wt = manager.create("t1")
    assert (wt.path / "README.md").exists()
    assert not (repo / "NEWFILE").exists()

    # Writing in the worktree must not touch the parent repository.
    (wt.path / "NEWFILE").write_text("hello\n")
    assert not (repo / "NEWFILE").exists()


@pytest.mark.unit
def test_two_tickets_get_separate_worktrees(manager: WorktreeManager) -> None:
    a = manager.create("t1")
    b = manager.create("t2")
    assert a.path != b.path
    assert a.branch != b.branch
    (a.path / "only-in-a.txt").write_text("a\n")
    assert not (b.path / "only-in-a.txt").exists()


@pytest.mark.unit
def test_create_is_idempotent(manager: WorktreeManager) -> None:
    first = manager.create("t1")
    (first.path / "work.txt").write_text("in progress\n")
    again = manager.create("t1")
    # Recovery must not wipe in-flight work; that would lose a Builder's edit.
    assert again.path == first.path
    assert (again.path / "work.txt").exists()


@pytest.mark.unit
def test_base_commit_survives_recovery(manager: WorktreeManager, repo: Path) -> None:
    wt = manager.create("t1")
    base = wt.base_commit
    assert base == rev_parse(repo)

    (wt.path / "a.txt").write_text("one\n")
    wt.commit("add a")

    recovered = manager.get("t1")
    assert recovered is not None
    # The base must still be the fork point, not the ticket's own new commit.
    assert recovered.base_commit == base
    assert recovered.changed_files() == ["a.txt"]


@pytest.mark.unit
def test_changed_files_includes_untracked(manager: WorktreeManager) -> None:
    wt = manager.create("t1")
    (wt.path / "brand_new.py").write_text("x = 1\n")
    # An untracked file is a real change; a Builder that forgets to `git add` must not
    # be reported as having changed nothing.
    assert "brand_new.py" in wt.changed_files()


@pytest.mark.unit
def test_diff_and_numstat_reflect_edits(manager: WorktreeManager) -> None:
    wt = manager.create("t1")
    (wt.path / "README.md").write_text("# repo\n\nadded line\n")
    added, deleted = wt.numstat()
    # A trailing newline counts as one added line in git numstat.
    assert added == 2
    assert deleted == 0
    assert "+added line" in wt.diff()


@pytest.mark.unit
def test_clean_worktree_reports_clean(manager: WorktreeManager) -> None:
    wt = manager.create("t1")
    assert is_clean(wt.path)
    (wt.path / "x.txt").write_text("x\n")
    assert not is_clean(wt.path)


@pytest.mark.unit
def test_remove_deletes_directory_and_branch(manager: WorktreeManager, repo: Path) -> None:
    wt = manager.create("t1")
    path, branch = wt.path, wt.branch
    manager.remove("t1")
    assert not path.exists()
    assert not run_git(repo, "rev-parse", "--verify", branch, check=False).ok


@pytest.mark.unit
def test_remove_keeps_branch_when_asked(manager: WorktreeManager, repo: Path) -> None:
    wt = manager.create("t1")
    manager.remove("t1", delete_branch=False)
    assert run_git(repo, "rev-parse", "--verify", wt.branch, check=False).ok


@pytest.mark.unit
def test_missing_worktree_raises(manager: WorktreeManager) -> None:
    with pytest.raises(NotFoundError):
        manager.require("nope")


@pytest.mark.unit
def test_occupied_path_is_a_conflict(manager: WorktreeManager) -> None:
    # A stray directory (debris from a crashed run) must not be silently clobbered.
    debris = manager.root / "t1"
    debris.mkdir(parents=True)
    (debris / "stray.txt").write_text("do not delete me\n")
    with pytest.raises(ConflictError):
        manager.create("t1")


@pytest.mark.unit
def test_list_returns_live_worktrees(manager: WorktreeManager) -> None:
    manager.create("t1")
    manager.create("t2")
    assert manager.list() == ["t1", "t2"]


@pytest.mark.unit
def test_branch_name_is_deterministic() -> None:
    assert branch_name("abc123") == "studio/abc123"
    assert branch_name("abc123") == branch_name("abc123")


@pytest.mark.unit
def test_ticket_id_that_prefixes_another_is_not_confused(
    manager: WorktreeManager,
) -> None:
    """``t1`` and ``t10`` are different tickets; a substring match says otherwise.

    Registration used to be tested with ``f"worktree {path}" in block``, so looking up
    ``t1`` found ``t10``'s block and returned the wrong worktree -- which would have let
    one ticket's Builder read and write another ticket's checkout.
    """
    first = manager.create("t1")
    second = manager.create("t10")
    assert first.path != second.path

    assert manager.get("t1") is not None
    assert manager.get("t1").path == first.path
    assert manager.get("t10").path == second.path
    assert manager.list() == ["t1", "t10"]


@pytest.mark.unit
def test_list_ignores_a_sibling_directory_sharing_the_root_prefix(
    repo: Path, tmp_path: Path
) -> None:
    """A path under ``worktrees2`` must not be listed under ``worktrees``.

    The old prefix comparison (``line[9:].startswith(root)``) reported
    ``/tmp/worktrees2/x`` as ticket ``2/x`` of ``/tmp/worktrees``.
    """
    root = tmp_path / "worktrees"
    sibling = tmp_path / "worktrees2"
    manager = WorktreeManager(repo_path=repo, root=root)
    manager.create("t1")

    run_git(repo, "worktree", "add", "-q", "-b", "other", str(sibling / "x"), "main")
    assert manager.list() == ["t1"]


@pytest.mark.unit
def test_create_never_destroys_an_existing_checkout(manager: WorktreeManager, repo: Path) -> None:
    """A real checkout at the target path is refused, not deleted.

    The old condition was inverted: a directory *with* ``.git`` was removed, which threw
    away a checkout and any uncommitted work in it, while a directory *without* ``.git``
    raised. Losing a Builder's in-flight work is unrecoverable, so the fix refuses
    everything that is already there rather than deciding what looks safe to delete.
    """
    wt = manager.create("t1")
    uncommitted = wt.path / "in-flight.txt"
    uncommitted.write_text("not yet committed\n")

    # Forget the git registration but keep the directory: exactly the shape of a
    # worktree that a crashed run or a manual `git worktree prune` left behind.
    run_git(repo, "worktree", "remove", "--force", str(wt.path), check=False)
    if not wt.path.exists():
        wt.path.mkdir(parents=True)
        (wt.path / ".git").write_text("gitdir: somewhere\n")
    uncommitted.write_text("not yet committed\n")

    with pytest.raises(ConflictError):
        manager.create("t1")
    # The point of refusing is that the work is still on disk.
    assert uncommitted.read_text() == "not yet committed\n"


@pytest.mark.unit
def test_debris_directory_is_refused_and_left_intact(manager: WorktreeManager) -> None:
    """Debris is not silently reclaimed; it is reported so an operator can decide."""
    debris = manager.root / "t1"
    debris.mkdir(parents=True)
    (debris / "stray.txt").write_text("left behind\n")

    with pytest.raises(ConflictError, match="remove it by hand"):
        manager.create("t1")
    assert (debris / "stray.txt").read_text() == "left behind\n"


@pytest.mark.unit
def test_unmerged_branch_survives_removal(manager: WorktreeManager, repo: Path) -> None:
    """Teardown must not throw away the only copy of an unmerged ticket's work.

    ``remove()`` deleted the branch unconditionally while its docstring promised never
    to delete a merged ticket's branch. Losing an unmerged branch loses the work.
    """
    wt = manager.create("t1")
    (wt.path / "work.txt").write_text("valuable\n")
    wt.commit("work worth keeping")

    manager.remove("t1")  # default call: no explicit keep request
    assert run_git(repo, "rev-parse", "--verify", wt.branch, check=False).ok


@pytest.mark.unit
def test_merged_branch_is_deleted_on_removal(manager: WorktreeManager, repo: Path) -> None:
    """Once the work is merged, the branch is redundant and should be cleaned up."""
    wt = manager.create("t1")
    (wt.path / "work.txt").write_text("valuable\n")
    wt.commit("work worth keeping")

    # Merge the branch into main, then tear down.
    _git(repo, "merge", "--no-ff", "-m", "merge t1", wt.branch)
    manager.remove("t1")
    assert not run_git(repo, "rev-parse", "--verify", wt.branch, check=False).ok


@pytest.mark.unit
def test_stash_into_captures_uncommitted_work(manager: WorktreeManager, tmp_path: Path) -> None:
    wt = manager.create("t1")
    (wt.path / "README.md").write_text("# repo\n\nwork in flight\n")
    target = tmp_path / "saved.patch"
    assert manager.stash_into("t1", target) is True
    assert "+work in flight" in target.read_text()

    manager.create("t2")
    assert manager.stash_into("t2", tmp_path / "noop.patch") is False


@pytest.mark.unit
def test_changed_files_helper_matches_manager(repo: Path) -> None:
    wt_dir = repo / "side"
    run_git(repo, "worktree", "add", "-q", "-b", "side", str(wt_dir), "main")
    (wt_dir / "new.txt").write_text("n\n")
    assert changed_files(wt_dir, "main") == ["new.txt"]
    assert numstat(wt_dir, "main") == (1, 0)
