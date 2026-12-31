"""The Release Scribe: a packet whose numbers are checked against the evidence (D-2.7)."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from studio_core.config import load_settings
from studio_core.enums import CheckStatus, Role, StageOutcome, TicketState
from studio_db import CostLedger, Database, Repository, StageRun, sqlite_memory
from studio_db.blobstore import BlobStore
from studio_employees.schemas import CheckProof, DiffStats, PRPacket, SpecContract
from studio_employees.scribe import (
    Scribe,
    ScribeError,
    parse_packet,
    render_prompt,
    verify_packet,
)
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

LOG = "a" * 40
CHECKS = [
    CheckProof(name="lint", status=CheckStatus.PASS, exit_code=0, log_sha=LOG),
    CheckProof(name="pytest-acceptance", status=CheckStatus.PASS, exit_code=0, log_sha=LOG),
]
STATS = DiffStats(files_changed=1, insertions=1, deletions=1)


def packet(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "title": "Fix add() to sum its arguments",
        "summary": "add() now returns the sum instead of the difference.",
        "spec_checklist": [
            {"requirement_id": "R1", "satisfied": True, "evidence": "test_add passed"}
        ],
        "checks": [
            {"name": "lint", "status": "pass", "exit_code": 0, "log_sha": LOG},
            {"name": "pytest-acceptance", "status": "pass", "exit_code": 0, "log_sha": LOG},
        ],
        "diff_stats": {"files_changed": 1, "insertions": 1, "deletions": 1},
        "risk_caveats": ["none"],
        "rollback_note": "revert the commit",
    }
    payload.update(overrides)
    return payload


class StubProvider:
    def __init__(self, text: str | None = None) -> None:
        self.text = text if text is not None else json.dumps(packet())
        self.calls = 0
        self.seen_systems: list[str] = []

    async def complete(
        self, *, system: str, user: str, model: object, max_usd: float | None = None
    ) -> Completion:
        self.calls += 1
        self.seen_systems.append(system)
        return Completion(
            text=self.text,
            model_id="stub-scribe",
            provider="stub",
            input_tokens=800,
            output_tokens=220,
            usd_cost=0.03,
            latency_ms=41,
            raw={"usage": {"prompt_tokens": 800, "completion_tokens": 220}},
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
            (TicketState.HUMAN_REVIEW, Role.REVIEWER.value),
            (TicketState.MERGING, Role.HUMAN.value),
        ):
            await service.transition(created.id, state, actor=actor)
        await sess.commit()
        return created.id


def _scribe(sess: object, tmp_path: object, provider: object) -> Scribe:
    return Scribe(
        sess,  # type: ignore[arg-type]
        settings=load_settings(),
        provider=provider,  # type: ignore[arg-type]
        blobs=BlobStore(tmp_path),  # type: ignore[arg-type]
    )


class TestValidation:
    def test_verified_packet_passes(self) -> None:
        verify_packet(
            parse_packet(json.dumps(packet())), spec=SPEC, gate_checks=CHECKS, diff_stats=STATS
        )

    def test_invented_exit_code_is_refused(self) -> None:
        bad = packet()
        checks = list(bad["checks"])  # type: ignore[arg-type]
        checks[0] = {**checks[0], "exit_code": 1, "status": "fail"}  # type: ignore[index]
        bad["checks"] = checks
        with pytest.raises(ScribeError) as exc:
            verify_packet(
                parse_packet(json.dumps(bad)), spec=SPEC, gate_checks=CHECKS, diff_stats=STATS
            )
        assert exc.value.reason == "CHECK_PROOF_MISMATCH"

    def test_omitted_check_is_refused(self) -> None:
        bad = packet()
        bad["checks"] = [bad["checks"][0]]  # type: ignore[index]
        with pytest.raises(ScribeError) as exc:
            verify_packet(
                parse_packet(json.dumps(bad)), spec=SPEC, gate_checks=CHECKS, diff_stats=STATS
            )
        assert exc.value.reason == "MISSING_CHECKS"

    def test_uncited_requirement_is_refused(self) -> None:
        bad = packet(spec_checklist=[])
        with pytest.raises(ValidationError):
            PRPacket.model_validate(bad)

    def test_diff_stats_must_match(self) -> None:
        bad = packet(diff_stats={"files_changed": 3, "insertions": 4, "deletions": 5})
        with pytest.raises(ScribeError) as exc:
            verify_packet(
                parse_packet(json.dumps(bad)), spec=SPEC, gate_checks=CHECKS, diff_stats=STATS
            )
        assert exc.value.reason == "DIFF_STATS_MISMATCH"

    def test_no_passing_check_is_refused(self) -> None:
        bad = packet(
            checks=[
                {"name": "lint", "status": "fail", "exit_code": 1, "log_sha": LOG},
                {"name": "pytest-acceptance", "status": "fail", "exit_code": 1, "log_sha": LOG},
            ]
        )
        with pytest.raises(ScribeError) as exc:
            parse_packet(json.dumps(bad))
        assert exc.value.reason == "INVALID_PACKET"

    def test_prompt_carries_the_real_exit_codes(self) -> None:
        prompt = render_prompt(
            "t1",
            "Fix add()",
            SPEC,
            gate_checks=CHECKS,
            diff_stats=STATS,
            review_summary="approved",
        )
        assert f"exit_code=0 log_sha={LOG}" in prompt
        assert "files_changed=1" in prompt


class TestRun:
    async def test_records_packet_and_cost(
        self, db: Database, ticket: str, tmp_path: object
    ) -> None:
        provider = StubProvider()
        async with db.session() as sess:
            result = await _scribe(sess, tmp_path, provider).run(
                ticket, SPEC, gate_checks=CHECKS, diff_stats=STATS, review_summary="approved"
            )
            await sess.commit()
            assert result.packet.title.startswith("Fix add")

        async with db.session() as sess:
            row = (await sess.execute(select(StageRun))).scalars().one()
            assert row.role == Role.SCRIBE.value
            assert row.outcome == StageOutcome.OK.value
            assert row.state_to is None

            ledger = (await sess.execute(select(CostLedger))).scalars().all()
            assert len(ledger) == 1

            state = await TicketService(sess).get(ticket)
            assert state.status == TicketState.MERGING.value

    async def test_unverifiable_packet_is_refused(
        self, db: Database, ticket: str, tmp_path: object
    ) -> None:
        bad = packet()
        checks = list(bad["checks"])  # type: ignore[arg-type]
        checks[0] = {**checks[0], "log_sha": "b" * 40}  # type: ignore[index]
        bad["checks"] = checks
        provider = StubProvider(json.dumps(bad))
        async with db.session() as sess:
            with pytest.raises(ScribeError) as exc:
                await _scribe(sess, tmp_path, provider).run(
                    ticket, SPEC, gate_checks=CHECKS, diff_stats=STATS
                )
            assert exc.value.reason == "CHECK_PROOF_MISMATCH"
            await sess.commit()
