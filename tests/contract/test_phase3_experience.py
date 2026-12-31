"""Contract tests for Phase 3: Scribe briefing and inline review comments."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from studio_api.app import create_app
from studio_core.config import Settings, load_settings
from studio_db import BlobStore, Database, Repository, sqlite_memory
from studio_db.models import AuditLog, CheckResult, StageRun, Ticket
from studio_integrity.audit import Ledger

pytestmark = pytest.mark.contract

HUMAN_TOKEN = "phase3-human-token"
HUMAN_AUTH = {"Authorization": f"Bearer {HUMAN_TOKEN}"}


@pytest.fixture()
async def settings(tmp_path: Path) -> Settings:
    blob_dir = tmp_path / "blobs"
    blob_dir.mkdir(parents=True, exist_ok=True)
    return load_settings().model_copy(
        update={
            "audit_chain_key": "phase3-anchor-key",
            "human_token": HUMAN_TOKEN,
            "blob_dir": str(blob_dir),
        }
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
async def ticket(database: Database) -> Ticket:
    async with database.session() as session:
        repo = Repository(name="phase3-repo", local_path="/tmp/phase3-repo", default_branch="main")
        session.add(repo)
        await session.flush()
        row = Ticket(repo_id=repo.id, title="Pagination helper", status="HUMAN_REVIEW")
        session.add(row)
        await session.commit()
        return row


async def test_review_comment_roundtrip_validation_and_audit(
    client: AsyncClient, ticket: Ticket, database: Database
) -> None:
    created = await client.post(
        f"/api/v1/tickets/{ticket.id}/comments",
        json={
            "file_path": "src/pager.py",
            "line": 2,
            "side": "new",
            "body": "Check the off-by-one.",
        },
        headers=HUMAN_AUTH,
    )
    assert created.status_code == 201
    comment = created.json()
    assert comment["author"] == "human"
    assert comment["file_path"] == "src/pager.py"

    listed = await client.get(f"/api/v1/tickets/{ticket.id}/comments")
    assert listed.status_code == 200
    assert [row["id"] for row in listed.json()] == [comment["id"]]

    reply = await client.post(
        f"/api/v1/tickets/{ticket.id}/comments",
        json={
            "file_path": "src/pager.py",
            "line": 2,
            "side": "new",
            "body": "Confirmed with the zero-page case.",
            "parent_id": comment["id"],
        },
        headers=HUMAN_AUTH,
    )
    assert reply.status_code == 201
    assert reply.json()["parent_id"] == comment["id"]

    resolved = await client.post(
        f"/api/v1/tickets/{ticket.id}/comments/{comment['id']}/resolve",
        headers=HUMAN_AUTH,
    )
    assert resolved.status_code == 200
    assert resolved.json()["resolved_at"] is not None

    denied = await client.post(
        f"/api/v1/tickets/{ticket.id}/comments",
        json={"file_path": "src/pager.py", "line": 2, "side": "new", "body": "No token"},
    )
    assert denied.status_code == 403

    for path_value in ("../outside.py", "/tmp/absolute.py", "src\\win.py", "src//x.py"):
        invalid = await client.post(
            f"/api/v1/tickets/{ticket.id}/comments",
            json={"file_path": path_value, "line": 1, "side": "old", "body": "bad path"},
            headers=HUMAN_AUTH,
        )
        assert invalid.status_code == 422, path_value

    async with database.session() as session:
        rows = (await session.scalars(select(AuditLog).order_by(AuditLog.seq.asc()))).all()
    assert [row.event for row in rows] == ["comment.created", "comment.created", "comment.resolved"]
    assert all("body" not in row.payload or "body" == "unused" for row in rows)
    assert rows[0].payload["file_path"] == "src/pager.py"
    assert rows[0].ticket_id == ticket.id


async def test_scribe_briefing_cites_real_checks_and_audit_rows(
    client: AsyncClient, ticket: Ticket, database: Database, settings: Settings
) -> None:
    packet = {
        "title": "Pagination helper with proof",
        "summary": "Computed the last page correctly.",
        "spec_checklist": [
            {
                "requirement_id": "REQ-1",
                "satisfied": True,
                "evidence": "Acceptance check returns one row for page size two.",
            }
        ],
        "checks": [
            {
                "name": "pytest-acceptance",
                "status": "pass",
                "exit_code": 0,
                "log_sha": "abcdef1",
            }
        ],
        "diff_stats": {"files_changed": 1, "insertions": 1, "deletions": 1},
        "risk_caveats": ["Zero page size needs a follow-up."],
        "rollback_note": "Revert the single commit.",
    }
    async with database.session() as session:
        blob = await BlobStore(settings.blob_dir).put_text(session, json.dumps(packet))
        check = CheckResult(
            ticket_id=ticket.id,
            kind="acceptance",
            name="pytest-acceptance",
            status="pass",
            exit_code=0,
        )
        session.add(check)
        await session.flush()
        session.add(
            StageRun(
                ticket_id=ticket.id,
                role="scribe",
                attempt=1,
                input_digest="scribe-digest-1",
                outcome="ok",
                model_id="mock-scribe",
                response_blob=blob,
            )
        )
        await Ledger(session).append("review.requested", "architect", {}, ticket_id=ticket.id)
        await session.commit()
        check_id = check.id

    response = await client.get(f"/api/v1/tickets/{ticket.id}/briefing")
    assert response.status_code == 200
    body = response.json()
    assert body["available"] is True
    assert body["proof"][0]["check_id"] == check_id
    assert any(citation["kind"] == "audit" for citation in body["citations"])
    assert any(citation["kind"] == "check" for citation in body["citations"])
    assert body["risk"] == ["Zero page size needs a follow-up."]
    assert body["rollback_note"] == "Revert the single commit."


async def test_scribe_briefing_is_hidden_when_absent(client: AsyncClient, ticket: Ticket) -> None:
    response = await client.get(f"/api/v1/tickets/{ticket.id}/briefing")
    assert response.status_code == 200
    assert response.json()["available"] is False
