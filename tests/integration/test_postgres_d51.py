"""D-5.1 PostgreSQL proof: role separation and pgvector symbol search.

Set ``STUDIO_PG_TEST_URL`` to a migrated Postgres database to run these tests.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from studio_db import (
    Database,
    Repository,
    count_symbols,
    replace_symbols,
    search_symbols,
)
from studio_repo_index.ast_map import build_repo_map

PG_URL = os.environ.get("STUDIO_PG_TEST_URL")
pytestmark = [
    pytest.mark.postgres,
    pytest.mark.skipif(not PG_URL, reason="STUDIO_PG_TEST_URL is not set"),
]

SAMPLE_REPO = Path(__file__).resolve().parents[1] / "fixtures" / "sample_repo"


async def test_studio_app_cannot_delete_audit_rows() -> None:
    assert PG_URL is not None
    database = Database(PG_URL)
    try:
        async with database.session() as session:
            await session.execute(text("SET ROLE studio_app"))
            with pytest.raises(ProgrammingError, match="permission denied"):
                await session.execute(text("DELETE FROM audit_log"))
    finally:
        await database.close()


async def test_studio_guard_is_read_only() -> None:
    assert PG_URL is not None
    database = Database(PG_URL)
    try:
        async with database.session() as session:
            await session.execute(text("SET ROLE studio_guard"))
            assert await session.scalar(text("SELECT count(*) FROM audit_log")) is not None
            with pytest.raises(ProgrammingError, match="permission denied"):
                await session.execute(
                    text(
                        """
                        INSERT INTO audit_log
                            (ts, event, actor, payload, prev_hash, row_hash)
                        VALUES
                            (now(), 'forged', 'guard', '{}'::json, '0', :row_hash)
                        """
                    ),
                    {"row_hash": uuid.uuid4().hex + uuid.uuid4().hex},
                )
    finally:
        await database.close()


async def test_pgvector_symbol_search_returns_relevant_symbol() -> None:
    assert PG_URL is not None
    database = Database(PG_URL)
    try:
        symbols = build_repo_map(SAMPLE_REPO).symbols
        async with database.session() as session:
            repository = Repository(
                name=f"pg-semantic-{uuid.uuid4().hex[:8]}",
                local_path=str(SAMPLE_REPO),
            )
            session.add(repository)
            await session.flush()
            inserted = await replace_symbols(session, repository.id, symbols)
            assert inserted == len(symbols)
            assert await count_symbols(session, repository.id) == len(symbols)
            matches = await search_symbols(session, repository.id, "count pages for rows", limit=3)
            assert matches[0].name == "page_count"
            assert matches[0].file == "src/sample/pager.py"
            assert matches[0].score > 0
    finally:
        await database.close()
