"""API contract tests against the real ASGI app, not a mocked router.

These drive the app through httpx's ASGI transport, so FastAPI's dependency wiring,
the lifespan, the exception mapping, and the audited transition service are all
exercised together. A test that mocked the service would pass while the wiring was
broken, which is the failure mode most likely to reach production.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from studio_api.app import create_app
from studio_core.config import Settings, load_settings
from studio_db import Database, Repository, sqlite_memory


@pytest.fixture
async def settings() -> Settings:
    return load_settings()


@pytest.fixture
async def database() -> AsyncIterator[Database]:
    db = await sqlite_memory()
    yield db
    await db.close()


@pytest.fixture
async def client(settings: Settings, database: Database) -> AsyncIterator[AsyncClient]:
    app = create_app(settings=settings, database=database)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://studio") as http:
        yield http


@pytest.fixture
async def repo(database: Database) -> Repository:
    async with database.session() as session:
        repository = Repository(name="demo", local_path="/tmp/demo-repo", default_branch="main")
        session.add(repository)
        await session.flush()
        return repository


async def _new_ticket(client: AsyncClient, repo_id: str, **overrides: object) -> dict:
    body = {"repo_id": repo_id, "title": "Add rate limiting", **overrides}
    resp = await client.post("/tickets", json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


# --- health -------------------------------------------------------------------


async def test_healthz_reports_a_verifying_chain(client: AsyncClient) -> None:
    resp = await client.get("/healthz")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["audit_chain_ok"] is True
    assert body["config_violations"] == []


# --- tickets ------------------------------------------------------------------


async def test_create_ticket_uses_config_appetite(
    client: AsyncClient, repo: Repository, settings: Settings
) -> None:
    body = await _new_ticket(client, repo.id)
    assert body["status"] == "INTAKE"
    # Appetite comes from config, so a ticket cannot be created without bounds (DS-07).
    assert body["max_attempts"] == settings.appetite_defaults.max_attempts
    assert body["max_cost_usd"] == settings.appetite_defaults.max_cost_usd
    assert body["cost_spent_usd"] == 0


async def test_create_rejects_empty_title(client: AsyncClient, repo: Repository) -> None:
    resp = await client.post("/tickets", json={"repo_id": repo.id, "title": ""})
    assert resp.status_code == 422


async def test_create_rejects_bounds_violation(client: AsyncClient, repo: Repository) -> None:
    """max_attempts is capped at 10 by both schema and database."""
    resp = await client.post(
        "/tickets", json={"repo_id": repo.id, "title": "x", "max_attempts": 99}
    )
    assert resp.status_code == 422


async def test_get_ticket(client: AsyncClient, repo: Repository) -> None:
    created = await _new_ticket(client, repo.id)
    resp = await client.get(f"/tickets/{created['id']}")
    assert resp.status_code == 200
    assert resp.json()["id"] == created["id"]


async def test_unknown_ticket_is_404(client: AsyncClient) -> None:
    resp = await client.get("/tickets/does-not-exist")
    assert resp.status_code == 404
    assert resp.json()["code"] == "studio.ticket.not_found"


# --- transitions --------------------------------------------------------------


async def test_transition_moves_state_and_returns_audit_seq(
    client: AsyncClient, repo: Repository
) -> None:
    ticket = await _new_ticket(client, repo.id)
    resp = await client.post(
        f"/tickets/{ticket['id']}/transition",
        json={"to": "SPEC_DRAFTING", "actor": "architect"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["from_state"] == "INTAKE"
    assert body["to_state"] == "SPEC_DRAFTING"
    assert body["audit_seq"] >= 2  # creation was seq 1


async def test_illegal_transition_is_409_not_500(client: AsyncClient, repo: Repository) -> None:
    """A well-formed request the machine refuses is a conflict, not a server error."""
    ticket = await _new_ticket(client, repo.id)
    resp = await client.post(
        f"/tickets/{ticket['id']}/transition",
        json={"to": "MERGED", "actor": "human"},
    )
    assert resp.status_code == 409
    assert resp.json()["code"] == "studio.ticket"


async def test_unauthorised_role_is_409(client: AsyncClient, repo: Repository) -> None:
    ticket = await _new_ticket(client, repo.id)
    await client.post(
        f"/tickets/{ticket['id']}/transition",
        json={"to": "SPEC_DRAFTING", "actor": "architect"},
    )
    await client.post(
        f"/tickets/{ticket['id']}/transition",
        json={"to": "SPEC_REVIEW", "actor": "architect"},
    )
    resp = await client.post(
        f"/tickets/{ticket['id']}/transition",
        json={"to": "SPEC_APPROVED", "actor": "builder"},
    )
    assert resp.status_code == 409
    assert "may not drive" in resp.json()["message"]


async def test_unknown_destination_state_is_422(client: AsyncClient, repo: Repository) -> None:
    ticket = await _new_ticket(client, repo.id)
    resp = await client.post(
        f"/tickets/{ticket['id']}/transition",
        json={"to": "NOT_A_STATE", "actor": "human"},
    )
    assert resp.status_code == 422


async def test_legal_moves_reflect_the_actor(client: AsyncClient, repo: Repository) -> None:
    ticket = await _new_ticket(client, repo.id)
    human = (await client.get(f"/tickets/{ticket['id']}/moves", params={"actor": "human"})).json()
    builder = (
        await client.get(f"/tickets/{ticket['id']}/moves", params={"actor": "builder"})
    ).json()
    assert "SPEC_DRAFTING" in human["moves"]
    assert "SPEC_DRAFTING" not in builder["moves"]


# --- audit --------------------------------------------------------------------


async def test_audit_history_records_creation_and_transition(
    client: AsyncClient, repo: Repository
) -> None:
    ticket = await _new_ticket(client, repo.id)
    await client.post(
        f"/tickets/{ticket['id']}/transition",
        json={"to": "SPEC_DRAFTING", "actor": "architect"},
    )
    resp = await client.get(f"/audit/{ticket['id']}")
    assert resp.status_code == 200
    events = [row["event"] for row in resp.json()]
    assert events == ["ticket.created", "INTAKE->SPEC_DRAFTING"]
    # Ledger order is sequence order.
    seqs = [row["seq"] for row in resp.json()]
    assert seqs == sorted(seqs)


async def test_audit_verify_reports_ok(client: AsyncClient, repo: Repository) -> None:
    await _new_ticket(client, repo.id)
    resp = await client.get("/audit/verify")
    assert resp.status_code == 200
    assert resp.json() == {"ok": True, "first_bad_seq": None}


# --- listing ------------------------------------------------------------------


async def test_list_filters_by_status(client: AsyncClient, repo: Repository) -> None:
    ticket = await _new_ticket(client, repo.id)
    await client.post(
        f"/tickets/{ticket['id']}/transition",
        json={"to": "SPEC_DRAFTING", "actor": "architect"},
    )
    intake = (await client.get("/tickets", params={"state": "INTAKE"})).json()
    drafting = (await client.get("/tickets", params={"state": "SPEC_DRAFTING"})).json()
    assert [t["id"] for t in intake] == []
    assert [t["id"] for t in drafting] == [ticket["id"]]


async def test_list_orders_by_priority(client: AsyncClient, repo: Repository) -> None:
    low = await _new_ticket(client, repo.id, title="low", priority=200)
    high = await _new_ticket(client, repo.id, title="high", priority=10)
    rows = (await client.get("/tickets")).json()
    ids = [t["id"] for t in rows]
    assert ids.index(high["id"]) < ids.index(low["id"])


async def test_list_rejects_unknown_state(client: AsyncClient) -> None:
    """A typo'd filter must not return [] -- that reads as 'no work'."""
    resp = await client.get("/tickets", params={"state": "NOPE"})
    assert resp.status_code == 422


# --- stages / execution boundary ----------------------------------------------


async def test_run_endpoint_is_503_without_a_runner(client: AsyncClient, repo: Repository) -> None:
    """Better to say 'not ready' than to return 200 having done nothing."""
    ticket = await _new_ticket(client, repo.id)
    resp = await client.post(f"/tickets/{ticket['id']}/run", params={"role": "architect"})
    assert resp.status_code == 503
    assert "no stage runner" in resp.json()["detail"]


async def test_run_endpoint_404s_for_unknown_ticket(settings: Settings, database: Database) -> None:
    """A typo'd id must fail fast, before any orchestrator work is attempted."""
    from studio_api.routes.stages import StageRunner

    class _Runner:
        async def run_stage(self, ticket_id: str, role: str) -> dict[str, object]:
            return {"ran": role}

    app = create_app(settings=settings, database=database)
    app.state.runner = _Runner()
    assert isinstance(app.state.runner, StageRunner)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://studio") as http:
        resp = await http.post("/tickets/missing/run", params={"role": "architect"})
    assert resp.status_code == 404


async def test_stage_runs_empty_for_new_ticket(client: AsyncClient, repo: Repository) -> None:
    ticket = await _new_ticket(client, repo.id)
    resp = await client.get(f"/tickets/{ticket['id']}/stages")
    assert resp.status_code == 200
    assert resp.json() == []


# --- repositories -------------------------------------------------------------


async def test_create_and_list_repository(client: AsyncClient) -> None:
    resp = await client.post("/repositories", json={"name": "svc", "local_path": "/tmp/svc"})
    assert resp.status_code == 201
    rows = (await client.get("/repositories")).json()
    assert any(r["name"] == "svc" for r in rows)
