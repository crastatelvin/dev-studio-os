"""Contract: the /api/v1/team routing view (D-3.7)."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from studio_api.app import create_app
from studio_core.config import Settings, load_settings
from studio_db import Database, sqlite_memory

pytestmark = pytest.mark.contract


@pytest.fixture()
async def client() -> AsyncIterator[AsyncClient]:
    settings: Settings = load_settings().model_copy(update={"audit_chain_key": "k"})
    database = await sqlite_memory()
    app = create_app(settings=settings, database=database)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://studio") as http:
        yield http
    await database.close()


async def test_team_routing_view(client: AsyncClient) -> None:
    response = await client.get("/api/v1/team")
    assert response.status_code == 200
    body = response.json()
    roles = {r["role"]: r for r in body["roles"]}
    assert set(roles) == {"architect", "builder", "qa", "reviewer", "scribe"}
    assert body["maker_checker_ok"] is True
    assert roles["builder"]["family"] != roles["reviewer"]["family"]
    assert {lane["name"] for lane in body["lanes"]} >= {"L0", "L1"}
