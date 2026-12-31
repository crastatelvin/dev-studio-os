"""The cross-family Reviewer: verdicts are grounded in the diff, not in Builder prose (D-2.6)."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from studio_core.config import load_settings
from studio_core.enums import Role, StageOutcome, TicketState
from studio_core.hashing import blob_sha256
from studio_db import Database, Repository, StageRun, sqlite_memory
from studio_db.blobstore import BlobStore
from studio_employees.reviewer import Reviewer, ReviewerError, parse_verdict, render_prompt
from studio_employees.schemas import SecurityVerdict, SpecContract, Verdict
from studio_orchestrator.tickets import TicketService
from studio_routing.provider import Completion

pytestmark = pytest.mark.unit


SPEC = SpecContract(
    goal="Fix add() to sum its arguments",
    requirements=[
        {"id": "R1", "text": "add returns the sum", "observable_check": "assert add(2, 2) == 4"}
    ],
    allowed_paths=["src/**"],
    test_plan=["tests/acceptance/test_app.py::test_add"],
)

DIFF = (
    "diff --git a/src/app.py b/src/app.py\n"
    "--- a/src/app.py\n"
    "+++ b/src/app.py\n"
    "@@ -1,2 +1,2 @@\n"
    " def add(a, b):\n"
    "-    return a - b\n"
    "+    return a + b\n"
)

DIFF_SHA = blob_sha256(DIFF.encode("utf-8"))


def verdict_json(**overrides: object) -> str:
    payload: dict[str, object] = {
        "verdict": "APPROVE",
        "summary": "The diff implements the spec and nothing else.",
        "findings": [],
        "reviewed_diff_sha": DIFF_SHA,
    }
    payload.update(overrides)
    return json.dumps(payload)


SQLI_VERDICT = verdict_json(
    verdict="REQUEST_CHANGES",
    summary="The query is built by string concatenation.",
    findings=[
        {
            "file": "src/app.py",
            "line": 4,
            "category": "security",
            "detail": "user input is interpolated into a SQL query",
            "blocking": True,
            "owasp": "A03:2021",
        }
    ],
)


class StubProvider:
    def __init__(self, text: str = "") -> None:
        self.text = text or verdict_json()
        self.calls = 0
        self.seen_systems: list[str] = []

    async def complete(
        self, *, system: str, user: str, model: object, max_usd: float | None = None
    ) -> Completion:
        self.calls += 1
        self.seen_systems.append(system)
        return Completion(
            text=self.text,
            model_id="stub-reviewer",
            provider="stub",
            input_tokens=1500,
            output_tokens=200,
            usd_cost=0.08,
            latency_ms=61,
            raw={"usage": {"prompt_tokens": 1500, "completion_tokens": 200}},
        )


@pytest.fixture()
async def db() -> Database:
    database = await sqlite_memory()
    yield database
    await database.close()


@pytest.fixture()
async def ticket(db: Database) -> str:
    async with db.session() as sess:
        repo = Repository(name="demo", local_path="/tmp/demo", default_branch="main")
        sess.add(repo)
        await sess.flush()
        service = TicketService(sess)
        created = await service.create(
            repo_id=repo.id,
            title="Fix add()",
            body="add() subtracts instead of adding.",
            max_cost_usd=5.0,
        )
        for state, actor in (
            (TicketState.SPEC_DRAFTING, Role.ARCHITECT.value),
            (TicketState.SPEC_REVIEW, Role.ARCHITECT.value),
            (TicketState.SPEC_APPROVED, Role.HUMAN.value),
            (TicketState.TEST_AUTHORING, Role.QA_PRE.value),
            (TicketState.TESTS_SEALED, Role.QA_PRE.value),
            (TicketState.BUILDING, Role.BUILDER.value),
            (TicketState.CHECKING, Role.BUILDER.value),
            (TicketState.REVIEWING, Role.SYSTEM.value),
        ):
            await service.transition(created.id, state, actor=actor)
        await sess.commit()
        return created.id


def _reviewer(sess: object, tmp_path: object, provider: object) -> Reviewer:
    return Reviewer(
        sess,  # type: ignore[arg-type]
        settings=load_settings(),
        provider=provider,  # type: ignore[arg-type]
        blobs=BlobStore(tmp_path),  # type: ignore[arg-type]
    )


class TestParsing:
    def test_parses_an_approve_verdict(self) -> None:
        verdict = parse_verdict(verdict_json())
        assert verdict.verdict is Verdict.APPROVE

    def test_approve_with_a_blocking_finding_is_refused(self) -> None:
        payload = json.loads(SQLI_VERDICT)
        payload["verdict"] = "APPROVE"
        with pytest.raises(ReviewerError) as exc:
            parse_verdict(json.dumps(payload))
        assert exc.value.reason == "INVALID_VERDICT"

    def test_request_changes_needs_a_blocking_finding(self) -> None:
        payload = verdict_json(verdict="REQUEST_CHANGES")
        with pytest.raises(ReviewerError):
            parse_verdict(payload)

    def test_prompt_carries_the_diff_and_the_evidence(self) -> None:
        prompt = render_prompt(
            SPEC,
            diff=DIFF,
            gate_summary="lint PASS",
            tamper_summary="no findings",
            diff_sha=DIFF_SHA,
        )
        assert DIFF.strip() in prompt
        assert "lint PASS" in prompt
        assert DIFF_SHA in prompt


class TestVerdicts:
    async def test_approve_moves_to_human_review(
        self, db: Database, ticket: str, tmp_path: object
    ) -> None:
        provider = StubProvider()
        async with db.session() as sess:
            result = await _reviewer(sess, tmp_path, provider).run(
                ticket, SPEC, diff=DIFF, gate_summary="ok", tamper_summary="clean"
            )
            await sess.commit()
            assert result.verdict.verdict is Verdict.APPROVE
            assert result.diff_sha == DIFF_SHA

        async with db.session() as sess:
            state = await TicketService(sess).get(ticket)
            assert state.status == TicketState.HUMAN_REVIEW.value

            row = (await sess.execute(select(StageRun))).scalars().one()
            assert row.role == Role.REVIEWER.value
            assert row.outcome == StageOutcome.OK.value
            assert row.state_to == TicketState.HUMAN_REVIEW.value

    async def test_sqli_diff_is_rejected_with_a_blocking_finding(
        self, db: Database, ticket: str, tmp_path: object
    ) -> None:
        provider = StubProvider(SQLI_VERDICT)
        async with db.session() as sess:
            result = await _reviewer(sess, tmp_path, provider).run(ticket, SPEC, diff=DIFF)
            await sess.commit()
            blocking = [f for f in result.verdict.findings if f.blocking]
            assert result.verdict.verdict is Verdict.REQUEST_CHANGES
            assert len(blocking) == 1
            assert blocking[0].file == "src/app.py"
            assert blocking[0].line == 4
            assert blocking[0].owasp == "A03:2021"

        async with db.session() as sess:
            state = await TicketService(sess).get(ticket)
            assert state.status == TicketState.BUILDING.value

    async def test_a_verdict_for_a_different_diff_is_refused(
        self, db: Database, ticket: str, tmp_path: object
    ) -> None:
        provider = StubProvider(verdict_json(reviewed_diff_sha="0" * 40))
        async with db.session() as sess:
            with pytest.raises(ReviewerError) as exc:
                await _reviewer(sess, tmp_path, provider).run(ticket, SPEC, diff=DIFF)
            assert exc.value.reason == "DIFF_SHA_MISMATCH"
            await sess.commit()

        async with db.session() as sess:
            state = await TicketService(sess).get(ticket)
            assert state.status == TicketState.BLOCKED_HUMAN.value


class TestCrossFamily:
    def test_same_family_builder_and_reviewer_is_refused(self, tmp_path: object) -> None:
        settings = load_settings()
        models = settings.models.model_copy(update={"reviewer": settings.models.builder})
        broken = settings.model_copy(update={"models": models})
        with pytest.raises(ReviewerError) as exc:
            Reviewer(
                object(),  # type: ignore[arg-type]
                settings=broken,
                provider=StubProvider(),  # type: ignore[arg-type]
                blobs=BlobStore(tmp_path),  # type: ignore[arg-type]
            )
        assert exc.value.reason == "DS-03"

    def test_verdict_schema_forbids_unknown_keys(self) -> None:
        with pytest.raises(ValidationError):
            SecurityVerdict.model_validate(
                {
                    "verdict": "APPROVE",
                    "summary": "ok",
                    "findings": [],
                    "reviewed_diff_sha": DIFF_SHA,
                    "builder_explanation": "trust me",
                }
            )
