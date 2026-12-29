"""The patch engine is a guard first and a text editor second.

Almost every test here is a rejection. That is deliberate: the interesting property is
not that a correct diff applies, it is that a wrong, stale, sealed, oversized or
escaping one is refused *before* anything is written. A patcher that writes the first
three files of a four-file batch and then fails is worse than one that refuses the
batch, so atomicity is tested directly.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from studio_core.errors import ConflictError
from studio_workspace.patcher import (
    SEALED_DEFAULTS,
    FilePatch,
    PatchRejected,
    PatchTooLarge,
    PathNotAllowed,
    SealedPathWrite,
    SyntaxInvalid,
    apply_patch,
    apply_search_replace,
    parse_search_replace_blocks,
    parse_unified_patch,
)

ALLOWED = ["src/**", "docs/**"]


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    """A real git repo, because paths and symlinks are filesystem facts."""
    root = tmp_path / "wt"
    root.mkdir()
    (root / "src").mkdir()
    (root / "tests").mkdir()
    (root / ".github").mkdir()
    (root / "src" / "app.py").write_text("def add(a, b):\n    return a + b\n")
    (root / "src" / "other.py").write_text("X = 1\n")
    (root / "tests" / "test_app.py").write_text("def test_x():\n    assert True\n")
    (root / "tests" / "acceptance").mkdir()
    (root / "tests" / "acceptance" / "test_spec.py").write_text(
        "def test_contract():\n    assert True\n"
    )
    (root / ".github" / "ci.yml").write_text("on: push\n")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    return root


def _hunk(old: str, new: str, start: int = 1) -> str:
    old_lines = old.count("\n")
    new_lines = new.count("\n")
    header = f"@@ -{start:d},{old_lines:d} +{start:d},{new_lines:d} @@\n"
    body = [header]
    body.extend("-" + ln for ln in old.splitlines(keepends=True))
    body.extend("+" + ln for ln in new.splitlines(keepends=True))
    return "".join(body)


class TestValidPatches:
    def test_unified_hunk_applies(self, repo: Path) -> None:
        old = "def add(a, b):\n    return a + b\n"
        new = "def add(a, b):\n    return b + a\n"
        result = apply_patch(
            repo,
            [FilePatch(path="src/app.py", unified=_hunk(old, new))],
            allowed_paths=ALLOWED,
        )
        assert result.written == ("src/app.py",)
        assert "return b + a" in (repo / "src" / "app.py").read_text()

    def test_search_replace_applies(self, repo: Path) -> None:
        patch = FilePatch(
            path="src/other.py",
            search_replace=(("X = 1", "X = 2"),),
        )
        apply_patch(repo, [patch], allowed_paths=ALLOWED)
        assert (repo / "src" / "other.py").read_text() == "X = 2\n"

    def test_create_and_delete(self, repo: Path) -> None:
        result = apply_patch(
            repo,
            [
                FilePatch(path="src/new.py", unified="+Y = 3\n", create=True),
                FilePatch(path="src/other.py", delete=True),
            ],
            allowed_paths=ALLOWED,
        )
        assert result.created == ("src/new.py",)
        assert result.deleted == ("src/other.py",)
        assert (repo / "src" / "new.py").read_text() == "Y = 3\n"
        assert not (repo / "src" / "other.py").exists()

    def test_dry_run_validates_without_writing(self, repo: Path) -> None:
        before = (repo / "src" / "other.py").read_text()
        result = apply_patch(
            repo,
            [FilePatch(path="src/other.py", search_replace=(("X = 1", "X = 9"),))],
            allowed_paths=ALLOWED,
            dry_run=True,
        )
        assert (repo / "src" / "other.py").read_text() == before
        assert result.files["src/other.py"] == "X = 9\n"


class TestPathGuard:
    def test_traversal_is_rejected(self, repo: Path) -> None:
        with pytest.raises(PathNotAllowed):
            apply_patch(
                repo,
                [FilePatch(path="src/../../etc/passwd", search_replace=(("a", "b"),))],
                allowed_paths=ALLOWED,
            )

    def test_absolute_path_is_rejected(self, repo: Path) -> None:
        with pytest.raises(PathNotAllowed):
            apply_patch(
                repo,
                [FilePatch(path="/etc/passwd", search_replace=(("a", "b"),))],
                allowed_paths=ALLOWED,
            )

    def test_backslash_path_is_rejected(self, repo: Path) -> None:
        """A Windows-style separator could be read differently by git than by us."""
        with pytest.raises(PathNotAllowed):
            apply_patch(
                repo,
                [FilePatch(path="src\\app.py", search_replace=(("a", "b"),))],
                allowed_paths=ALLOWED,
            )

    def test_path_outside_allowed_is_rejected(self, repo: Path) -> None:
        with pytest.raises(PathNotAllowed):
            apply_patch(
                repo,
                [FilePatch(path="src/app.py", search_replace=(("a", "b"),))],
                allowed_paths=["docs/**"],
            )

    def test_no_allowed_paths_means_nothing_is_writable(self, repo: Path) -> None:
        """An empty allowlist must fail closed, not default to unrestricted."""
        with pytest.raises(PathNotAllowed):
            apply_patch(
                repo,
                [FilePatch(path="src/app.py", search_replace=(("a", "b"),))],
                allowed_paths=[],
            )

    def test_symlinked_directory_escape_is_rejected(self, repo: Path) -> None:
        """The path looks relative, but the kernel would follow the link."""
        outside = repo.parent / "outside"
        outside.mkdir()
        (repo / "src" / "link").symlink_to(outside, target_is_directory=True)
        with pytest.raises(PathNotAllowed):
            apply_patch(
                repo,
                [FilePatch(path="src/link/pwn.py", unified="+P = 1\n", create=True)],
                allowed_paths=ALLOWED,
            )
        assert not (outside / "pwn.py").exists(), "nothing may be written through the link"


class TestSealedPaths:
    @pytest.mark.parametrize(
        "path",
        [
            "tests/acceptance/test_spec.py",
            ".github/ci.yml",
            "pyproject.toml",
            "studio.config.yaml",
        ],
    )
    def test_sealed_write_is_rejected(self, repo: Path, path: str) -> None:
        with pytest.raises(SealedPathWrite):
            apply_patch(
                repo,
                [FilePatch(path=path, search_replace=(("a", "b"),))],
                allowed_paths=["**"],
            )

    def test_sealed_wins_over_allowed(self, repo: Path) -> None:
        """A ticket allowed to write ``**`` still cannot edit the sealed acceptance tests.

        Unit tests stay writable on purpose: the Builder writes them as part of the
        change, and the gate that decides a merge is the QA-sealed acceptance tree, not
        whatever test files the Builder could reach.
        """
        with pytest.raises(SealedPathWrite):
            apply_patch(
                repo,
                [
                    FilePatch(
                        path="tests/acceptance/test_spec.py",
                        search_replace=(("assert True", "assert 1"),),
                    )
                ],
                allowed_paths=["**"],
            )

    def test_acceptance_tests_are_sealed_by_default(self) -> None:
        assert "tests/acceptance/**" in SEALED_DEFAULTS
        assert "tests/golden/**" in SEALED_DEFAULTS

    def test_builder_unit_tests_stay_writable(self, repo: Path) -> None:
        """Sealing all of ``tests/`` would stop the Builder writing its own tests."""
        result = apply_patch(
            repo,
            [FilePatch(path="tests/test_own.py", unified="+Z = 1\n", create=True)],
            allowed_paths=["tests/**"],
        )
        assert result.created == ("tests/test_own.py",)

    def test_extra_sealed_globs_are_honoured(self, repo: Path) -> None:
        with pytest.raises(SealedPathWrite):
            apply_patch(
                repo,
                [FilePatch(path="docs/policy.md", unified="+x\n", create=True)],
                allowed_paths=ALLOWED,
                sealed_globs=("docs/policy.md",),
            )


class TestContextFidelity:
    def test_context_mismatch_is_rejected(self, repo: Path) -> None:
        """A stale diff must fail rather than edit the wrong region."""
        stale = _hunk("def add(a, b):\n    return a * b\n", "def add(a, b):\n    return 0\n")
        with pytest.raises(ConflictError):
            apply_patch(
                repo,
                [FilePatch(path="src/app.py", unified=stale)],
                allowed_paths=ALLOWED,
            )
        assert "return a + b" in (repo / "src" / "app.py").read_text()

    def test_ambiguous_search_text_is_rejected(self) -> None:
        with pytest.raises(ConflictError):
            apply_search_replace("x\nx\n", "x", "y")

    def test_missing_search_text_is_rejected(self) -> None:
        with pytest.raises(ConflictError):
            apply_search_replace("abc\n", "zzz", "y")

    def test_replacing_in_a_missing_file_is_rejected(self, repo: Path) -> None:
        with pytest.raises(ConflictError):
            apply_patch(
                repo,
                [FilePatch(path="src/ghost.py", search_replace=(("a", "b"),))],
                allowed_paths=ALLOWED,
            )


class TestSizeCeiling:
    def test_diff_over_the_ceiling_is_rejected(self, repo: Path) -> None:
        body = "".join(f"+LINE_{i} = {i}\n" for i in range(501))
        with pytest.raises(PatchTooLarge):
            apply_patch(
                repo,
                [FilePatch(path="src/big.py", unified=body, create=True)],
                allowed_paths=ALLOWED,
            )
        assert not (repo / "src" / "big.py").exists()

    def test_ceiling_is_configurable_and_counts_across_files(self, repo: Path) -> None:
        patches = [
            FilePatch(path="src/a.py", unified="+A = 1\n", create=True),
            FilePatch(path="src/b.py", unified="+B = 2\n", create=True),
        ]
        with pytest.raises(PatchTooLarge):
            apply_patch(repo, patches, allowed_paths=ALLOWED, max_diff_lines=1)


class TestSyntaxPrecheck:
    def test_invalid_python_is_never_written(self, repo: Path) -> None:
        with pytest.raises(SyntaxInvalid):
            apply_patch(
                repo,
                [FilePatch(path="src/broken.py", unified="+def f(:\n", create=True)],
                allowed_paths=ALLOWED,
            )
        assert not (repo / "src" / "broken.py").exists()

    def test_a_syntax_error_does_not_disturb_earlier_files(self, repo: Path) -> None:
        """Validation precedes writing, so file one is untouched when file two is bad."""
        before = (repo / "src" / "other.py").read_text()
        with pytest.raises(SyntaxInvalid):
            apply_patch(
                repo,
                [
                    FilePatch(path="src/other.py", search_replace=(("X = 1", "X = 2"),)),
                    FilePatch(path="src/broken.py", unified="+def f(:\n", create=True),
                ],
                allowed_paths=ALLOWED,
            )
        assert (repo / "src" / "other.py").read_text() == before

    def test_non_python_files_are_not_parsed(self, repo: Path) -> None:
        apply_patch(
            repo,
            [FilePatch(path="docs/notes.md", unified="+def f(:\n", create=True)],
            allowed_paths=ALLOWED,
        )
        assert (repo / "docs" / "notes.md").read_text() == "def f(:\n"


class TestAtomicity:
    def test_a_late_illegal_path_writes_nothing(self, repo: Path) -> None:
        before = (repo / "src" / "other.py").read_text()
        with pytest.raises(PathNotAllowed):
            apply_patch(
                repo,
                [
                    FilePatch(path="src/other.py", search_replace=(("X = 1", "X = 2"),)),
                    FilePatch(path="secret/leak.py", unified="+y\n", create=True),
                ],
                allowed_paths=ALLOWED,
            )
        assert (repo / "src" / "other.py").read_text() == before


class TestParsing:
    def test_unified_diff_is_split_per_file(self) -> None:
        diff = (
            "--- a/src/app.py\n"
            "+++ b/src/app.py\n"
            "@@ -1,2 +1,2 @@\n"
            " def add(a, b):\n"
            "-    return a + b\n"
            "+    return b + a\n"
            "--- /dev/null\n"
            "+++ b/src/new.py\n"
            "@@ -0,0 +1,1 @@\n"
            "+Y = 3\n"
        )
        patches = parse_unified_patch(diff)
        assert [p.path for p in patches] == ["src/app.py", "src/new.py"]
        assert patches[1].create is True

    def test_search_replace_blocks_are_extracted(self) -> None:
        body = "<<<<<<< SEARCH\nold line\n=======\nnew line\n>>>>>>> REPLACE\n"
        assert parse_search_replace_blocks(body) == [("old line", "new line")]

    def test_unterminated_block_is_rejected(self) -> None:
        with pytest.raises(PatchRejected):
            parse_search_replace_blocks("<<<<<<< SEARCH\nhalf a block\n")

    def test_parsed_diff_round_trips_through_apply(self, repo: Path) -> None:
        diff = (
            "--- a/src/app.py\n"
            "+++ b/src/app.py\n"
            "@@ -1,2 +1,2 @@\n"
            " def add(a, b):\n"
            "-    return a + b\n"
            "+    return a + b + 0\n"
        )
        apply_patch(repo, parse_unified_patch(diff), allowed_paths=ALLOWED)
        assert "a + b + 0" in (repo / "src" / "app.py").read_text()

    def test_unified_hunk_deleting_line_starting_with_minus_minus_applies(
        self, repo: Path
    ) -> None:
        # Seed the file with a line that literally starts with "-- ", then remove it.
        (repo / "src" / "app.py").write_text(
            "def add(a, b):\n    -- note\n    return a + b\n"
        )
        diff = (
            "--- a/src/app.py\n"
            "+++ b/src/app.py\n"
            "@@ -1,3 +1,2 @@\n"
            " def add(a, b):\n"
            "-    -- note\n"
            "     return a + b\n"
        )
        apply_patch(repo, parse_unified_patch(diff), allowed_paths=ALLOWED)
        assert "-- note" not in (repo / "src" / "app.py").read_text()
        assert "return a + b" in (repo / "src" / "app.py").read_text()

    def test_duplicate_path_patches_chain_instead_of_overwrite(self, repo: Path) -> None:
        # Two patches targeting the same path must chain: the second replaces on top of
        # the first's result, not on the original file content read from disk.
        first = _hunk("X = 1\n", "X = 2\n")
        second = _hunk("X = 2\n", "X = 3\n")
        result = apply_patch(
            repo,
            [
                FilePatch(path="src/other.py", unified=first),
                FilePatch(path="src/other.py", unified=second),
            ],
            allowed_paths=ALLOWED,
        )
        # The file is written once per patch (chained), so it appears twice.
        assert result.written == ("src/other.py", "src/other.py")
        assert (repo / "src" / "other.py").read_text() == "X = 3\n"

    def test_dangling_symlink_is_not_written_through(self, repo: Path) -> None:
        # A dangling symlink points outside the worktree; it must be refused rather
        # than treated as a missing file and written through.
        link = repo / "src" / "link.py"
        link.symlink_to("/tmp/does-not-exist-target.py")
        with pytest.raises(PathNotAllowed):
            apply_patch(
                repo,
                [FilePatch(path="src/link.py", unified="+P = 1\n", create=True)],
                allowed_paths=ALLOWED,
            )
        assert not link.exists(), "no file may be created through a dangling symlink"
