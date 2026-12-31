"""Contract: Prometheus scrape endpoint (D-4.7)."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from studio_api.app import create_app
from studio_core.config import Settings, load_settings
from studio_core.metrics import record_egress_dropped, reset_egress_dropped
from studio_db import Database, Repository, sqlite_memory
from studio_orchestrator.tickets import TicketService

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


async def test_prometheus_metrics_expose_alert_signals(
    client: AsyncClient, database: Database
) -> None:
    reset_egress_dropped()
    record_egress_dropped(2)
    async with database.session() as session:
        repo = Repository(name="demo", local_path="/tmp/demo", default_branch="main")
        session.add(repo)
        await session.flush()
        ticket = await TicketService(session).create(
            repo_id=repo.id, title="Budget test", max_cost_usd=2.0
        )
        ticket.cost_spent_usd = 1.5
        await session.commit()
        ticket_id = ticket.id

    response = await client.get("/observability/metrics")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    body = response.text
    assert "studio_audit_chain_valid 1" in body
    assert "studio_tamper_attempts_total 0" in body
    assert "studio_egress_dropped_total 2" in body
    assert f'studio_budget_utilization_ratio{{ticket_id="{ticket_id}"}} 0.750000' in body
    assert 'studio_tickets_total{status="INTAKE"} 1' in body
    reset_egress_dropped()
