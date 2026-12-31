"""Trust promotion rules (D-4.4): suggestion only after threshold; L0 locked."""

from __future__ import annotations

import datetime as dt
from collections.abc import AsyncIterator

import pytest
from studio_core.config import load_settings
from studio_core.enums import TicketState
from studio_db import Database, Repository, sqlite_memory
from studio_db.models import PathLock, Ticket
from studio_orchestrator.trust import TrustPromoter

pytestmark = pytest.mark.unit


@pytest.fixture()
async def database() -> AsyncIterator[Database]:
    db = await sqlite_memory()
    yield db
    await db.close()


@pytest.fixture()
async def repo(database: Database) -> Repository:
    async with database.session() as session:
        repository = Repository(name="demo", local_path="/tmp/demo", default_branch="main")
        session.add(repository)
        await session.flush()
        await session.commit()
        return repository


async def _add_tickets(
    database: Database,
    repo_id: str,
    *,
    count: int,
    status: str,
    path_glob: str,
    start: dt.datetime | None = None,
) -> None:
    base = start or dt.datetime.now(dt.UTC)
    async with database.session() as session:
        for i in range(count):
            ticket = Ticket(
                repo_id=repo_id,
                title=f"ticket {i}",
                status=status,
                lane="L1",
                finished_at=base + dt.timedelta(minutes=i),
                created_at=base + dt.timedelta(minutes=i),
            )
            session.add(ticket)
            await session.flush()
            session.add(
                PathLock(
                    repo_id=repo_id,
                    ticket_id=ticket.id,
                    path_glob=path_glob,
                )
            )
        await session.commit()


async def _eval(database: Database, repo_id: str):  # type: ignore[no-untyped-def]
    cfg = load_settings().model_copy(
        update={
            "trust_promotion": load_settings().trust_promotion.model_copy(
                update={"min_clean_prs": 50, "max_reverts": 0, "max_tampers": 0}
            )
        }
    )
    async with database.session() as session:
        return await TrustPromoter(session, cfg).evaluate_repo(repo_id)


def _glob(report, path_glob):  # type: ignore[no-untyped-def]
    return next(g for g in report.globs if g.path_glob == path_glob)


async def test_no_suggestion_below_threshold(database: Database, repo: Repository) -> None:
    await _add_tickets(
        database, repo.id, count=49, status=TicketState.MERGED.value, path_glob="src/**"
    )
    report = await _eval(database, repo.id)
    src = _glob(report, "src/**")
    assert src.lane == "L1"
    assert src.consecutive_clean_prs == 49
    assert src.suggested_lane is None
    assert report.suggestions == ()


async def test_suggestion_appears_at_threshold(database: Database, repo: Repository) -> None:
    await _add_tickets(
        database, repo.id, count=50, status=TicketState.MERGED.value, path_glob="src/**"
    )
    report = await _eval(database, repo.id)
    src = _glob(report, "src/**")
    assert src.suggested_lane == "L2"
    assert src.consecutive_clean_prs == 50
    assert report.suggestions == (src,)


async def test_l0_is_locked_even_with_clean_history(database: Database, repo: Repository) -> None:
    await _add_tickets(
        database,
        repo.id,
        count=60,
        status=TicketState.MERGED.value,
        path_glob="infra/prod/**",
    )
    report = await _eval(database, repo.id)
    infra = _glob(report, "infra/prod/**")
    assert infra.lane == "L0"
    assert infra.locked is True
    assert infra.suggested_lane is None
    assert "permanently locked" in infra.reason


async def test_revert_blocks_promotion(database: Database, repo: Repository) -> None:
    start = dt.datetime.now(dt.UTC)
    await _add_tickets(
        database,
        repo.id,
        count=50,
        status=TicketState.MERGED.value,
        path_glob="src/**",
        start=start,
    )
    await _add_tickets(
        database,
        repo.id,
        count=1,
        status=TicketState.REVERTED.value,
        path_glob="src/**",
        start=start + dt.timedelta(hours=2),
    )
    report = await _eval(database, repo.id)
    src = _glob(report, "src/**")
    assert src.reverts == 1
    assert src.consecutive_clean_prs == 0
    assert src.suggested_lane is None


async def test_tamper_blocks_promotion(database: Database, repo: Repository) -> None:
    await _add_tickets(
        database, repo.id, count=50, status=TicketState.MERGED.value, path_glob="src/**"
    )
    await _add_tickets(
        database, repo.id, count=1, status=TicketState.BLOCKED_TAMPER.value, path_glob="src/**"
    )
    report = await _eval(database, repo.id)
    src = _glob(report, "src/**")
    assert src.tampers == 1
    assert src.suggested_lane is None
    assert "tamper" in src.reason


async def test_promotion_is_never_applied_to_config(database: Database, repo: Repository) -> None:
    await _add_tickets(
        database, repo.id, count=50, status=TicketState.MERGED.value, path_glob="src/**"
    )
    cfg = load_settings()
    before = list(cfg.lanes["L1"].globs)
    async with database.session() as session:
        report = await TrustPromoter(session, cfg).evaluate_repo(repo.id)
    assert report.mode == "suggest"
    assert cfg.lanes["L1"].globs == before
