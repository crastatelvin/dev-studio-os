"""Gitignore-style glob matching.

Python's :mod:`fnmatch` gives ``*`` the power to cross ``/``, which is wrong for path
globs and silently misroutes lanes and sealed-file checks. This module implements the
subset of gitignore semantics the studio actually relies on:

* ``*``   -- any run of characters except ``/``
* ``?``   -- one character except ``/``
* ``**/`` -- zero or more directories
* ``**``  -- anything, including nothing
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Final

_PATH_SEP: Final = "/"


def _translate(glob: str) -> re.Pattern[str]:
    out: list[str] = []
    i, n = 0, len(glob)
    while i < n:
        ch = glob[i]
        if ch == "*":
            if glob.startswith("**", i):
                # ``**/`` collapses to "any number of directories"
                if glob.startswith("**/", i):
                    out.append("(?:[^/]+/)*")
                    i += 3
                    continue
                out.append(".*")
                i += 2
                continue
            out.append("[^/]*")
            i += 1
            continue
        if ch == "?":
            out.append("[^/]")
            i += 1
            continue
        if ch == "[":
            j = i + 1
            if j < n and glob[j] in ("!", "^"):
                j += 1
            if j < n and glob[j] == "]":
                j += 1
            while j < n and glob[j] != "]":
                j += 1
            if j >= n:
                out.append(re.escape(ch))
                i += 1
                continue
            body = glob[i + 1 : j]
            if body.startswith("!"):
                body = "^" + body[1:]
            out.append(f"[{body}]")
            i = j + 1
            continue
        if ch == "/":
            out.append("/")
            i += 1

            continue
        out.append(re.escape(ch))
        i += 1
    pattern = "".join(out)
    # A bare directory glob (``docs``) should also match everything beneath it, because
    # gitignore treats a directory match as covering its contents. That inference only
    # holds when the final segment is a literal name: ``docs/*.md`` names *files*, and
    # appending "and everything beneath" made it match ``docs/a.md/x``, a path inside a
    # file. Over-matching here misroutes lanes and over-seals files, so the suffix is
    # attached only when there is no wildcard in the last segment to contradict it.
    last_segment = glob.rsplit(_PATH_SEP, 1)[-1]
    if not any(ch in last_segment for ch in "*?["):
        pattern = pattern + "(?:/.*)?"
    return re.compile(f"^{pattern}$")


@lru_cache(maxsize=2048)
def _compiled(glob: str) -> re.Pattern[str]:
    return _translate(glob)


def matches(path: str, glob: str) -> bool:
    """True when ``path`` matches ``glob`` under gitignore-ish rules."""
    p = path.replace("\\", "/").lstrip("./") if path.startswith("./") else path.replace("\\", "/")
    return bool(_compiled(glob).match(p))


def matches_any(path: str, globs: list[str] | tuple[str, ...]) -> bool:
    return any(matches(path, g) for g in globs)


def literal_prefix(glob: str) -> str:
    """The literal directory part of a glob, used to rank lane specificity."""
    head = glob.split("*")[0].split("?")[0].split("[")[0]
    return head.rstrip(_PATH_SEP)


def overlaps(glob_a: str, glob_b: str) -> bool:
    """Conservative static check for whether two path globs can match the same file.

    Exact intersection of two globs is decidable but needs a real automaton. This
    answers the question that matters for locking: *could* these two globs collide?
    It errs toward ``True`` -- a false positive merely serialises two tickets, while a
    false negative corrupts a worktree.
    """
    a, b = glob_a.replace("\\", "/"), glob_b.replace("\\", "/")
    if matches(a.replace("*", "x").replace("?", "y"), b):
        return True
    if matches(b.replace("*", "x").replace("?", "y"), a):
        return True
    pa, pb = literal_prefix(a), literal_prefix(b)
    if pa and pb:
        return pa.startswith(pb) or pb.startswith(pa) or pa == pb
    return True


def segment_count(glob: str) -> int:
    return len([s for s in glob.split("/") if s])


def specificity(glob: str) -> int:
    """Rank globs so the most specific wins. Deeper and more literal beats broader."""
    return segment_count(glob) * 100 + len(literal_prefix(glob))
