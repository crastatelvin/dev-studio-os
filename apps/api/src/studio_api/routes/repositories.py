"""Repositories: the units of work the studio operates on."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from studio_db.models import Repository

from studio_api.deps import HumanDep, SessionDep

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


@router.post("", response_model=RepositoryOut, status_code=status.HTTP_201_CREATED)
async def create_repository(
    body: RepositoryCreate, session: SessionDep, _human: HumanDep
) -> Repository:
    """Register a repository.

    ``local_path`` is stored as given and validated when a worktree is created
    against it; the API does not touch the filesystem from a request handler.
    """
    repo = Repository(
        name=body.name,
        local_path=body.local_path,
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
) -> list[Repository]:
    rows = await session.execute(select(Repository).order_by(Repository.name).limit(limit))
    return list(rows.scalars().all())
