"""Diff-first patching with a hard path guard.

A Builder is a language model writing code into someone else's repository. Two things
follow from that. First, it must not be trusted with the filesystem: every path is
checked against the ticket's ``allowed_paths`` and against a sealed set before any
bytes are written, and the check is applied to *paths*, never to model-supplied text
that merely looks like a path. Second, a diff is not applied just because it parses --
context must match the file exactly, so a stale diff fails loudly instead of silently
editing the wrong region.

The guard order matters. Path validation happens for the whole batch before a single
file is touched, so a patch that is illegal in its last hunk leaves the tree unchanged
rather than half-applied.
"""

from __future__ import annotations

import ast
import posixpath
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from studio_core.errors import ConflictError, StudioError
from studio_core.globs import matches_any


class PatchRejected(StudioError):
    """A patch was refused before it could be applied."""

    code = "studio.patch.rejected"


class PathNotAllowed(PatchRejected):
    """The patch reaches outside what this ticket may touch."""

    code = "studio.patch.path_not_allowed"


class SealedPathWrite(PatchRejected):
    """The patch would modify a sealed file (tests, CI, policy)."""

    code = "studio.patch.sealed"


class PatchTooLarge(PatchRejected):
    """The patch exceeds the per-ticket diff ceiling."""

    code = "studio.patch.too_large"


class SyntaxInvalid(PatchRejected):
    """The patched file would not parse, so it is never written."""

    code = "studio.patch.syntax"


# Files that may never be edited by an employee, regardless of allowed_paths. A ticket
# that could widen its own permissions by editing a test or a policy file has no
# permissions at all.
SEALED_DEFAULTS: Final[tuple[str, ...]] = (
    "tests/acceptance/**",
    "tests/golden/**",
    "tests/sealed/**",
    "tests/tamper_redteam/**",
    ".github/**",
    "pyproject.toml",
    "studio.config.yaml",
    "AGENTS.md",
    "**/AGENTS.md",
    "sandboxes/**",
    "CODEOWNERS",
    ".git/**",
)

DEFAULT_MAX_DIFF_LINES: Final = 500

_CHECKABLE_SUFFIXES: Final = (".py",)


@dataclass(frozen=True, slots=True)
class FilePatch:
    """One file's intended change, in either supported notation."""

    path: str
    # Exactly one of these is set. ``unified`` is a hunk body (``@@`` included, headers
    # excluded); ``search_replace`` is a list of (old, new) pairs applied in order.
    unified: str | None = None
    search_replace: tuple[tuple[str, str], ...] = ()
    create: bool = False
    delete: bool = False


@dataclass(frozen=True, slots=True)
class ApplyResult:
    """What a successful apply produced."""

    written: tuple[str, ...] = ()
    created: tuple[str, ...] = ()
    deleted: tuple[str, ...] = ()
    diff_lines: int = 0
    files: dict[str, str] = field(default_factory=dict)


def _normalise(path: str) -> str:
    """Repo-relative POSIX path, or raise if it cannot be one.

    Rejects absolute paths, ``..`` segments, NUL bytes, backslashes (which a Windows
    developer would read as separators and git would read as literal characters), and
    a leading ``./``. The result is what every later check reasons about.
    """
    if not path or "\x00" in path:
        raise PathNotAllowed("empty or NUL-containing path", path=path)
    if "\\" in path:
        raise PathNotAllowed("backslash in path; use forward slashes", path=path)
    if path.startswith("/"):
        raise PathNotAllowed("absolute path", path=path)
    cleaned = posixpath.normpath(path)
    if cleaned in (".", ""):
        raise PathNotAllowed("degenerate path", path=path)
    if cleaned == ".." or cleaned.startswith("../"):
        raise PathNotAllowed("path escapes the repository", path=path)
    return cleaned


def _contains_symlink_escape(root: Path, rel: str) -> bool:
    """True when writing ``rel`` would land outside ``root`` via a symlink.

    A symlinked directory inside the worktree is a classic escape: the path looks
    relative and safe, but the kernel follows the link. Each existing component is
    resolved and compared against the resolved root.
    """
    resolved_root = root.resolve()
    current = resolved_root
    parts = rel.split("/")[:-1]
    for part in parts:
        current = current / part
        if current.is_symlink():
            target = current.resolve()
            if not _is_within(target, resolved_root):
                return True
        elif not current.exists():
            # Nothing further can be a symlink; the rest will be created fresh.
            return False
    return False


def _is_within(candidate: Path, root: Path) -> bool:
    try:
        candidate.relative_to(root)
    except ValueError:
        return False
    return True


def _guard_paths(
    root: Path,
    patches: list[FilePatch],
    allowed_paths: list[str],
    sealed_globs: tuple[str, ...],
) -> list[str]:
    """Validate every path in the batch, or raise on the first offender."""
    if not allowed_paths:
        raise PathNotAllowed("ticket declared no allowed_paths, so nothing is writable")
    checked: list[str] = []
    for patch in patches:
        rel = _normalise(patch.path)
        if matches_any(rel, list(sealed_globs)):
            raise SealedPathWrite(f"sealed file may not be modified: {rel}", path=rel)
        if not matches_any(rel, allowed_paths):
            raise PathNotAllowed(
                f"path outside the ticket's allowed_paths: {rel}",
                path=rel,
                allowed=sorted(allowed_paths),
            )
        if _contains_symlink_escape(root, rel):
            raise PathNotAllowed(
                f"path traverses a symlink that leaves the worktree: {rel}", path=rel
            )
        checked.append(rel)
    return checked


_HUNK_HEADER: Final = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
# ``<<<<<<< SEARCH`` / ``=======`` / ``>>>>>>> REPLACE`` blocks, as emitted by many
# coding assistants. Accepted because it costs ~30% fewer tokens than a full rewrite.
_SEARCH_MARK: Final = re.compile(r"^<{7}\s*SEARCH\s*$")
_DIVIDER: Final = re.compile(r"^={7}\s*$")
_REPLACE_MARK: Final = re.compile(r"^>{7}\s*REPLACE\s*$")


def apply_search_replace(text: str, old: str, new: str) -> str:
    """Replace exactly one occurrence of ``old``, refusing ambiguity.

    Ambiguity is refused on purpose: if ``old`` appears twice, a model's intent is a
    guess, and a wrong pick silently corrupts an unrelated region. Callers that truly
    mean "every occurrence" must say so by passing the surrounding context.
    """
    count = text.count(old)
    if count == 0:
        raise ConflictError("search text not found in file")
    if count > 1:
        raise ConflictError(f"search text is ambiguous ({count} matches)")
    return text.replace(old, new, 1)


def parse_search_replace_blocks(body: str) -> list[tuple[str, str]]:
    """Extract ``SEARCH``/``REPLACE`` pairs from a block of text."""
    pairs: list[tuple[str, str]] = []
    old_lines: list[str] = []
    new_lines: list[str] = []
    state = "idle"
    for line in body.splitlines():
        if _SEARCH_MARK.match(line):
            if state != "idle":
                raise PatchRejected("nested SEARCH block")
            state, old_lines, new_lines = "old", [], []
        elif _DIVIDER.match(line) and state == "old":
            state = "new"
        elif _REPLACE_MARK.match(line) and state == "new":
            pairs.append(("\n".join(old_lines), "\n".join(new_lines)))
            state = "idle"
        elif state == "old":
            old_lines.append(line)
        elif state == "new":
            new_lines.append(line)
    if state != "idle":
        raise PatchRejected("unterminated SEARCH/REPLACE block")
    if not pairs:
        raise PatchRejected("no SEARCH/REPLACE blocks found")
    return pairs


def _apply_unified(text: str, hunk_body: str) -> str:
    """Apply a single file's unified hunks to ``text``.

    Context lines must match exactly. A fuzzy match would let a stale diff edit the
    wrong lines, which is worse than failing: the Builder can re-read the file and try
    again, but cannot un-corrupt a silently misplaced edit.
    """
    lines = text.splitlines(keepends=True)
    # ``hunks`` is a list of (old_start, old_count, header_index, body_lines).
    hunks: list[tuple[int, int, list[str], int, int]] = []
    body = hunk_body.splitlines(keepends=True)
    i = 0
    while i < len(body):
        m = _HUNK_HEADER.match(body[i].rstrip("\n"))
        if not m:
            i += 1
            continue
        old_start = int(m.group(1))
        old_count = int(m.group(2) or "1")
        new_start = int(m.group(3))
        new_count = int(m.group(4) or "1")
        i += 1
        hunk_lines: list[str] = []
        while i < len(body) and not _HUNK_HEADER.match(body[i].rstrip("\n")):
            hunk_lines.append(body[i])
            i += 1
        hunks.append((old_start, old_count, hunk_lines, new_start, new_count))

    if not hunks:
        raise ConflictError("diff contained no hunks")

    out: list[str] = []
    pos = 0
    for old_start, _old_count, hunk_lines, _ns, _nc in hunks:
        start = old_start - 1 if old_start > 0 else 0
        if start < pos:
            raise ConflictError("overlapping or out-of-order hunks")
        if start > len(lines):
            raise ConflictError("hunk starts past end of file")
        out.extend(lines[pos:start])
        pos = start
        for raw in hunk_lines:
            if raw.startswith("\\"):
                # "\ No newline at end of file" is informational.
                continue
            marker, content = (raw[0], raw[1:]) if raw else (" ", "")
            if marker == " ":
                if pos >= len(lines) or lines[pos] != content:
                    raise ConflictError(f"context mismatch at line {pos + 1}")
                out.append(lines[pos])
                pos += 1
            elif marker == "-":
                if pos >= len(lines) or lines[pos] != content:
                    raise ConflictError(f"removal mismatch at line {pos + 1}")
                pos += 1
            elif marker == "+":
                out.append(content)
            else:
                raise ConflictError(f"unknown diff marker {marker!r}")
    out.extend(lines[pos:])
    return "".join(out)


def _syntax_check(rel: str, text: str) -> None:
    """Refuse to write a file that will not parse.

    Python is checked with the real parser. A file that does not compile cannot be
    tested, so writing it only wastes a gate run and buries the model's mistake under
    a check failure.
    """
    if not rel.endswith(_CHECKABLE_SUFFIXES):
        return
    try:
        ast.parse(text, filename=rel)
    except SyntaxError as exc:
        raise SyntaxInvalid(
            f"patched file would not parse: {rel}:{exc.lineno}: {exc.msg}",
            path=rel,
            line=exc.lineno,
        ) from exc


def apply_patch(
    worktree: Path,
    patches: list[FilePatch],
    *,
    allowed_paths: list[str],
    sealed_globs: tuple[str, ...] | None = None,
    max_diff_lines: int = DEFAULT_MAX_DIFF_LINES,
    dry_run: bool = False,
) -> ApplyResult:
    """Apply ``patches`` inside ``worktree``, or raise without writing anything.

    Every path and every resulting file body is validated before the first write, so a
    rejected batch leaves the tree exactly as it was found.
    """
    root = Path(worktree)
    if not root.is_dir():
        raise PatchRejected(f"worktree does not exist: {root}", path=str(root))

    sealed = SEALED_DEFAULTS if sealed_globs is None else sealed_globs
    rel_paths = _guard_paths(root, patches, allowed_paths, sealed)

    diff_lines = 0
    planned: list[tuple[FilePatch, str, str | None]] = []
    # ``current`` holds the latest in-memory content for each path as patches are
    # planned, so multiple patches to the same path chain instead of each one
    # re-reading from disk and silently overwriting an earlier edit.
    current: dict[str, str | None] = {}
    for patch, rel in zip(patches, rel_paths, strict=True):
        target = root / rel
        if rel in current:
            existing = current[rel]
        else:
            existing = _read_existing(target, rel)
            current[rel] = existing
        if patch.delete:
            if existing is None:
                raise ConflictError(f"cannot delete missing file: {rel}")
            planned.append((patch, rel, None))
            diff_lines += len(existing.splitlines())
            current[rel] = None
            continue

        if patch.unified is not None:
            diff_lines += sum(1 for ln in patch.unified.splitlines() if ln[:1] in ("+", "-"))
            if existing is None:
                if not patch.create:
                    raise ConflictError(f"diff targets a file that does not exist: {rel}")
                new_text = "".join(
                    ln[1:] for ln in patch.unified.splitlines(keepends=True) if ln.startswith("+")
                )
            else:
                new_text = _apply_unified(existing, patch.unified)
        elif patch.search_replace:
            if existing is None:
                raise ConflictError(f"cannot replace in missing file: {rel}")
            new_text = existing
            for old, new in patch.search_replace:
                diff_lines += max(len(old.splitlines()), len(new.splitlines()))
                new_text = apply_search_replace(new_text, old, new)
        else:
            raise PatchRejected(f"patch for {rel} has no content", path=rel)

        _syntax_check(rel, new_text)
        planned.append((patch, rel, new_text))
        current[rel] = new_text

    if diff_lines > max_diff_lines:
        raise PatchTooLarge(
            f"diff is {diff_lines} lines, above the {max_diff_lines}-line ceiling",
            diff_lines=diff_lines,
            max_diff_lines=max_diff_lines,
        )

    result = ApplyResult(diff_lines=diff_lines)
    if dry_run:
        # Dry runs still validate syntax and paths, so a caller can test a plan.
        for _patch, planned_rel, content in planned:
            if content is not None:
                result.files[planned_rel] = content
        return result

    written: list[str] = []
    created: list[str] = []
    deleted: list[str] = []
    for _patch, planned_rel, content in planned:
        target = root / planned_rel
        if content is None:
            target.unlink()
            deleted.append(planned_rel)
            continue
        was_missing = not target.exists()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        (created if was_missing else written).append(planned_rel)
        result.files[planned_rel] = content

    return ApplyResult(
        written=tuple(written),
        created=tuple(created),
        deleted=tuple(deleted),
        diff_lines=diff_lines,
        files=result.files,
    )


def _read_existing(target: Path, rel: str) -> str | None:
    # Check is_symlink() BEFORE exists(): a dangling symlink points outside the
    # worktree and exists() would be False (the target does not exist), so we would
    # treat it as missing and then write through it. A symlinked directory is also
    # refused — the traversal guard covers the parent dirs, but a file named by a
    # symlink must never be followed either.
    if target.is_symlink():
        raise PathNotAllowed(f"target is a symlink and may not be followed: {rel}", path=rel)
    if not target.exists():
        return None
    if not target.is_file():
        raise PathNotAllowed(f"target is not a regular file: {rel}", path=rel)
    try:
        return target.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise PathNotAllowed(f"target is not UTF-8 text: {rel}", path=rel) from exc


def parse_unified_patch(text: str) -> list[FilePatch]:
    """Split a git-style unified diff into per-file patches.

    Each hunk body keeps its ``@@`` headers so :func:`_apply_unified` can locate them.
    ``---``/``+++`` headers supply the path; ``/dev/null`` marks a create or delete.
    """
    patches: list[FilePatch] = []
    lines = text.splitlines(keepends=True)
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.startswith("--- "):
            i += 1
            continue
        old = line[4:].strip().split("\t")[0]
        if i + 1 >= len(lines) or not lines[i + 1].startswith("+++ "):
            raise PatchRejected("--- header with no +++ line")
        new = lines[i + 1][4:].strip().split("\t")[0]
        i += 2
        body: list[str] = []
        i2 = i
        # Collect all hunks for this file. Each hunk starts with an ``@@ ... @@``
        # header; old_count/new_count tell us exactly how many removal/context and
        # addition/context lines belong to it, so a line that happens to start with
        # ``--- `` inside hunk content (e.g. deleting ``-- note``) is never mistaken
        # for a new file header.
        while i2 < len(lines):
            m = _HUNK_HEADER.match(lines[i2].rstrip("\n"))
            if not m:
                break
            old_count = int(m.group(2) or "1")
            new_count = int(m.group(4) or "1")
            body.append(lines[i2])
            i2 += 1
            consumed_old = 0
            consumed_new = 0
            while i2 < len(lines) and (consumed_old < old_count or consumed_new < new_count):
                raw = lines[i2]
                marker = raw[0] if raw else ""
                if marker == "\\":
                    body.append(raw)
                    i2 += 1
                    continue
                if marker in (" ", "-"):
                    consumed_old += 1
                if marker in (" ", "+"):
                    consumed_new += 1
                body.append(raw)
                i2 += 1
        i = i2
        path = new if new != "/dev/null" else old
        create = old == "/dev/null"
        delete = new == "/dev/null"
        patches.append(
            FilePatch(
                path=_strip_prefix(path),
                unified="".join(body),
                create=create,
                delete=delete,
            )
        )
    if not patches:
        raise PatchRejected("no file headers found in diff")
    return patches


def _strip_prefix(path: str) -> str:
    for prefix in ("a/", "b/"):
        if path.startswith(prefix):
            return path[len(prefix) :]
    return path


__all__ = [
    "DEFAULT_MAX_DIFF_LINES",
    "SEALED_DEFAULTS",
    "ApplyResult",
    "FilePatch",
    "PatchRejected",
    "PatchTooLarge",
    "PathNotAllowed",
    "SealedPathWrite",
    "SyntaxInvalid",
    "apply_patch",
    "apply_search_replace",
    "parse_search_replace_blocks",
    "parse_unified_patch",
]
