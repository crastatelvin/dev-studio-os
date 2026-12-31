"""Contract tests for the premium foundation: identity, repos, and studio pause."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from studio_api.app import create_app
from studio_core.config import Settings, load_settings
from studio_db import Database, Repository, sqlite_memory
from studio_db.models import AuditLog, Ticket

pytestmark = pytest.mark.contract

HUMAN_TOKEN = "test-human-token"
HUMAN_AUTH = {"Authorization": f"Bearer {HUMAN_TOKEN}"}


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


@pytest.fixture()
async def repo(database: Database) -> Repository:
    async with database.session() as session:
        row = Repository(name="demo", local_path="/tmp/demo", default_branch="main")
        session.add(row)
        await session.flush()
        await session.commit()
        return row


async def test_me_is_anonymous_read_only_without_a_token(client: AsyncClient) -> None:
    response = await client.get("/api/v1/me")
    assert response.status_code == 200
    body = response.json()
    assert body["authenticated"] is False
    assert body["roles"] == ["viewer"]
    assert body["capabilities"] == ["read"]


async def test_me_identifies_the_operator_with_a_token(client: AsyncClient) -> None:
    response = await client.get("/api/v1/me", headers=HUMAN_AUTH)
    assert response.status_code == 200
    body = response.json()
    assert body["authenticated"] is True
    assert body["auth_method"] == "operator"
    assert "approve" in body["capabilities"]


async def test_repository_list_includes_usage_and_patch_audits(
    client: AsyncClient, repo: Repository, database: Database
) -> None:
    ticket = await client.post(
        "/api/v1/tickets",
        json={"repo_id": repo.id, "title": "Add a pager"},
        headers=HUMAN_AUTH,
    )
    assert ticket.status_code == 201
    response = await client.get("/api/v1/repositories")
    assert response.status_code == 200
    row = next(item for item in response.json() if item["id"] == repo.id)
    assert row["tickets_total"] == 1
    assert row["tickets_active"] == 1
    assert row["budget_ceiling_usd"] is None
    assert row["merged_tickets"] == 0
    assert row["rejected_tickets"] == 0
    assert row["success_rate"] is None

    updated = await client.patch(
        f"/api/v1/repositories/{repo.id}",
        json={"budget_ceiling_usd": 12.5, "reviewer_assignee": "reviewer@example.com"},
        headers=HUMAN_AUTH,
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["budget_ceiling_usd"] == 12.5
    assert body["reviewer_assignee"] == "reviewer@example.com"
    async with database.session() as session:
        events = (await session.scalars(select(AuditLog).order_by(AuditLog.seq.desc()))).all()
    assert events[0].event == "repository.updated"
    assert "repository.updated" in [event.event for event in events]


async def test_repository_patch_requires_human_auth(client: AsyncClient, repo: Repository) -> None:
    response = await client.patch(
        f"/api/v1/repositories/{repo.id}",
        json={"budget_ceiling_usd": 5.0},
    )
    assert response.status_code == 403


async def test_studio_halt_and_resume_are_audited(client: AsyncClient, database: Database) -> None:
    initial = await client.get("/api/v1/studio/state")
    assert initial.status_code == 200
    assert initial.json()["halted"] is False

    denied = await client.post("/api/v1/studio/halt", json={"reason": "operator pause"})
    assert denied.status_code == 403

    halted = await client.post(
        "/api/v1/studio/halt",
        json={"reason": "operator pause"},
        headers=HUMAN_AUTH,
    )
    assert halted.status_code == 200
    assert halted.json()["halted"] is True
    assert halted.json()["reason"] == "operator pause"
    assert halted.json()["seq"] is not None

    resumed = await client.post(
        "/api/v1/studio/resume",
        json={"reason": "checked"},
        headers=HUMAN_AUTH,
    )
    assert resumed.status_code == 200
    assert resumed.json()["halted"] is False

    async with database.session() as session:
        rows = (await session.scalars(select(AuditLog).order_by(AuditLog.seq.asc()))).all()
    assert [row.event for row in rows] == ["studio.halted", "studio.resumed"]


async def test_repository_create_rejects_unsafe_paths(client: AsyncClient) -> None:
    for path in ("../outside", "/tmp/studio\x00oops", ""):
        response = await client.post(
            "/api/v1/repositories",
            json={"name": "bad", "local_path": path},
            headers=HUMAN_AUTH,
        )
        assert response.status_code == 422, path


async def test_repository_create_honors_allowed_roots(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    root = str(tmp_path)
    monkeypatch.setenv("STUDIO_ALLOWED_REPO_ROOTS", root)
    allowed = await client.post(
        "/api/v1/repositories",
        json={"name": "inside", "local_path": root + "/work"},
        headers=HUMAN_AUTH,
    )
    assert allowed.status_code == 201
    denied = await client.post(
        "/api/v1/repositories",
        json={"name": "outside", "local_path": "/tmp/other"},
        headers=HUMAN_AUTH,
    )
    assert denied.status_code == 422


async def test_ticket_create_is_idempotent_with_a_key(
    client: AsyncClient, repo: Repository
) -> None:
    headers = {**HUMAN_AUTH, "Idempotency-Key": "one-key"}
    first = await client.post(
        "/api/v1/tickets",
        json={"repo_id": repo.id, "title": "Only once"},
        headers=headers,
    )
    second = await client.post(
        "/api/v1/tickets",
        json={"repo_id": repo.id, "title": "Only once"},
        headers=headers,
    )
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] == second.json()["id"]


async def test_ticket_list_filters_sort_and_pagination_metadata(
    client: AsyncClient, repo: Repository
) -> None:
    high = await client.post(
        "/api/v1/tickets",
        json={
            "repo_id": repo.id,
            "title": "Pagination helper",
            "risk_tier": "high",
            "lane": "L2",
            "priority": 5,
        },
        headers=HUMAN_AUTH,
    )
    low = await client.post(
        "/api/v1/tickets",
        json={
            "repo_id": repo.id,
            "title": "Retry backoff",
            "risk_tier": "low",
            "lane": "L1",
            "priority": 20,
        },
        headers=HUMAN_AUTH,
    )
    assert high.status_code == 201
    assert low.status_code == 201

    filtered = await client.get(
        "/api/v1/tickets",
        params={"repo_id": repo.id, "q": "pagination", "risk_tier": "high", "sort": "newest"},
    )
    assert filtered.status_code == 200
    assert filtered.headers["X-Total-Count"] == "1"
    assert [row["title"] for row in filtered.json()] == ["Pagination helper"]

    page = await client.get(
        "/api/v1/tickets",
        params={"repo_id": repo.id, "limit": 1, "offset": 0, "sort": "oldest"},
    )
    assert page.status_code == 200
    assert page.headers["X-Total-Count"] == "2"
    assert page.headers["X-Page-Limit"] == "1"
    assert len(page.json()) == 1

    for params in ({"sort": "bogus"}, {"risk_tier": "extreme"}, {"state": "NOPE"}):
        bad = await client.get("/api/v1/tickets", params=params)
        assert bad.status_code == 422, params


async def test_ticket_list_needs_human_filter(
    client: AsyncClient, repo: Repository, database: Database
) -> None:
    async with database.session() as session:
        session.add(Ticket(repo_id=repo.id, title="Waiting on review", status="HUMAN_REVIEW"))
        session.add(Ticket(repo_id=repo.id, title="Still building", status="BUILDING"))
        await session.commit()
    response = await client.get("/api/v1/tickets", params={"needs_human": "true"})
    assert response.status_code == 200
    assert response.headers["X-Total-Count"] == "1"
    assert [row["title"] for row in response.json()] == ["Waiting on review"]
