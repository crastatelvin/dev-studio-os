"""Contract tests for Phase 4: enterprise collaboration and governance."""

from __future__ import annotations

import datetime as dt
import json
import urllib.parse
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from studio_api.app import create_app
from studio_api.deps import CSRF_COOKIE, SESSION_COOKIE, issue_session_token
from studio_api.oidc import OidcIdentity
from studio_core.config import Settings, load_settings
from studio_db import Database, Repository, sqlite_memory
from studio_db.models import AuditLog, CheckResult, EvalCase, Ticket

pytestmark = pytest.mark.contract

HUMAN_TOKEN = "phase4-admin-token"
ADMIN_AUTH = {"Authorization": f"Bearer {HUMAN_TOKEN}"}


@pytest.fixture()
async def settings(tmp_path: Path) -> Settings:
    blob_dir = tmp_path / "blobs"
    blob_dir.mkdir(parents=True, exist_ok=True)
    return load_settings().model_copy(
        update={
            "audit_chain_key": "phase4-anchor-key",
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
async def repo(database: Database) -> Repository:
    async with database.session() as session:
        row = Repository(name="phase4-repo", local_path="/tmp/phase4-repo", default_branch="main")
        session.add(row)
        await session.commit()
        return row


@pytest.fixture()
async def ticket(database: Database, repo: Repository) -> Ticket:
    async with database.session() as session:
        row = Ticket(repo_id=repo.id, title="Enterprise review", status="HUMAN_REVIEW")
        session.add(row)
        await session.commit()
        return row


def session_headers(settings: Settings, actor: str, role: str) -> tuple[dict[str, str], str]:
    csrf = "csrf-" + actor
    token = issue_session_token(
        settings,
        actor=actor,
        display_name=actor.title(),
        email=f"{actor}@example.test",
        role=role,
        csrf=csrf,
    )
    headers = {
        "Cookie": f"{SESSION_COOKIE}={token}; {CSRF_COOKIE}={csrf}",
        "X-CSRF-Token": csrf,
    }
    return headers, csrf


async def test_rbac_viewer_reviewer_admin_edges(
    client: AsyncClient,
    settings: Settings,
    repo: Repository,
    ticket: Ticket,
    database: Database,
) -> None:
    viewer_headers, _ = session_headers(settings, "viewer", "viewer")
    reviewer_headers, _ = session_headers(settings, "reviewer", "reviewer")

    denied = await client.post(
        "/api/v1/tickets",
        json={"repo_id": repo.id, "title": "Viewer cannot create"},
        headers=viewer_headers,
    )
    assert denied.status_code == 403

    no_csrf = await client.post(
        "/api/v1/tickets",
        json={"repo_id": repo.id, "title": "No csrf"},
        headers={"Cookie": reviewer_headers["Cookie"]},
    )
    assert no_csrf.status_code == 403

    allowed = await client.post(
        "/api/v1/tickets",
        json={"repo_id": repo.id, "title": "Reviewer can create"},
        headers=reviewer_headers,
    )
    assert allowed.status_code == 201

    reviewer_policy = await client.put(
        "/api/v1/policy",
        json={
            "document": {"lanes": {}, "appetite_defaults": {}, "trust_promotion": {}},
            "summary": "nope",
        },
        headers=reviewer_headers,
    )
    assert reviewer_policy.status_code == 403

    admin_policy = await client.get("/api/v1/policy", headers=ADMIN_AUTH)
    assert admin_policy.status_code == 200
    doc = admin_policy.json()["document"]
    doc["appetite_defaults"]["max_cost_usd"] = 3.0
    saved = await client.put(
        "/api/v1/policy",
        json={"document": doc, "summary": "Raise default appetite", "expected_version": 0},
        headers=ADMIN_AUTH,
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["version"] == 1

    me = await client.get("/api/v1/me", headers=viewer_headers)
    assert me.json()["roles"] == ["viewer"]
    assert "write" not in me.json()["capabilities"]


async def test_oidc_login_callback_session_and_logout(
    client: AsyncClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STUDIO_OIDC_ISSUER", "https://issuer.example.test")
    monkeypatch.setenv("STUDIO_OIDC_AUDIENCE", "studio")
    monkeypatch.setenv("STUDIO_OIDC_JWKS_URL", "https://issuer.example.test/jwks")
    monkeypatch.setenv(
        "STUDIO_OIDC_AUTHORIZATION_ENDPOINT", "https://issuer.example.test/authorize"
    )
    monkeypatch.setenv("STUDIO_OIDC_TOKEN_ENDPOINT", "https://issuer.example.test/token")
    monkeypatch.setenv("STUDIO_OIDC_CLIENT_ID", "studio-client")
    monkeypatch.setenv("STUDIO_OIDC_REDIRECT_URI", "http://studio/api/v1/auth/callback")

    async def fake_exchange(_config, code: str) -> str:
        assert code == "good-code"
        return "fake-id-token"

    async def fake_verify(_token: str, _config) -> OidcIdentity:
        return OidcIdentity(
            subject="sub-1",
            email="reviewer@example.test",
            name="Reviewer One",
            groups=("reviewers",),
        )

    monkeypatch.setattr("studio_api.routes.auth.exchange_code", fake_exchange)
    monkeypatch.setattr("studio_api.routes.auth.verify_oidc_token", fake_verify)

    login = await client.get("/api/v1/auth/login?next=/t/abc", follow_redirects=False)
    assert login.status_code == 302
    location = login.headers["location"]
    assert location.startswith("https://issuer.example.test/authorize?")
    state = urllib.parse.parse_qs(urllib.parse.urlparse(location).query)["state"][0]

    callback = await client.get(
        f"/api/v1/auth/callback?code=good-code&state={urllib.parse.quote(state)}",
        follow_redirects=False,
    )
    assert callback.status_code == 302
    assert callback.headers["location"] == "/t/abc"
    cookies = callback.headers.get_list("set-cookie")
    assert any(SESSION_COOKIE in item for item in cookies)
    assert any("HttpOnly" in item for item in cookies if SESSION_COOKIE in item)

    me = await client.get("/api/v1/me")
    assert me.json()["authenticated"] is True
    assert me.json()["roles"] == ["reviewer"]

    csrf_cookie = next(item for item in cookies if CSRF_COOKIE in item)
    csrf = csrf_cookie.split(CSRF_COOKIE + "=", 1)[1].split(";", 1)[0]
    logout_missing = await client.post("/api/v1/auth/logout")
    assert logout_missing.status_code == 403
    logout = await client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    assert logout.status_code == 200


async def test_claim_assignment_presence_and_concurrency(
    client: AsyncClient,
    settings: Settings,
    ticket: Ticket,
) -> None:
    first, _ = session_headers(settings, "rev-a", "reviewer")
    second, _ = session_headers(settings, "rev-b", "reviewer")

    claimed = await client.post(f"/api/v1/tickets/{ticket.id}/claim", json={}, headers=first)
    assert claimed.status_code == 200
    assert claimed.json()["claimed_by"] == "rev-a"

    conflict = await client.post(f"/api/v1/tickets/{ticket.id}/claim", json={}, headers=second)
    assert conflict.status_code == 409

    assigned = await client.post(
        f"/api/v1/tickets/{ticket.id}/assign",
        json={"assignee": "rev-b@example.test"},
        headers=ADMIN_AUTH,
    )
    assert assigned.status_code == 200
    assert assigned.json()["assignee"] == "rev-b@example.test"

    beat = await client.post(
        "/api/v1/presence/heartbeat",
        json={"ticket_id": ticket.id},
        headers=first,
    )
    assert beat.status_code == 200
    presence = await client.get("/api/v1/presence")
    assert any(actor["actor"] == "rev-a" for actor in presence.json()["actors"])


async def test_policy_l0_lock_and_trust_mode_guard(
    client: AsyncClient,
) -> None:
    policy = (await client.get("/api/v1/policy", headers=ADMIN_AUTH)).json()
    locked = policy["document"]
    locked["lanes"]["L0"]["globs"] = ["**/*"]
    response = await client.put(
        "/api/v1/policy",
        json={"document": locked, "summary": "break lock", "expected_version": 0},
        headers=ADMIN_AUTH,
    )
    assert response.status_code == 422

    auto = policy["document"]
    auto["trust_promotion"]["mode"] = "auto"
    response = await client.put(
        "/api/v1/policy",
        json={"document": auto, "summary": "auto promote", "expected_version": 0},
        headers=ADMIN_AUTH,
    )
    assert response.status_code == 422


async def test_campaign_budget_guard_and_no_auto_promotion(
    client: AsyncClient,
) -> None:
    created = await client.post(
        "/api/v1/evals/campaigns",
        json={
            "name": "Frontier check",
            "suite": "golden",
            "profiles": ["a", "b", "c", "d"],
            "budget_cap_usd": 1.0,
        },
        headers=ADMIN_AUTH,
    )
    assert created.status_code == 201
    campaign_id = created.json()["id"]
    over = await client.post(f"/api/v1/evals/campaigns/{campaign_id}/run", headers=ADMIN_AUTH)
    assert over.status_code == 402

    ok = await client.post(
        "/api/v1/evals/campaigns",
        json={
            "name": "Frontier ok",
            "suite": "golden",
            "profiles": ["a", "b"],
            "budget_cap_usd": 5.0,
        },
        headers=ADMIN_AUTH,
    )
    run = await client.post(f"/api/v1/evals/campaigns/{ok.json()['id']}/run", headers=ADMIN_AUTH)
    assert run.status_code == 200
    payload = run.json()
    assert "never auto-promotes" in payload["note"]
    assert payload["comparison"]["profiles"]


async def test_notification_rules_saved_views_and_retry_status(
    client: AsyncClient, settings: Settings
) -> None:
    reviewer, _ = session_headers(settings, "routing-user", "reviewer")
    created = await client.post(
        "/api/v1/notification-rules",
        json={
            "name": "Review waits to Slack",
            "event": "review.waiting",
            "channel": "slack",
            "target": "#studio",
            "quiet_start": "22:00",
            "quiet_end": "07:00",
            "digest": True,
        },
        headers=reviewer,
    )
    assert created.status_code == 201
    rule_id = created.json()["id"]
    tested = await client.post(f"/api/v1/notification-rules/{rule_id}/test", headers=reviewer)
    assert tested.status_code == 200
    assert tested.json()["ok"] is True

    disabled = await client.patch(
        f"/api/v1/notification-rules/{rule_id}", json={"enabled": False}, headers=reviewer
    )
    assert disabled.status_code == 200
    assert disabled.json()["enabled"] is False

    view = await client.post(
        "/api/v1/saved-views",
        json={"name": "Needs human", "scope": "board", "filters": {"needsHuman": True}},
        headers=reviewer,
    )
    assert view.status_code == 201
    listed = await client.get("/api/v1/saved-views", headers=reviewer)
    assert [row["name"] for row in listed.json()] == ["Needs human"]


async def test_bulk_action_reports_partial_results(
    client: AsyncClient, repo: Repository, ticket: Ticket, database: Database
) -> None:
    async with database.session() as session:
        merged = Ticket(repo_id=repo.id, title="Already closed", status="MERGED")
        session.add(merged)
        await session.commit()
    response = await client.post(
        "/api/v1/tickets/bulk",
        json={
            "ticket_ids": [ticket.id, merged.id],
            "to": "REJECTED",
            "reason": "Human review completed",
        },
        headers=ADMIN_AUTH,
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["applied"] == 1
    assert payload["skipped"] == 1
    statuses = {item["ticket_id"]: item["ok"] for item in payload["results"]}
    assert statuses[ticket.id] is True
    assert statuses[merged.id] is False


async def test_assistant_rejects_no_evidence_and_records_cost(
    client: AsyncClient, ticket: Ticket, database: Database
) -> None:
    refused = await client.post(
        f"/api/v1/tickets/{ticket.id}/assistant",
        json={"question": "What did the checks prove?"},
        headers=ADMIN_AUTH,
    )
    assert refused.status_code == 409

    async with database.session() as session:
        session.add(
            CheckResult(
                ticket_id=ticket.id,
                name="pytest",
                status="pass",
                exit_code=0,
            )
        )
        await session.commit()

    answered = await client.post(
        f"/api/v1/tickets/{ticket.id}/assistant",
        json={"question": "What did the checks prove?"},
        headers=ADMIN_AUTH,
    )
    assert answered.status_code == 200
    payload = answered.json()
    assert payload["citations"]
    assert payload["cost_usd"] > 0
    assert payload["provenance"]
    async with database.session() as session:
        row = await session.get(Ticket, ticket.id)
        assert row is not None and row.status == "HUMAN_REVIEW"


async def test_export_redaction_and_retention_preserves_audit(
    client: AsyncClient,
    settings: Settings,
    repo: Repository,
    ticket: Ticket,
    database: Database,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with database.session() as session:
        row = await session.get(Ticket, ticket.id)
        assert row is not None
        row.body = "Contact dev@example.test with key sk-abcdefgh12345678"
        session.add(
            EvalCase(
                repo_id=repo.id,
                base_commit_sha="a" * 40,
                prompt_spec={"goal": "old case"},
                created_at=dt.datetime.now(dt.UTC) - dt.timedelta(days=400),
            )
        )
        await session.commit()

    exported = await client.get(f"/api/v1/tickets/{ticket.id}/export")
    assert exported.status_code == 200
    payload = exported.json()
    assert payload["redactions"] >= 2
    serialized = json.dumps(payload)
    assert "dev@example.test" not in serialized
    assert "sk-abcdefgh" not in serialized

    old_blob = Path(settings.blob_dir) / "old-unused.txt"
    old_blob.write_text("old")
    timestamp = (dt.datetime.now(dt.UTC) - dt.timedelta(days=40)).timestamp()
    import os

    os.utime(old_blob, (timestamp, timestamp))
    monkeypatch.setenv("STUDIO_RETENTION_BLOB_DAYS", "7")
    monkeypatch.setenv("STUDIO_RETENTION_EVAL_DAYS", "30")

    status = await client.get("/api/v1/admin/retention")
    assert status.status_code == 200

    async with database.session() as session:
        before = len((await session.scalars(select(AuditLog))).all())
    applied = await client.post("/api/v1/admin/retention/run", headers=ADMIN_AUTH)
    assert applied.status_code == 200
    result = applied.json()
    assert result["audit_rows_preserved"] is True
    assert result["deleted_blobs"] >= 1
    assert result["deleted_eval_cases"] >= 1
    assert not old_blob.exists()
    async with database.session() as session:
        after_rows = (await session.scalars(select(AuditLog))).all()
        assert len(after_rows) > before
        assert any(row.event == "retention.applied" for row in after_rows)
