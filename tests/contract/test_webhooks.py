"""Contract: HMAC-verified GitHub webhooks (D-4.2)."""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
from collections.abc import AsyncIterator
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from studio_api.app import create_app
from studio_core.config import Settings, load_settings
from studio_db import Database, EvalCase, Repository, sqlite_memory
from studio_db.models import AuditLog, HumanDecision, Ticket
from studio_orchestrator.tickets import TicketService

pytestmark = pytest.mark.contract

WEBHOOK_SECRET = "webhook-test-secret"


@pytest.fixture()
async def settings() -> Settings:
    base = load_settings()
    github = base.github.model_copy(update={"webhook_secret": WEBHOOK_SECRET})
    return base.model_copy(update={"audit_chain_key": "test-anchor-key", "github": github})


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
        repository = Repository(name="demo", local_path="/tmp/demo", github_full_name="acme/demo")
        session.add(repository)
        await session.flush()
        return repository


@pytest.fixture()
async def ticket(database: Database, repo: Repository) -> Ticket:
    async with database.session() as session:
        row = await TicketService(session).create(
            repo_id=repo.id,
            title="Add pagination helper",
            body="Expose paginate(items, page_size).",
        )
        await session.commit()
        return row


def signed(body: dict[str, Any], *, secret: str = WEBHOOK_SECRET) -> tuple[bytes, dict[str, str]]:
    raw = json.dumps(body).encode("utf-8")
    digest = hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
    return raw, {"X-Hub-Signature-256": f"sha256={digest}", "Content-Type": "application/json"}


async def deliver(
    client: AsyncClient,
    event: str,
    body: dict[str, Any],
    *,
    secret: str = WEBHOOK_SECRET,
) -> Any:
    raw, headers = signed(body, secret=secret)
    return await client.post(
        "/webhooks/github", content=raw, headers={**headers, "X-GitHub-Event": event}
    )


def issue_payload(number: int, *, labels: list[str]) -> dict[str, Any]:
    return {
        "action": "labeled",
        "repository": {"full_name": "acme/demo"},
        "issue": {
            "number": number,
            "title": f"Issue {number}",
            "body": "Please fix the pager.",
            "labels": [{"name": label} for label in labels],
        },
    }


def pr_payload(
    *,
    html_url: str,
    title: str = "Add pagination helper",
    body: str = "",
    merged: bool = True,
    action: str = "closed",
    labels: list[str] | None = None,
    base_sha: str = "b" * 40,
) -> dict[str, Any]:
    return {
        "action": action,
        "repository": {"full_name": "acme/demo"},
        "pull_request": {
            "number": 7,
            "title": title,
            "body": body,
            "merged": merged,
            "html_url": html_url,
            "merge_commit_sha": "c" * 40,
            "merged_by": {"login": "dev-humar"},
            "head": {"ref": "studio/ticket-1"},
            "base": {"ref": "main", "sha": base_sha},
            "labels": [{"name": label} for label in (labels or [])],
        },
    }


# --- signature gate -----------------------------------------------------------


async def test_missing_signature_returns_401(client: AsyncClient) -> None:
    response = await client.post(
        "/webhooks/github",
        content=b'{"zen":"keep it logically awesome"}',
        headers={"Content-Type": "application/json", "X-GitHub-Event": "issues"},
    )
    assert response.status_code == 401


async def test_invalid_signature_returns_401_and_ingests_nothing(
    client: AsyncClient, database: Database
) -> None:
    response = await deliver(
        client, "issues", issue_payload(42, labels=["studio:ready"]), secret="wrong-secret"
    )
    assert response.status_code == 401
    async with database.session() as session:
        assert (await session.scalars(select(Ticket))).all() == []


async def test_valid_signature_unknown_event_is_ignored(client: AsyncClient) -> None:
    response = await deliver(client, "ping", {"zen": "hello"})
    assert response.status_code == 200
    assert response.json()["status"] == "ignored"


# --- issue ingest -------------------------------------------------------------


async def test_labeled_issue_creates_a_ticket_idempotently(
    client: AsyncClient, database: Database, repo: Repository
) -> None:
    payload = issue_payload(42, labels=["studio:ready"])
    first = await deliver(client, "issues", payload)
    assert first.status_code == 200
    body = first.json()
    assert body["status"] == "ingested"
    ticket_id = body["ticket_id"]

    second = await deliver(client, "issues", payload)
    assert second.status_code == 200
    assert second.json() == {"status": "duplicate", "ticket_id": ticket_id}

    async with database.session() as session:
        rows = list(await session.scalars(select(Ticket)))
        assert len(rows) == 1
        assert rows[0].external_id == "github:42"
        assert rows[0].title == "Issue 42"
        assert rows[0].repo_id == repo.id


async def test_issue_without_ready_label_is_ignored(client: AsyncClient) -> None:
    response = await deliver(client, "issues", issue_payload(43, labels=["bug"]))
    assert response.status_code == 200
    assert response.json() == {"status": "ignored", "reason": "label_not_ready"}


# --- PR merge tracking --------------------------------------------------------


async def test_merged_pr_records_human_review_minutes(
    client: AsyncClient, database: Database, ticket: Ticket
) -> None:
    started = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=5)
    async with database.session() as session:
        row = await session.get(Ticket, ticket.id)
        assert row is not None
        row.pr_url = "https://github.com/acme/demo/pull/7"
        row.review_started_at = started
        await session.commit()

    response = await deliver(client, "pull_request", pr_payload(html_url=row.pr_url))
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "processed"
    assert body["revert"] is False
    assert body["ticket_id"] == ticket.id
    assert body["review_seconds"] >= 295

    async with database.session() as session:
        updated = await session.get(Ticket, ticket.id)
        assert updated is not None
        assert updated.review_finished_at is not None
        assert updated.merged_commit == "c" * 40
        decisions = list(
            await session.scalars(select(HumanDecision).where(HumanDecision.ticket_id == ticket.id))
        )
        assert len(decisions) == 1
        assert decisions[0].decision == "merge"
        assert decisions[0].actor == "dev-humar"
        assert decisions[0].review_seconds is not None
        assert decisions[0].payload["human_review_minutes"] >= 4.9
        events = list(
            await session.scalars(select(AuditLog).where(AuditLog.ticket_id == ticket.id))
        )
        assert any(row.event == "ticket.merged" for row in events)


# --- DS-10: revert creates an eval_cases candidate ----------------------------


async def test_revert_webhook_creates_eval_case(
    client: AsyncClient, database: Database, ticket: Ticket, repo: Repository
) -> None:
    async with database.session() as session:
        row = await session.get(Ticket, ticket.id)
        assert row is not None
        row.pr_url = "https://github.com/acme/demo/pull/7"
        row.base_commit = "b" * 40
        row.sealed_manifest = {"tests/acceptance/test_pager.py": "d" * 64}
        await session.commit()

    payload = pr_payload(
        html_url=row.pr_url,
        title='Revert "Add pagination helper"',
        body=(
            "Reverts acme/demo#7.\n\nThis reverts commit cccccccccccccccccccccccccccccccccccccccc."
        ),
    )
    response = await deliver(client, "pull_request", payload)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "processed"
    assert body["revert"] is True
    assert body["ticket_id"] == ticket.id
    eval_case_id = body["eval_case_id"]

    async with database.session() as session:
        case = await session.get(EvalCase, eval_case_id)
        assert case is not None
        assert case.repo_id == repo.id
        assert case.source_ticket_id == ticket.id
        assert case.base_commit_sha == "b" * 40
        assert case.difficulty == "MEDIUM"
        assert case.prompt_spec["source"] == "revert"
        assert case.prompt_spec["ticket_title"] == "Add pagination helper"
        assert case.prompt_spec["revert_pr"] == "https://github.com/acme/demo/pull/7"
        assert "test_pager.py" in case.sealed_eval_patch
        decision = await session.scalar(
            select(HumanDecision).where(HumanDecision.ticket_id == ticket.id)
        )
        assert decision is not None and decision.decision == "revert"

    # Re-delivery is idempotent: the same case is returned, not duplicated.
    again = await deliver(client, "pull_request", payload)
    assert again.status_code == 200
    assert again.json()["eval_case_id"] == eval_case_id
    async with database.session() as session:
        assert len(list(await session.scalars(select(EvalCase)))) == 1


async def test_hotfix_label_revert_creates_eval_case_without_ticket(
    client: AsyncClient, database: Database, repo: Repository
) -> None:
    payload = pr_payload(
        html_url="https://github.com/acme/demo/pull/9",
        title="Emergency patch",
        labels=["hotfix"],
        base_sha="e" * 40,
    )
    response = await deliver(client, "pull_request", payload)
    assert response.status_code == 200
    body = response.json()
    assert body["revert"] is True
    async with database.session() as session:
        case = await session.get(EvalCase, body["eval_case_id"])
        assert case is not None
        assert case.repo_id == repo.id
        assert case.source_ticket_id is None
        assert case.base_commit_sha == "e" * 40
