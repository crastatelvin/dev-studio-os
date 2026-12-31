"""Repositories: the units of work the studio operates on."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from studio_core.enums import TERMINAL_STATES
from studio_core.errors import NotFoundError
from studio_db.models import Repository, Ticket
from studio_integrity.audit import Ledger

from studio_api.deps import AdminDep, SessionDep

router = APIRouter(prefix="/repositories", tags=["repositories"])


class RepositoryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    local_path: str = Field(min_length=1)
    default_branch: str = "main"
    github_full_name: str | None = None


class RepositoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    local_path: str
    default_branch: str
    github_full_name: str | None
    budget_ceiling_usd: float | None = None
    reviewer_assignee: str | None = None
    tickets_total: int = 0
    tickets_active: int = 0
    cost_spent_usd: float = 0.0
    merged_tickets: int = 0
    rejected_tickets: int = 0
    success_rate: float | None = None


class RepositoryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    budget_ceiling_usd: float | None = Field(default=None, ge=0, le=1_000_000)
    reviewer_assignee: str | None = Field(default=None, max_length=200)


def _validate_local_path(local_path: str) -> str:
    raw = local_path.strip()
    if "\x00" in raw:
        raise HTTPException(status_code=422, detail="local_path contains a NUL byte")
    path = Path(raw)
    if any(part == ".." for part in path.parts):
        raise HTTPException(status_code=422, detail="local_path must not contain '..'")
    resolved = path.expanduser().resolve()
    configured = os.environ.get("STUDIO_ALLOWED_REPO_ROOTS", "")
    roots = [
        Path(item.strip()).expanduser().resolve()
        for item in configured.replace(",", os.pathsep).split(os.pathsep)
        if item.strip()
    ]
    if roots and not any(resolved.is_relative_to(root) for root in roots):
        raise HTTPException(
            status_code=422,
            detail="local_path is outside STUDIO_ALLOWED_REPO_ROOTS",
        )
    return str(resolved)


async def _repository_out(session: SessionDep, repo: Repository) -> RepositoryOut:
    rows = await session.execute(
        select(Ticket.status, func.count(), func.coalesce(func.sum(Ticket.cost_spent_usd), 0))
        .where(Ticket.repo_id == repo.id)
        .group_by(Ticket.status)
    )
    total = 0
    active = 0
    spend = 0.0
    counts: dict[str, int] = {}
    terminal = {state.value for state in TERMINAL_STATES}
    for ticket_status, count, cost in rows.all():
        key = str(ticket_status)
        counts[key] = counts.get(key, 0) + int(count)
        total += int(count)
        spend += float(cost or 0)
        if key not in terminal:
            active += int(count)
    merged = counts.get("MERGED", 0)
    rejected = counts.get("REJECTED", 0)
    decided = merged + rejected
    budget = repo.budget_ceiling_usd
    return RepositoryOut(
        id=repo.id,
        name=repo.name,
        local_path=repo.local_path,
        default_branch=repo.default_branch,
        github_full_name=repo.github_full_name,
        budget_ceiling_usd=float(budget) if budget is not None else None,
        reviewer_assignee=repo.reviewer_assignee,
        tickets_total=total,
        tickets_active=active,
        cost_spent_usd=round(spend, 6),
        merged_tickets=merged,
        rejected_tickets=rejected,
        success_rate=round(merged / decided, 4) if decided else None,
    )


@router.post("", response_model=RepositoryOut, status_code=status.HTTP_201_CREATED)
async def create_repository(
    body: RepositoryCreate, session: SessionDep, _human: AdminDep
) -> Repository:
    """Register a repository, rejecting traversal and disallowed roots."""
    local_path = _validate_local_path(body.local_path)
    repo = Repository(
        name=body.name,
        local_path=local_path,
        default_branch=body.default_branch,
        github_full_name=body.github_full_name,
    )
    session.add(repo)
    await session.flush()
    return repo


@router.get("", response_model=list[RepositoryOut])
async def list_repositories(
    session: SessionDep,
    # ``Field`` here was silently inert: FastAPI only applies a constraint to a query
    # parameter when it is declared with ``Query``. ``limit=-1`` or ``limit=10**9`` was
    # therefore accepted and passed straight to SQL -- an unbounded read wearing the
    # appearance of a bounded one.
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[RepositoryOut]:
    rows = await session.execute(select(Repository).order_by(Repository.name).limit(limit))
    return [await _repository_out(session, repo) for repo in rows.scalars().all()]


@router.patch("/{repo_id}", response_model=RepositoryOut)
async def update_repository(
    repo_id: str,
    body: RepositoryUpdate,
    session: SessionDep,
    _human: AdminDep,
) -> RepositoryOut:
    repo = await session.get(Repository, repo_id)
    if repo is None:
        raise NotFoundError(f"no repository {repo_id}")
    changes = body.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(repo, key, value)
    await session.flush()
    if changes:
        await Ledger(session).append(
            "repository.updated",
            "human",
            {"repo_id": repo_id, "changes": changes},
        )
    return await _repository_out(session, repo)
