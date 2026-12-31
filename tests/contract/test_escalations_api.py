"""Contract: the escalation inbox endpoints (D-3.6)."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from studio_api.app import create_app
from studio_core.config import Settings, load_settings
from studio_core.enums import EscalationStatus
from studio_db import Database, Repository, sqlite_memory
from studio_db.models import Escalation
from studio_employees.schemas import EscalationRequest
from studio_orchestrator.escalations import raise_escalation
from studio_orchestrator.tickets import TicketService

pytestmark = pytest.mark.contract

HUMAN_TOKEN = "test-human-token"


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
async def escalation_id(database: Database) -> str:
    async with database.session() as session:
        repo = Repository(name="demo", local_path="/tmp/demo", default_branch="main")
        session.add(repo)
        await session.flush()
        ticket = await TicketService(session).create(
            repo_id=repo.id, title="Fix add()", body="add() subtracts instead of adding."
        )
        row = await raise_escalation(
            session,
            ticket_id=ticket.id,
            request=EscalationRequest(
                question="Should add() accept strings?",
                options=["Numbers only", "Strings too"],
                recommendation="Numbers only",
            ),
        )
        await session.commit()
        return row.id


async def test_open_escalations_are_listed(client: AsyncClient, escalation_id: str) -> None:
    response = await client.get("/api/v1/escalations", params={"status": "open"})
    assert response.status_code == 200
    rows = response.json()
    assert [r["id"] for r in rows] == [escalation_id]
    assert rows[0]["options"][0]["text"] == "Numbers only"


async def test_answering_requires_the_human_token(client: AsyncClient, escalation_id: str) -> None:
    response = await client.post(
        f"/api/v1/escalations/{escalation_id}/answer",
        json={"answer": "Numbers only", "answered_by": "dev"},
    )
    assert response.status_code in (401, 403)


async def test_answering_closes_the_escalation(client: AsyncClient, escalation_id: str) -> None:
    response = await client.post(
        f"/api/v1/escalations/{escalation_id}/answer",
        json={"answer": "Numbers only", "answered_by": "dev"},
        headers={"Authorization": f"Bearer {HUMAN_TOKEN}"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == EscalationStatus.ANSWERED.value
    assert body["human_answer"] == "Numbers only"
    assert body["answered_by"] == "dev"


async def test_escalations_can_be_filtered_by_ticket(
    client: AsyncClient, escalation_id: str, database: Database
) -> None:
    async with database.session() as session:
        row = await session.get(Escalation, escalation_id)
        assert row is not None
        ticket_id = row.ticket_id
    matched = await client.get(
        "/api/v1/escalations", params={"status": "open", "ticket_id": ticket_id}
    )
    assert matched.status_code == 200
    assert [r["id"] for r in matched.json()] == [escalation_id]
    other = await client.get(
        "/api/v1/escalations", params={"status": "open", "ticket_id": "no-such-ticket"}
    )
    assert other.status_code == 200
    assert other.json() == []
