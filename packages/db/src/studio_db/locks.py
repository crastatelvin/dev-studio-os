"""Transaction-scoped path locks for the DB layer.

Two tickets must not touch overlapping globs on the same repo at the same time,
because a shared worktree path would corrupt both diffs. Locks are advisory rows
in ``path_locks``: acquisition fails loudly when an active lock overlaps, and
release marks them ``released_at`` so they no longer block.

``acquire_path_locks`` runs inside a single session transaction, so a failure on
the third glob leaves no partial locks behind.
"""

from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from studio_core.errors import ConflictError
from studio_core.globs import overlaps

from studio_db.base import utcnow
from studio_db.models import PathLock


async def acquire_path_locks(
    session: AsyncSession,
    repo_id: str,
    path_globs: Iterable[str],
    ticket_id: str,
) -> list[str]:
    """Acquire advisory path locks for ``path_globs`` on ``repo_id`` for ``ticket_id``.

    Returns the globs that were newly locked. Raises :class:`ConflictError` if any
    glob overlaps an active lock held by a *different* ticket, so parallel tickets
    cannot collide on the same worktree paths. Idempotent: the same ticket
    re-locking its own globs is a no-op.
    """
    acquired: list[str] = []
    for glob in path_globs:
        # Exact same glob already held by this ticket: nothing to do.
        existing = await session.execute(
            select(PathLock).where(
                PathLock.repo_id == repo_id,
                PathLock.ticket_id == ticket_id,
                PathLock.path_glob == glob,
            )
        )
        lock = existing.scalar_one_or_none()
        if lock is not None:
            if lock.released_at is not None:
                # Reuse a previously released row instead of duplicating the
                # (repo_id, ticket_id, path_glob) identity.
                lock.released_at = None
            continue

        # Overlap with an active lock held by a different ticket: refuse.
        active = await session.execute(
            select(PathLock).where(
                PathLock.repo_id == repo_id,
                PathLock.released_at.is_(None),
            )
        )
        for lock in active.scalars().all():
            if lock.ticket_id == ticket_id:
                continue
            if overlaps(lock.path_glob, glob):
                raise ConflictError(
                    f"path glob {glob!r} overlaps active lock "
                    f"{lock.path_glob!r} held by ticket {lock.ticket_id}"
                )

        session.add(PathLock(repo_id=repo_id, ticket_id=ticket_id, path_glob=glob))
        acquired.append(glob)
    return acquired


async def release_path_locks(session: AsyncSession, ticket_id: str) -> int:
    """Mark all active path locks held by ``ticket_id`` as released.

    Returns the number of locks released. Idempotent: releasing an already-released
    ticket yields 0.
    """
    result = await session.execute(
        select(PathLock).where(
            PathLock.ticket_id == ticket_id,
            PathLock.released_at.is_(None),
        )
    )
    count = 0
    for lock in result.scalars().all():
        lock.released_at = utcnow()
        count += 1
    return count


__all__ = ["acquire_path_locks", "release_path_locks"]
