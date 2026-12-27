"""Async engine and session management.

The database is the single source of truth for ticket lifecycle. Everything that
mutates it goes through :class:`Database`, which owns the engine and exposes
transactional helpers so callers cannot accidentally leave a half-written transition.
"""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator, Callable
from typing import Any, TypeVar

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from studio_db.base import Base
from studio_db.guards import install_status_guard

T = TypeVar("T")


def _sqlite_pragmas(dbapi_conn: Any, _record: Any) -> None:
    """WAL for concurrency, foreign keys for correctness. SQLite needs both."""
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA foreign_keys=ON")
    cur.execute("PRAGMA busy_timeout=5000")
    cur.execute("PRAGMA synchronous=NORMAL")
    cur.close()


class Database:
    """Owns one async engine and hands out sessions."""

    def __init__(self, url: str, *, echo: bool = False, pool_size: int = 10) -> None:
        self.url = url
        self.is_sqlite = url.startswith("sqlite")
        kwargs: dict[str, Any] = {"echo": echo, "future": True}
        if not self.is_sqlite:
            kwargs.update(pool_size=pool_size, max_overflow=pool_size, pool_pre_ping=True)
        self.engine: AsyncEngine = create_async_engine(url, **kwargs)
        if self.is_sqlite:
            event.listen(self.engine.sync_engine, "connect", _sqlite_pragmas)
        self._session_factory = async_sessionmaker(
            self.engine, expire_on_commit=False, class_=AsyncSession
        )
        # A status change without its audit row desynchronises the ticket from the
        # ledger while the chain still verifies, so the guard is installed with the
        # engine rather than left to each caller to remember.
        install_status_guard()

    @contextlib.asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        """Session that commits on success and rolls back on any exception."""
        async with self._session_factory() as sess:
            try:
                yield sess
                await sess.commit()
            except Exception:
                await sess.rollback()
                raise

    @contextlib.asynccontextmanager
    async def transaction(self) -> AsyncIterator[AsyncSession]:
        """Explicit transaction. Nested calls join the outer transaction."""
        async with self._session_factory() as sess, sess.begin():
            yield sess

    async def run(self, fn: Callable[[AsyncSession], Any]) -> Any:
        """Run one unit of work inside a committed session."""
        async with self.session() as sess:
            return await fn(sess)

    async def create_all(self) -> None:
        """Create the schema directly. Used by tests; production uses Alembic."""
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def drop_all(self) -> None:
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)

    async def health(self) -> bool:
        """Cheap liveness probe used by ``/healthz``."""
        try:
            async with self.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return True
        except Exception:
            return False

    async def close(self) -> None:
        await self.engine.dispose()


async def sqlite_memory() -> Database:
    """In-memory database for unit tests (shared cache so multiple sessions agree)."""
    db = Database("sqlite+aiosqlite:///:memory:", pool_size=1)
    await db.create_all()
    return db
