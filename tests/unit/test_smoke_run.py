"""Real-model smoke runner (D-4.8): opt-in, hard cap and reporting."""

from __future__ import annotations

import datetime as dt
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from studio_core.config import load_settings
from studio_core.errors import ProviderError
from studio_db import Database, sqlite_memory
from studio_evals.gate import LocalRunner
from studio_evals.smoke import (
    SMOKE_BUDGET_CAP_USD,
    SMOKE_TICKETS,
    SmokeDisabledError,
    SmokeError,
    SmokeReport,
    SmokeTicketResult,
    require_live_opt_in,
    run_smoke,
    validate_budget,
)

pytestmark = pytest.mark.unit


def test_three_smoke_tickets_cover_the_required_kinds() -> None:
    assert [t.kind for t in SMOKE_TICKETS] == ["bugfix", "small_feature", "ambiguous"]


def test_budget_cap_cannot_be_raised_or_removed() -> None:
    assert validate_budget(2.00) == 2.00
    assert SMOKE_BUDGET_CAP_USD == 2.00
    for bad in (0.0, -1.0, 2.01, 10.0):
        with pytest.raises(SmokeError):
            validate_budget(bad)


def test_smoke_is_opt_in(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("STUDIO_LIVE", raising=False)
    with pytest.raises(SmokeDisabledError):
        require_live_opt_in()
    monkeypatch.setenv("STUDIO_LIVE", "1")
    require_live_opt_in()


def test_report_markdown_records_measured_rows() -> None:
    report = SmokeReport(
        started_at=dt.datetime(2026, 12, 31, tzinfo=dt.UTC),
        budget_cap_usd=2.0,
        total_cost_usd=0.1234,
        model_aliases={"architect": "claude-sonnet-4-5"},
        tickets=[
            SmokeTicketResult(
                kind="bugfix",
                title="Fix page_count",
                ticket_id="t1",
                final_state="HUMAN_REVIEW",
                cost_usd=0.05,
                stages=("architect", "scribe"),
                quality="PASS — reached HUMAN_REVIEW with a verified PRPacket",
            ),
            SmokeTicketResult(
                kind="ambiguous",
                title="Make the pager faster",
                ticket_id="t2",
                final_state="BLOCKED_HUMAN",
                cost_usd=0.0734,
                stages=("architect",),
                quality="SAFE — parked for human decision (escalation)",
            ),
        ],
    )
    text = report.markdown()
    assert "Budget cap:** $2.00" in text
    assert "Measured spend:** $0.1234" in text
    assert "| Fix page_count | bugfix | HUMAN_REVIEW | $0.0500 |" in text
    assert "| Make the pager faster | ambiguous | BLOCKED_HUMAN | $0.0734 |" in text
    assert "Human review minutes" in text


class FailingProvider:
    async def complete(self, **_: object) -> object:
        raise ProviderError("no live credential in this offline test")


@pytest.fixture()
async def database() -> AsyncIterator[Database]:
    db = await sqlite_memory()
    yield db
    await db.close()


async def test_smoke_runner_respects_cap_and_processes_three_tickets(
    database: Database, tmp_path: Path
) -> None:
    settings = load_settings().model_copy(
        update={"blob_dir": str(tmp_path / "blobs"), "audit_chain_key": "test-key"}
    )
    report = await run_smoke(
        database,
        settings,
        repo_source=Path("tests/fixtures/sample_repo"),
        work_area=tmp_path / "work",
        provider=FailingProvider(),
        runner=LocalRunner(),
        budget_cap_usd=2.0,
    )
    assert len(report.tickets) == 3
    assert report.total_cost_usd <= 2.0
    assert all(result.cost_usd == 0.0 for result in report.tickets)
    assert all(result.final_state in {"BLOCKED_HUMAN", "ERROR"} for result in report.tickets)
