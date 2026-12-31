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

# The operator secret the ``settings`` fixture configures. Human-only transitions need
# it; machine roles never send it, which is the distinction the tests are asserting.
HUMAN_TOKEN = "test-human-token"
HUMAN_AUTH = {"Authorization": f"Bearer {HUMAN_TOKEN}"}


@pytest.fixture
async def settings() -> Settings:
    """Real config with one deliberate override: an anchor signing key.

    The application refuses to start without ``audit_chain_key`` (DS-09), because an
    unkeyed ledger cannot prove it was not rewritten. The shipped config has no key --
    it is supplied by the environment in a real deployment -- so the tests supply one
    here rather than weakening the startup check. Everything else is the real file, so
    assertions about configured defaults still test the configured defaults.
    """
    return load_settings().model_copy(
        update={"audit_chain_key": "test-anchor-key", "human_token": HUMAN_TOKEN}
    )


@pytest.fixture
async def database() -> AsyncIterator[Database]:
    db = await sqlite_memory()
    yield db
    await db.close()


@pytest.fixture
async def client(settings: Settings, database: Database) -> AsyncIterator[AsyncClient]:
    app = create_app(settings=settings, database=database)
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://studio", headers=HUMAN_AUTH
    ) as http:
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


async def _march_to_human_review(client: AsyncClient, repo_id: str) -> dict:
    """Drive a ticket along the only legal path to the merge approval.

    Kept in one place because every auth test needs the ticket to sit on a human-only
    edge: the approval is the action worth protecting, so a test that exercises the gate
    from INTAKE would only prove the gate refuses a transition that was illegal anyway.
    """
    ticket = await _new_ticket(client, repo_id)
    tid = ticket["id"]
    steps = [
        ("SPEC_DRAFTING", "architect"),
        ("SPEC_REVIEW", "architect"),
        ("SPEC_APPROVED", "human"),
        ("TEST_AUTHORING", "qa_pre"),
        ("TESTS_SEALED", "qa_pre"),
        ("BUILDING", "builder"),
        ("CHECKING", "builder"),
        ("REVIEWING", "system"),
        ("HUMAN_REVIEW", "reviewer"),
    ]
    for to_state, actor in steps:
        resp = await client.post(
            f"/tickets/{tid}/transition",
            json={"to": to_state, "actor": actor},
            headers=HUMAN_AUTH,
        )
        assert resp.status_code == 200, f"{to_state} refused: {resp.text}"
    return ticket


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
        headers=HUMAN_AUTH,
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
        headers=HUMAN_AUTH,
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


# --- human authorisation (DS-01) ----------------------------------------------


async def test_merge_approval_requires_the_operator_token(
    client: AsyncClient, repo: Repository
) -> None:
    """The approval edge is human-only, so it must prove the caller is the human.

    ``actor`` is a claim in the request body. Without this gate any client could post
    ``{"to": "MERGING", "actor": "human"}`` and self-approve its own merge, which is the
    one decision the whole pipeline exists to route to a person.

    All four outcomes are asserted against one ticket: the march to HUMAN_REVIEW is the
    expensive part, and a refused approval leaves the ticket where it was, so the cases
    are independent without paying for the setup four times.
    """
    ticket = await _march_to_human_review(client, repo.id)
    url = f"/tickets/{ticket['id']}/transition"
    approve = {"to": "MERGING", "actor": "human"}

    # 1. No usable header at all.
    resp = await client.post(url, json=approve, headers={"Authorization": ""})
    assert resp.status_code == 403
    assert resp.json()["code"] == "studio.forbidden"

    # 2. A header that is well-formed but wrong.
    resp = await client.post(url, json=approve, headers={"Authorization": "Bearer not-it"})
    assert resp.status_code == 403

    # 3. A non-bearer scheme is not treated as a token.
    resp = await client.post(url, json=approve, headers={"Authorization": f"Basic {HUMAN_TOKEN}"})
    assert resp.status_code == 403

    # A refused approval must not have moved the ticket.
    state = (await client.get(f"/tickets/{ticket['id']}")).json()["status"]
    assert state == "HUMAN_REVIEW"

    # 4. The correct token approves the merge.
    resp = await client.post(url, json=approve, headers=HUMAN_AUTH)
    assert resp.status_code == 200, resp.text
    assert resp.json()["to_state"] == "MERGING"


async def test_unconfigured_human_token_fails_closed(database: Database, repo: Repository) -> None:
    """A missing secret disables human actions; it must not open them.

    The tempting default is "no token configured, so no check" -- which turns a forgotten
    environment variable into an unauthenticated approval endpoint. This asserts the
    opposite: no secret means no human action, *even with* a plausible header attached.
    """
    settings = load_settings().model_copy(
        update={"audit_chain_key": "test-anchor-key", "human_token": None}
    )
    app = create_app(settings=settings, database=database)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://studio") as http:
        resp = await http.post(
            "/tickets/missing/transition",
            json={"to": "SPEC_DRAFTING", "actor": "human"},
            headers={"Authorization": "Bearer anything"},
        )
    assert resp.status_code == 403
    assert "STUDIO_HUMAN_TOKEN" in resp.json()["message"]


async def test_machine_roles_need_no_token(client: AsyncClient, repo: Repository) -> None:
    """Gating machine transitions too would be a real outage, not extra safety.

    The orchestrator dispatches these itself; requiring a bearer token from it would
    protect nothing and stop the pipeline.
    """
    ticket = await _new_ticket(client, repo.id)
    resp = await client.post(
        f"/tickets/{ticket['id']}/transition",
        json={"to": "SPEC_DRAFTING", "actor": "architect"},
    )
    assert resp.status_code == 200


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
    body = resp.json()
    assert body["ok"] is True
    assert body["first_bad_seq"] is None
    # A chain that has never been checkpointed is not "anchored", and the response has
    # to say so: reporting it as fully verified would overstate the evidence.
    assert body["anchored"] is False
    assert "anchor" in body["detail"]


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
    async with AsyncClient(
        transport=transport, base_url="http://studio", headers=HUMAN_AUTH
    ) as http:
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


@pytest.mark.parametrize("limit", [0, -1, 10**9])
async def test_repository_list_limit_is_enforced(client: AsyncClient, limit: int) -> None:
    """The bound must actually reject, not just look authoritative in the signature.

    Declaring the constraint with ``Field`` on a query parameter is accepted by FastAPI
    and then ignored, so every one of these reached SQL as a real LIMIT -- ``-1`` and
    ``10**9`` unbounded reads with the shape of a guarded endpoint.
    """
    resp = await client.get("/repositories", params={"limit": limit})
    assert resp.status_code == 422


async def test_repository_list_accepts_the_upper_bound(client: AsyncClient) -> None:
    resp = await client.get("/repositories", params={"limit": 500})
    assert resp.status_code == 200


# --- unconfigured signing key -------------------------------------------------


async def test_unkeyed_ledger_reports_unverified(settings: Settings, database: Database) -> None:
    """An instance with no signing key must say so, not report a healthy ledger.

    The startup invariant refuses to boot without a key, so this drives the verifier
    directly with the key removed: the behaviour under test is that "I could not check"
    is reported as failure. A verifier that returns success when its evidence is missing
    is indistinguishable from one that passes on tampered data.
    """
    from studio_integrity.audit import Ledger, verify_chain_of_record

    unkeyed = settings.model_copy(update={"audit_chain_key": None})
    async with database.session() as session:
        await Ledger(session).append("e", "x", {}, ticket_id="t1")
    async with database.session() as session:
        result = await verify_chain_of_record(session, secret=unkeyed.audit_chain_key_bytes())

    assert result.ok is False
    assert result.anchored is False
    assert "audit_chain_key" in result.detail


async def test_startup_refuses_without_a_signing_key(database: Database) -> None:
    """``create_app`` must not boot a control plane that cannot prove its ledger."""
    unkeyed = load_settings().model_copy(update={"audit_chain_key": None})
    with pytest.raises(RuntimeError, match="DS-09"):
        app = create_app(settings=unkeyed, database=database)
        async with app.router.lifespan_context(app):
            pass


async def test_write_endpoints_require_human_auth(
    settings: Settings, database: Database, repo: Repository
) -> None:
    app = create_app(settings=settings, database=database)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://studio") as http:
        assert (
            await http.post("/tickets", json={"repo_id": repo.id, "title": "x"})
        ).status_code == 403
        assert (
            await http.post("/repositories", json={"name": "x", "local_path": "/tmp/x"})
        ).status_code == 403
        assert (
            await http.post("/tickets/missing/run", params={"role": "architect"})
        ).status_code == 403


async def test_ws_ticket_requires_human_auth_and_mints_short_lived_ticket(
    settings: Settings, database: Database
) -> None:
    app = create_app(settings=settings, database=database)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://studio") as http:
        assert (await http.post("/api/v1/ws-ticket")).status_code == 403
        response = await http.post("/api/v1/ws-ticket", headers=HUMAN_AUTH)
        assert response.status_code == 200
        body = response.json()
        assert isinstance(body["ticket"], str) and "." in body["ticket"]
        assert body["expires_in"] == 60


async def test_repository_local_path_validation(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STUDIO_ALLOWED_REPO_ROOTS", "/tmp/allowed-root")
    assert (
        await client.post("/repositories", json={"name": "x", "local_path": "/tmp/../etc"})
    ).status_code == 422
    assert (
        await client.post("/repositories", json={"name": "x", "local_path": "/etc"})
    ).status_code == 422
