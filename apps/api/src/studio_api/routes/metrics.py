"""Metrics route: outcome formulas, windowing, and per-repo grouping."""

from __future__ import annotations

import datetime as dt
import statistics
from collections import Counter
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from sqlalchemy import func, select
from studio_core.errors import NotFoundError
from studio_db.models import CostLedger, Repository, Ticket

from studio_api.deps import SessionDep
from studio_api.schemas import MetricsOut, OutcomeMetricsOut, RepoMetricsOut

router = APIRouter(tags=["metrics"])

Window = Literal["24h", "7d", "30d", "all"]

_WINDOW_HOURS = {"24h": 24, "7d": 24 * 7, "30d": 24 * 30}

DEFINITIONS = {
    "cost_per_merged_ticket_usd": (
        "Ledger spend in the window divided by tickets currently marked MERGED."
    ),
    "review_minutes_avg": (
        "Average minutes between review_started_at and review_finished_at for reviewed tickets."
    ),
    "review_minutes_median": (
        "Median minutes between review_started_at and review_finished_at for reviewed tickets."
    ),
    "change_failure_rate": "REVERTED tickets divided by MERGED plus REVERTED tickets.",
    "rework_rate": "Tickets with more than one attempt divided by all tickets in the window.",
    "pass_at_1": "Share of MERGED tickets that finished with one attempt or fewer.",
    "wip_review_pressure": "Tickets currently in REVIEWING or HUMAN_REVIEW.",
    "blocked": "Tickets currently in BLOCKED_HUMAN.",
    "tampered": "Tickets currently in BLOCKED_TAMPER.",
}

_TERMINAL = {"MERGED", "REJECTED", "REVERTED"}


def _since(window: Window, now: dt.datetime) -> dt.datetime | None:
    hours = _WINDOW_HOURS.get(window)
    return now - dt.timedelta(hours=hours) if hours is not None else None


def _review_minutes(ticket: Ticket) -> float | None:
    if ticket.review_started_at is None or ticket.review_finished_at is None:
        return None
    delta = ticket.review_finished_at - ticket.review_started_at
    return max(0.0, delta.total_seconds() / 60.0)


def _outcomes(tickets: list[Ticket], cost: float) -> OutcomeMetricsOut:
    total = len(tickets)
    statuses = Counter(ticket.status for ticket in tickets)
    merged = statuses.get("MERGED", 0)
    reverted = statuses.get("REVERTED", 0)
    rejected = statuses.get("REJECTED", 0)
    blocked = statuses.get("BLOCKED_HUMAN", 0)
    tampered = statuses.get("BLOCKED_TAMPER", 0)
    active = sum(count for status, count in statuses.items() if status not in _TERMINAL)
    review_values = [value for ticket in tickets if (value := _review_minutes(ticket)) is not None]
    reviewed = merged + reverted
    first_pass = sum(
        1 for ticket in tickets if ticket.status == "MERGED" and ticket.attempt_count <= 1
    )
    return OutcomeMetricsOut(
        tickets_total=total,
        tickets_active=active,
        tickets_merged=merged,
        tickets_reverted=reverted,
        tickets_rejected=rejected,
        tickets_blocked=blocked,
        tickets_tampered=tampered,
        total_cost_usd=round(cost, 6),
        cost_per_merged_ticket_usd=round(cost / merged, 6) if merged else None,
        review_minutes_avg=round(statistics.fmean(review_values), 2) if review_values else None,
        review_minutes_median=round(statistics.median(review_values), 2) if review_values else None,
        change_failure_rate=round(reverted / reviewed, 4) if reviewed else None,
        rework_rate=round(sum(1 for ticket in tickets if ticket.attempt_count > 1) / total, 4)
        if total
        else None,
        pass_at_1=round(first_pass / merged, 4) if merged else None,
        wip_review_pressure=statuses.get("REVIEWING", 0) + statuses.get("HUMAN_REVIEW", 0),
        has_data=total > 0,
    )


@router.get("/metrics", response_model=MetricsOut)
async def metrics(
    session: SessionDep,
    window: Annotated[Window, Query()] = "all",
    repo_id: Annotated[str | None, Query(min_length=1, max_length=36)] = None,
) -> MetricsOut:
    """Outcome and DORA-style metrics with a fixed, documented interpretation."""
    now = dt.datetime.now(dt.UTC)
    since = _since(window, now)

    repos = list((await session.scalars(select(Repository).order_by(Repository.name))).all())
    if repo_id is not None:
        repos = [repo for repo in repos if repo.id == repo_id]
        if not repos:
            raise NotFoundError(f"no repository {repo_id}")

    tickets_stmt = select(Ticket)
    if repo_id is not None:
        tickets_stmt = tickets_stmt.where(Ticket.repo_id == repo_id)
    if since is not None:
        tickets_stmt = tickets_stmt.where(Ticket.created_at >= since)
    tickets = list((await session.scalars(tickets_stmt)).all())

    cost_stmt = (
        select(Ticket.repo_id, func.coalesce(func.sum(CostLedger.usd_cost), 0))
        .join(Ticket, CostLedger.ticket_id == Ticket.id)
        .group_by(Ticket.repo_id)
    )
    if repo_id is not None:
        cost_stmt = cost_stmt.where(Ticket.repo_id == repo_id)
    if since is not None:
        cost_stmt = cost_stmt.where(CostLedger.ts >= since)
    cost_by_repo = {
        str(key): float(value) for key, value in (await session.execute(cost_stmt)).all()
    }
    total_cost = sum(cost_by_repo.values())
    overall = _outcomes(tickets, total_cost)
    by_repo: list[RepoMetricsOut] = []
    for repo in repos:
        repo_tickets = [ticket for ticket in tickets if ticket.repo_id == repo.id]
        repo_outcomes = _outcomes(repo_tickets, cost_by_repo.get(repo.id, 0.0))
        by_repo.append(
            RepoMetricsOut(repo_id=repo.id, name=repo.name, **repo_outcomes.model_dump())
        )

    statuses = Counter(ticket.status for ticket in tickets)
    return MetricsOut(
        **overall.model_dump(),
        tickets_by_status=dict(statuses),
        window=window,
        repo_id=repo_id,
        since=since,
        definitions=DEFINITIONS,
        by_repo=by_repo,
    )
