"""FastAPI dependencies: settings, database, and per-request sessions.

The API never owns business logic. It parses input, delegates to a service, and
maps domain errors onto status codes. Keeping that boundary strict is what stops
HTTP handlers from becoming a second, unaudited way to change ticket state.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from studio_core.config import Settings
from studio_db import Database


def get_settings(request: Request) -> Settings:
    """Settings loaded once at application startup."""
    settings: Settings = request.app.state.settings
    return settings


def get_database(request: Request) -> Database:
    database: Database = request.app.state.database
    return database


async def get_session(
    database: Annotated[Database, Depends(get_database)],
) -> AsyncIterator[AsyncSession]:
    """One committed-or-rolled-back session per request.

    A handler that raises rolls back; a handler that returns commits. Route code
    therefore must not call ``commit`` itself -- transactions are the boundary's job.
    """
    async with database.session() as session:
        yield session


SettingsDep = Annotated[Settings, Depends(get_settings)]
DatabaseDep = Annotated[Database, Depends(get_database)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]
