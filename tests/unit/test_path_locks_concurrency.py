"""20-writer concurrency guards for path_locks and audit_log hash chain.

D-1.3: overlapping path locks acquired by 20 parallel writers must all succeed
for disjoint globs and fail loudly for overlapping globs; the audit_log hash
chain must remain verifiable under concurrent writes.
"""

from __future__ import annotations

import asyncio
import tempfile

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from studio_core.errors import ConflictError
from studio_db import (
    Database,
    PathLock,
    Repository,
    Ticket,
    acquire_path_locks,
    release_path_locks,
)
from studio_integrity import Ledger


@pytest.fixture
async def db():
    # File-based SQLite so concurrent sessions share one database (:memory: gives
    # per-connection databases). Deleted after the test.
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)  # noqa: SIM115
    tmp.close()
    database = Database(f"sqlite+aiosqlite:///{tmp.name}")
    await database.create_all()
    yield database
    await database.close()
    import os

    os.unlink(tmp.name)


async def _ensure_repo_ticket(db: Database, ticket_id: str, repo_id: str = "repo-1") -> None:
    """Idempotently seed repo + ticket rows needed as FK parents for path_locks."""
    async with db.session() as s:
        repo = await s.get(Repository, repo_id)
        if repo is None:
            s.add(Repository(id=repo_id, name=repo_id, local_path=f"/tmp/{repo_id}"))
            try:
                await s.flush()
            except IntegrityError:
                await s.rollback()
        ticket = await s.get(Ticket, ticket_id)
        if ticket is None:
            s.add(Ticket(id=ticket_id, repo_id=repo_id, title=f"ticket {ticket_id}"))
            try:
                await s.flush()
            except IntegrityError:
                await s.rollback()


async def _write_chain_rows(db: Database, ticket_id: str, count: int = 50) -> None:
    async with db.session() as s:
        ledger = Ledger(s)
        for i in range(count):
            await ledger.append("ticket.transition", ticket_id, {"i": i}, ticket_id=ticket_id)


async def test_audit_chain_under_20_concurrent_writers(db: Database) -> None:
    """20 writers appending to the audit chain: chain still verifies."""
    ticket_ids = [f"t{i:02d}" for i in range(20)]
    await asyncio.gather(*[_write_chain_rows(db, tid) for tid in ticket_ids])
    async with db.session() as s:
        ok, bad = await Ledger(s).verify()
    assert ok, f"chain should verify under concurrency, failed at {bad}"


async def test_disjoint_globs_acquired_by_20_writers(db: Database) -> None:
    """20 writers acquiring disjoint globs on the same repo: all succeed."""
    repo_id = "repo-1"
    ticket_ids = [f"t{i:02d}" for i in range(20)]
    await asyncio.gather(*[_ensure_repo_ticket(db, tid) for tid in ticket_ids])

    async def acquire_one(ticket_id: str) -> list[str]:
        async with db.session() as s:
            return await acquire_path_locks(s, repo_id, [f"src/ticket_{ticket_id}/**"], ticket_id)

    results = await asyncio.gather(*[acquire_one(tid) for tid in ticket_ids])
    assert all(len(acquired) == 1 for acquired in results), results

    # Release all locks.
    async with db.session() as s:
        for tid in ticket_ids:
            await release_path_locks(s, tid)

    # After release, the same globs can be re-acquired.
    async with db.session() as s:
        acquired = await acquire_path_locks(s, repo_id, ["src/ticket_t00/**"], "t00")
        # Reusing a released row is a no-op insert but keeps the lock active.
        assert len(acquired) == 0 or acquired == ["src/ticket_t00/**"]
        active = (
            (
                await s.execute(
                    select(PathLock).where(
                        PathLock.repo_id == repo_id,
                        PathLock.ticket_id == "t00",
                        PathLock.released_at.is_(None),
                    )
                )
            )
            .scalars()
            .all()
        )
    assert any(lk.path_glob == "src/ticket_t00/**" for lk in active)


async def test_overlapping_globs_conflict(db: Database) -> None:
    """Two writers targeting the same path glob: second is refused loudly."""
    repo_id = "repo-1"
    await _ensure_repo_ticket(db, "t-a")
    await _ensure_repo_ticket(db, "t-b")
    async with db.session() as s:
        first = await acquire_path_locks(s, repo_id, ["src/shared/**"], "t-a")
    assert first == ["src/shared/**"]

    async with db.session() as s:
        with pytest.raises(ConflictError):
            await acquire_path_locks(s, repo_id, ["src/shared/**"], "t-b")

    async with db.session() as s:
        await release_path_locks(s, "t-a")

    # After release, the same glob can be re-acquired by another ticket.
    async with db.session() as s:
        second = await acquire_path_locks(s, repo_id, ["src/shared/**"], "t-b")
    assert second == ["src/shared/**"]


async def test_path_locks_stored_in_db(db: Database) -> None:
    """Acquired path locks are durable rows, readable via the session."""
    repo_id = "repo-1"
    await _ensure_repo_ticket(db, "t1")
    async with db.session() as s:
        await acquire_path_locks(s, repo_id, ["docs/**", "src/**"], "t1")
        locks = (await s.execute(select(PathLock))).scalars().all()
    assert {lk.path_glob for lk in locks} == {"docs/**", "src/**"}
    assert all(lk.released_at is None for lk in locks)

    async with db.session() as s:
        count = await release_path_locks(s, "t1")
    assert count == 2


async def test_overlapping_globs_conflict_even_different_globs(db: Database) -> None:
    """Overlapping (not identical) globs conflict: 'src/**' vs 'src/app/**'."""
    repo_id = "repo-1"
    await _ensure_repo_ticket(db, "t-a")
    await _ensure_repo_ticket(db, "t-b")
    async with db.session() as s:
        first = await acquire_path_locks(s, repo_id, ["src/**"], "t-a")
    assert first == ["src/**"]

    async with db.session() as s:
        with pytest.raises(ConflictError):
            await acquire_path_locks(s, repo_id, ["src/app/**"], "t-b")

    async with db.session() as s:
        await release_path_locks(s, "t-a")


async def test_chain_row_count_matches_writes(db: Database) -> None:
    """Every concurrent append produces exactly one chain row in order."""
    total = 20 * 30
    ticket_ids = [f"t{i:02d}" for i in range(20)]
    await asyncio.gather(*[_write_chain_rows(db, tid, count=30) for tid in ticket_ids])
    async with db.session() as s:
        head = await Ledger(s).head()
    assert head.seq == total, f"expected {total} rows, got seq {head.seq}"
