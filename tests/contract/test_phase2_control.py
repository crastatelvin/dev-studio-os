"""Contract tests for Phase 2: metrics, audit explorer, evals, notifications, status."""

from __future__ import annotations

import datetime as dt
from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from studio_api.app import create_app
from studio_core.config import Settings, load_settings
from studio_db import Database, EvalCase, EvalRun, Repository, sqlite_memory
from studio_db.models import AuditLog, CostLedger, Escalation, QueueJob, Ticket
from studio_integrity.audit import Ledger

pytestmark = pytest.mark.contract

HUMAN_TOKEN = "phase2-human-token"
HUMAN_AUTH = {"Authorization": f"Bearer {HUMAN_TOKEN}"}


@pytest.fixture()
async def settings() -> Settings:
    return load_settings().model_copy(
        update={"audit_chain_key": "phase2-anchor-key", "human_token": HUMAN_TOKEN}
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


async def _repo(database: Database, name: str) -> Repository:
    async with database.session() as session:
        row = Repository(name=name, local_path=f"/tmp/{name}", default_branch="main")
        session.add(row)
        await session.commit()
        return row


async def test_metrics_contract_windows_repos_and_empty_semantics(
    client: AsyncClient, database: Database
) -> None:
    empty = await client.get("/api/v1/metrics")
    assert empty.status_code == 200
    body = empty.json()
    assert body["has_data"] is False
    assert body["tickets_total"] == 0
    assert body["cost_per_merged_ticket_usd"] is None
    assert body["change_failure_rate"] is None
    assert "definitions" in body

    repo_a = await _repo(database, "alpha")
    repo_b = await _repo(database, "beta")
    now = dt.datetime.now(dt.UTC)
    old = now - dt.timedelta(days=40)
    async with database.session() as session:
        merged = Ticket(
            repo_id=repo_a.id,
            title="Merged fast",
            status="MERGED",
            attempt_count=1,
            review_started_at=now - dt.timedelta(minutes=10),
            review_finished_at=now,
        )
        reverted = Ticket(
            repo_id=repo_a.id,
            title="Reverted",
            status="REVERTED",
            attempt_count=2,
            review_started_at=now - dt.timedelta(minutes=30),
            review_finished_at=now - dt.timedelta(minutes=10),
        )
        tampered = Ticket(repo_id=repo_a.id, title="Tampered", status="BLOCKED_TAMPER")
        reviewing = Ticket(repo_id=repo_b.id, title="In review", status="REVIEWING")
        old_merged = Ticket(
            repo_id=repo_b.id,
            title="Old merge",
            status="MERGED",
            attempt_count=1,
            created_at=old,
            updated_at=old,
        )
        session.add_all([merged, reverted, tampered, reviewing, old_merged])
        await session.flush()
        session.add_all(
            [
                CostLedger(ticket_id=merged.id, usd_cost=1.0, ts=now),
                CostLedger(ticket_id=reverted.id, usd_cost=3.0, ts=now),
                CostLedger(ticket_id=old_merged.id, usd_cost=5.0, ts=old),
            ]
        )
        await session.commit()

    all_time = (await client.get("/api/v1/metrics")).json()
    assert all_time["tickets_total"] == 5
    assert all_time["tickets_merged"] == 2
    assert all_time["tickets_reverted"] == 1
    assert all_time["tickets_tampered"] == 1
    assert all_time["wip_review_pressure"] == 1
    assert all_time["total_cost_usd"] == pytest.approx(9.0)
    assert all_time["cost_per_merged_ticket_usd"] == pytest.approx(4.5)
    assert all_time["change_failure_rate"] == pytest.approx(0.3333, abs=0.0001)
    assert all_time["rework_rate"] == pytest.approx(0.2)
    assert all_time["review_minutes_avg"] == pytest.approx(15.0)
    assert all_time["pass_at_1"] == pytest.approx(1.0)
    assert len(all_time["by_repo"]) == 2
    alpha = next(row for row in all_time["by_repo"] if row["name"] == "alpha")
    beta = next(row for row in all_time["by_repo"] if row["name"] == "beta")
    assert alpha["tickets_total"] == 3
    assert beta["tickets_total"] == 2
    assert beta["total_cost_usd"] == pytest.approx(5.0)

    recent = (await client.get("/api/v1/metrics", params={"window": "24h"})).json()
    assert recent["tickets_total"] == 4
    assert recent["tickets_merged"] == 1
    assert recent["total_cost_usd"] == pytest.approx(4.0)
    assert recent["cost_per_merged_ticket_usd"] == pytest.approx(4.0)
    assert recent["change_failure_rate"] == pytest.approx(0.5)

    scoped = (
        await client.get("/api/v1/metrics", params={"window": "all", "repo_id": repo_a.id})
    ).json()
    assert scoped["tickets_total"] == 3
    assert len(scoped["by_repo"]) == 1

    assert (await client.get("/api/v1/metrics", params={"window": "bogus"})).status_code == 422
    assert (await client.get("/api/v1/metrics", params={"repo_id": "missing"})).status_code == 404


async def test_audit_explorer_filters_paginates_and_rejects_bad_filters(
    client: AsyncClient, database: Database
) -> None:
    async with database.session() as session:
        ledger = Ledger(session)
        await ledger.append("ticket.created", "human", {"title": "one"}, ticket_id="ticket-a")
        await ledger.append("ticket.updated", "human", {"title": "two"}, ticket_id="ticket-b")
        await ledger.append("ticket.updated", "architect", {"title": "three"}, ticket_id="ticket-a")
        await session.commit()

    filtered = await client.get("/api/v1/audit", params={"ticket_id": "ticket-a"})
    assert filtered.status_code == 200
    assert filtered.headers["X-Total-Count"] == "2"
    assert {row["ticket_id"] for row in filtered.json()} == {"ticket-a"}

    first = await client.get("/api/v1/audit", params={"limit": 1, "offset": 0})
    second = await client.get("/api/v1/audit", params={"limit": 1, "offset": 1})
    assert first.headers["X-Total-Count"] == "3"
    assert first.json()[0]["seq"] != second.json()[0]["seq"]

    by_event = await client.get("/api/v1/audit", params={"event": "ticket.created"})
    assert by_event.headers["X-Total-Count"] == "1"
    bad_event = await client.get("/api/v1/audit", params={"event": "Bad Event"})
    assert bad_event.status_code == 422
    bad_range = await client.get(
        "/api/v1/audit",
        params={"since": "2026-01-02T00:00:00Z", "until": "2026-01-01T00:00:00Z"},
    )
    assert bad_range.status_code == 422


async def test_eval_run_list_and_regression_cases(client: AsyncClient, database: Database) -> None:
    repo = await _repo(database, "eval-repo")
    async with database.session() as session:
        ticket = Ticket(repo_id=repo.id, title="Regression source", status="REVERTED")
        session.add(ticket)
        await session.flush()
        comparison = {
            "suite": "golden",
            "batch_id": "batch-2",
            "profiles": [
                {"profile": "a@v1", "on_frontier": True},
                {"profile": "b@v1", "on_frontier": False},
            ],
            "pareto_frontier": ["a@v1"],
            "chart": {"x": "median_cost_usd", "y": "pass_at_1", "points": []},
        }
        run = EvalRun(
            suite="golden",
            model_id="a",
            passed=2,
            failed=1,
            total=3,
            pass_rate=0.6667,
            usd_cost=0.2,
            duration_ms=1000,
            detail={"batch_id": "batch-2", "comparison": comparison},
        )
        session.add(run)
        await session.flush()
        case = EvalCase(
            repo_id=repo.id,
            source_ticket_id=ticket.id,
            base_commit_sha="abc123",
            prompt_spec={"title": "regression"},
            sealed_eval_patch="diff",
            difficulty="HARD",
        )
        session.add(case)
        await session.commit()
        run_id = run.id

    listing = await client.get("/api/v1/evals/runs")
    assert listing.status_code == 200
    rows = listing.json()
    assert rows[0]["id"] == run_id
    assert rows[0]["batch_id"] == "batch-2"
    assert rows[0]["candidate_count"] == 2

    detail = await client.get(f"/api/v1/evals/runs/{run_id}")
    assert detail.status_code == 200
    assert detail.json()["regression_cases"][0]["source_ticket_id"] == ticket.id


async def test_notifications_dedupe_and_persist_read_state(
    client: AsyncClient, database: Database
) -> None:
    repo = await _repo(database, "notify-repo")
    async with database.session() as session:
        ticket = Ticket(repo_id=repo.id, title="Needs judgment", status="HUMAN_REVIEW")
        session.add(ticket)
        await session.flush()
        session.add(
            Escalation(
                ticket_id=ticket.id,
                kind="BLOCKER",
                question="Should we ship the fallback?",
                status="open",
            )
        )
        await session.commit()
        ticket_id = ticket.id

    first = await client.get("/api/v1/notifications")
    second = await client.get("/api/v1/notifications")
    assert first.status_code == 200
    assert len(first.json()["items"]) >= 2
    assert [item["id"] for item in first.json()["items"]] == [
        item["id"] for item in second.json()["items"]
    ]
    unread = first.json()["unread_count"]
    target = next(item for item in first.json()["items"] if item["id"].startswith("escalation:"))
    assert target["href"].startswith("/inbox?id=")
    assert target["ticket_id"] == ticket_id

    denied = await client.post(f"/api/v1/notifications/{target['id']}/read")
    assert denied.status_code == 403
    marked = await client.post(f"/api/v1/notifications/{target['id']}/read", headers=HUMAN_AUTH)
    assert marked.status_code == 200
    after = await client.get("/api/v1/notifications")
    assert after.json()["unread_count"] == unread - 1
    assert next(item for item in after.json()["items"] if item["id"] == target["id"])["read"]

    all_read = await client.post("/api/v1/notifications/read-all", headers=HUMAN_AUTH)
    assert all_read.status_code == 200
    assert all_read.json()["unread_count"] == 0
    final = await client.get("/api/v1/notifications")
    assert final.json()["unread_count"] == 0


async def test_status_reports_queue_lease_and_no_secrets(
    client: AsyncClient, database: Database, settings: Settings
) -> None:
    now = dt.datetime.now(dt.UTC)
    async with database.session() as session:
        repo = Repository(name="ops-repo", local_path="/tmp/ops-repo", default_branch="main")
        session.add(repo)
        await session.flush()
        ticket = Ticket(repo_id=repo.id, title="Work", status="BUILDING")
        session.add(ticket)
        await session.flush()
        session.add(
            QueueJob(
                ticket_id=ticket.id,
                status="running",
                lease_owner="worker-7",
                lease_expires_at=now + dt.timedelta(minutes=2),
            )
        )
        await session.commit()

    response = await client.get("/api/v1/status")
    assert response.status_code == 200
    body = response.json()
    assert body["api"] == "reachable"
    assert body["database"] is True
    assert body["audit_chain_ok"] is True
    assert body["queue"]["running"] >= 1
    assert body["worker"]["active_leases"] >= 1
    assert body["worker"]["status"] == "active"
    assert "worker-7" in body["worker"]["lease_owners"]
    text = response.text
    assert settings.human_token not in text
    assert settings.audit_chain_key not in text
    assert "api_key" not in text.lower()

    async with database.session() as session:
        rows = (await session.scalars(select(AuditLog))).all()
    assert rows == []
