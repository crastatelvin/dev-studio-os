"""Contract: trust promotion report endpoint (D-4.4)."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from studio_api.app import create_app
from studio_core.config import Settings, load_settings
from studio_db import Database, Repository, sqlite_memory

pytestmark = pytest.mark.contract


@pytest.fixture()
async def settings() -> Settings:
    return load_settings().model_copy(update={"audit_chain_key": "test-anchor-key"})


@pytest.fixture()
async def database() -> AsyncIterator[Database]:
    db = await sqlite_memory()
    yield db
    await db.close()


@pytest.fixture()
async def client(settings: Settings, database: Database) -> AsyncIterator[AsyncClient]:
    app = create_app(settings=settings, database=database)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://studio") as http:
        yield http


async def test_trust_report_locks_l0_and_is_found_by_repo(
    client: AsyncClient, database: Database
) -> None:
    async with database.session() as session:
        repo = Repository(name="demo", local_path="/tmp/demo", default_branch="main")
        session.add(repo)
        await session.commit()
        repo_id = repo.id

    response = await client.get(f"/api/v1/repositories/{repo_id}/trust")
    assert response.status_code == 200
    body = response.json()
    assert body["repo_id"] == repo_id
    assert body["mode"] == "suggest"
    infra = next(g for g in body["globs"] if g["lane"] == "L0")
    assert infra["locked"] is True
    assert infra["suggested_lane"] is None
    assert body["suggestions"] == []

    missing = await client.get("/api/v1/repositories/nope/trust")
    assert missing.status_code == 404
