"""GitHub bridge (D-4.1): draft PRs only, least-privilege scopes, no default-branch push."""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from studio_core.config import GitHubConfig, load_settings
from studio_db import Database, Repository, sqlite_memory
from studio_db.models import Ticket
from studio_employees.schemas import PRPacket
from studio_orchestrator.github import (
    GITHUB_ALLOWED_SCOPES,
    REQUIRED_SCOPES,
    GitHubBridge,
    GitHubScopeError,
    ProtectedBranchError,
    assert_push_allowed,
    push_branch,
    render_pr_body,
    validate_token_scopes,
)
from studio_orchestrator.tickets import TicketService
from studio_workspace.git import run_git

pytestmark = pytest.mark.unit

SAFE_SCOPES = sorted(GITHUB_ALLOWED_SCOPES)
LOG_SHA = "a" * 64


def make_packet() -> PRPacket:
    return PRPacket(
        title="Fix add() to sum its arguments",
        summary="add() now returns the sum instead of the difference.",
        spec_checklist=[{"requirement_id": "R1", "satisfied": True, "evidence": "test_add passed"}],
        checks=[
            {"name": "lint", "status": "pass", "exit_code": 0, "log_sha": LOG_SHA},
            {"name": "pytest-acceptance", "status": "pass", "exit_code": 0, "log_sha": LOG_SHA},
        ],
        diff_stats={"files_changed": 1, "insertions": 4, "deletions": 2},
        risk_caveats=["no behaviour change outside add()"],
        rollback_note="revert the ticket commit",
    )


class FakeTransport:
    def __init__(self, response: dict[str, Any]) -> None:
        self.response = response
        self.calls: list[tuple[str, str, Mapping[str, Any] | None]] = []

    async def request(
        self, method: str, path: str, *, json_body: Mapping[str, Any] | None = None
    ) -> dict[str, Any]:
        self.calls.append((method, path, json_body))
        return self.response


@pytest.fixture()
async def database() -> AsyncIterator[Database]:
    db = await sqlite_memory()
    yield db
    await db.close()


@pytest.fixture()
async def ticket(database: Database) -> Ticket:
    async with database.session() as session:
        repo = Repository(name="demo", local_path="/tmp/demo", default_branch="main")
        session.add(repo)
        await session.flush()
        row = await TicketService(session).create(
            repo_id=repo.id, title="Fix add()", body="add() subtracts instead of adding."
        )
        await session.commit()
        return row


# --- scope validation ---------------------------------------------------------


def test_least_privilege_scopes_are_accepted() -> None:
    assert validate_token_scopes(SAFE_SCOPES) == frozenset(SAFE_SCOPES)
    assert validate_token_scopes(["pull_requests: write", "contents:write", "issues:read"]) == (
        REQUIRED_SCOPES
    )


@pytest.mark.parametrize(
    "extra",
    ["administration:write", "merge:write", "releases:write", "workflows:write", "delete_repo"],
)
def test_over_scoped_credentials_are_rejected(extra: str) -> None:
    with pytest.raises(GitHubScopeError, match="forbidden"):
        validate_token_scopes([*SAFE_SCOPES, extra])


def test_missing_scope_is_rejected() -> None:
    with pytest.raises(GitHubScopeError, match="requires"):
        validate_token_scopes(["pull_requests:write", "contents:write"])


def test_config_rejects_admin_scope() -> None:
    with pytest.raises(ValidationError, match="least-privilege"):
        GitHubConfig(scopes=[*SAFE_SCOPES, "administration:write"])


def test_config_defaults_to_least_privilege() -> None:
    cfg = load_settings().github
    assert set(cfg.scopes) == set(GITHUB_ALLOWED_SCOPES)


# --- PR body renderer ---------------------------------------------------------


def test_pr_body_carries_evidence_and_log_links() -> None:
    body = render_pr_body(make_packet(), log_base_url="https://studio.example.com/")
    assert "add() now returns the sum" in body
    assert "- [x] **R1**" in body
    assert "| lint | pass | 0 |" in body
    assert f"https://studio.example.com/logs/{LOG_SHA}" in body
    assert "1 files changed, +4 / -2 (6 changed lines)" in body
    assert "revert the ticket commit" in body
    assert "Draft PR opened by Dev Studio OS" in body


# --- draft PR flow ------------------------------------------------------------


async def test_open_draft_pr_posts_draft_and_updates_ticket(
    database: Database, ticket: Ticket
) -> None:
    transport = FakeTransport(
        {
            "number": 7,
            "html_url": "https://github.com/acme/demo/pull/7",
            "state": "open",
            "draft": True,
        }
    )
    async with database.session() as session:
        row = await session.get(Ticket, ticket.id)
        assert row is not None
        bridge = GitHubBridge(
            session,
            repo_full_name="acme/demo",
            transport=transport,
            scopes=SAFE_SCOPES,
            default_branch="main",
            log_base_url="https://studio.example.com",
        )
        pr = await bridge.open_draft_pr(row, make_packet(), head="studio/ticket-1-pagination")
        await session.commit()

    assert pr.number == 7
    assert pr.draft is True
    method, path, payload = transport.calls[0]
    assert (method, path) == ("POST", "/repos/acme/demo/pulls")
    assert payload is not None
    assert payload["draft"] is True
    assert payload["head"] == "studio/ticket-1-pagination"
    assert payload["base"] == "main"
    assert f"/logs/{LOG_SHA}" in str(payload["body"])

    async with database.session() as session:
        refreshed = await session.get(Ticket, ticket.id)
        assert refreshed is not None
        assert refreshed.pr_url == "https://github.com/acme/demo/pull/7"


async def test_open_draft_pr_refuses_default_branch_head(
    database: Database, ticket: Ticket
) -> None:
    transport = FakeTransport({"number": 1, "html_url": "x", "state": "open", "draft": True})
    async with database.session() as session:
        row = await session.get(Ticket, ticket.id)
        assert row is not None
        bridge = GitHubBridge(
            session,
            repo_full_name="acme/demo",
            transport=transport,
            scopes=SAFE_SCOPES,
        )
        with pytest.raises(ProtectedBranchError):
            await bridge.open_draft_pr(row, make_packet(), head="main")
    assert transport.calls == []


async def test_sync_pr_status_updates_ticket_link(database: Database, ticket: Ticket) -> None:
    transport = FakeTransport(
        {
            "number": 7,
            "state": "closed",
            "draft": False,
            "merged": True,
            "html_url": "https://github.com/acme/demo/pull/7",
            "head": {"ref": "studio/ticket-1-pagination"},
            "base": {"ref": "main"},
        }
    )
    async with database.session() as session:
        row = await session.get(Ticket, ticket.id)
        assert row is not None
        bridge = GitHubBridge(
            session,
            repo_full_name="acme/demo",
            transport=transport,
            scopes=SAFE_SCOPES,
        )
        status = await bridge.sync_pr_status(row, 7)
        await session.commit()

    assert status.merged is True
    assert status.head == "studio/ticket-1-pagination"
    assert transport.calls == [("GET", "/repos/acme/demo/pulls/7", None)]
    async with database.session() as session:
        refreshed = await session.get(Ticket, ticket.id)
        assert refreshed is not None
        assert refreshed.pr_url == "https://github.com/acme/demo/pull/7"


# --- DS-01 branch protection --------------------------------------------------


def test_assert_push_allowed_protects_default_branch() -> None:
    assert assert_push_allowed("studio/ticket-1", "main") == "studio/ticket-1"
    for branch in ("main", "master", "refs/heads/main"):
        with pytest.raises(ProtectedBranchError):
            assert_push_allowed(branch, "main")
    with pytest.raises(ProtectedBranchError):
        assert_push_allowed("trunk", "trunk")


def test_attempt_to_push_directly_to_main_fails_cleanly(tmp_path: Path) -> None:
    origin = tmp_path / "origin.git"
    run_git(tmp_path, "init", "--bare", "--initial-branch=main", str(origin))
    work = tmp_path / "repo"
    work.mkdir()
    run_git(work, "init", "--initial-branch=main")
    run_git(work, "config", "user.name", "Studio Test")
    run_git(work, "config", "user.email", "studio@example.invalid")
    (work / "a.txt").write_text("hello\n", encoding="utf-8")
    run_git(work, "add", "a.txt")
    run_git(work, "commit", "-m", "initial")
    run_git(work, "remote", "add", "origin", str(origin))

    with pytest.raises(ProtectedBranchError, match="main"):
        push_branch(work, "main", default_branch="main")

    # The remote was never touched: no main ref exists on the bare origin.
    main_ref = run_git(origin, "rev-parse", "--verify", "refs/heads/main", check=False)
    assert not main_ref.ok

    run_git(work, "checkout", "-b", "studio/ticket-1")
    assert push_branch(work, "studio/ticket-1", default_branch="main") == "studio/ticket-1"
    branch_ref = run_git(origin, "rev-parse", "--verify", "refs/heads/studio/ticket-1", check=False)
    assert branch_ref.ok
    assert not run_git(origin, "rev-parse", "--verify", "refs/heads/main", check=False).ok
