"""Contract: the versioned API's responses validate against its own OpenAPI schema (D-3.1)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import jsonschema
import pytest
from httpx import ASGITransport, AsyncClient
from studio_api import export_openapi
from studio_api.app import create_app
from studio_core.config import Settings, load_settings
from studio_db import Database, Repository, sqlite_memory

pytestmark = pytest.mark.contract

HUMAN_TOKEN = "test-human-token"


def _document() -> dict[str, Any]:
    return json.loads(export_openapi.render())


def _response_schema(doc: dict[str, Any], path: str, method: str, status: str = "200") -> Any:
    schema = doc["paths"][path][method]["responses"][status]["content"]["application/json"][
        "schema"
    ]
    return {**schema, "components": doc["components"]}


@pytest.fixture()
async def settings() -> Settings:
    return load_settings().model_copy(
        update={"audit_chain_key": "test-anchor-key", "human_token": HUMAN_TOKEN}
    )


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


async def test_healthz_matches_its_schema(client: AsyncClient) -> None:
    doc = _document()
    response = await client.get("/api/v1/healthz")
    assert response.status_code == 200
    jsonschema.validate(response.json(), _response_schema(doc, "/api/v1/healthz", "get"))


async def test_ticket_list_matches_its_schema(client: AsyncClient, database: Database) -> None:
    async with database.session() as session:
        session.add(Repository(name="demo", local_path="/tmp/demo", default_branch="main"))
        await session.flush()

    doc = _document()
    response = await client.get("/api/v1/tickets")
    assert response.status_code == 200
    jsonschema.validate(response.json(), _response_schema(doc, "/api/v1/tickets", "get"))


def test_versioned_and_unversioned_paths_are_both_published() -> None:
    doc = _document()
    paths = doc["paths"]
    assert "/api/v1/tickets" in paths
    assert "/tickets" in paths
    assert "/healthz" in paths
    assert "/api/v1/healthz" in paths
