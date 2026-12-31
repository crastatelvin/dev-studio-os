"""D-5.1: vector symbol index ranks AST symbols alongside the repo map."""

from __future__ import annotations

from pathlib import Path

import pytest
from studio_db import (
    Database,
    Repository,
    count_symbols,
    replace_symbols,
    search_symbols,
    sqlite_memory,
)
from studio_repo_index.ast_map import build_repo_map

pytestmark = pytest.mark.unit

SAMPLE_REPO = Path(__file__).resolve().parents[1] / "fixtures" / "sample_repo"


async def _repository(database: Database) -> str:
    async with database.session() as session:
        repo = Repository(name="semantic-demo", local_path=str(SAMPLE_REPO))
        session.add(repo)
        await session.flush()
        return repo.id


async def test_symbol_embeddings_rank_the_relevant_function_first() -> None:
    database = await sqlite_memory()
    try:
        repo_id = await _repository(database)
        repo_map = build_repo_map(SAMPLE_REPO)
        assert repo_map.symbols, "fixture must expose symbols"
        async with database.session() as session:
            inserted = await replace_symbols(session, repo_id, repo_map.symbols)
            assert inserted == len(repo_map.symbols)
            assert await count_symbols(session, repo_id) == len(repo_map.symbols)

            matches = await search_symbols(session, repo_id, "count pages for rows", limit=5)
            assert matches
            assert matches[0].name == "page_count"
            assert matches[0].file == "src/sample/pager.py"
            assert matches[0].score > 0
    finally:
        await database.close()


async def test_symbol_index_is_idempotent_and_limit_is_bounded() -> None:
    database = await sqlite_memory()
    try:
        repo_id = await _repository(database)
        symbols = build_repo_map(SAMPLE_REPO).symbols
        async with database.session() as session:
            await replace_symbols(session, repo_id, symbols)
            await replace_symbols(session, repo_id, symbols)
            assert await count_symbols(session, repo_id) == len(symbols)
            assert await search_symbols(session, repo_id, "page", limit=0) == []
            assert len(await search_symbols(session, repo_id, "page", limit=2)) == 2
    finally:
        await database.close()
