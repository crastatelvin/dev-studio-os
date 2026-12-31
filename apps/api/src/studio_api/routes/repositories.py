"""Repositories: the units of work the studio operates on."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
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


@router.post("", response_model=RepositoryOut, status_code=status.HTTP_201_CREATED)
async def create_repository(
    body: RepositoryCreate, session: SessionDep, _human: HumanDep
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
) -> list[Repository]:
    rows = await session.execute(select(Repository).order_by(Repository.name).limit(limit))
    return list(rows.scalars().all())
