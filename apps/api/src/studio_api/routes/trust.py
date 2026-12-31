"""Trust promotion report (D-4.4): L0..L3 evidence and non-binding suggestions."""

from __future__ import annotations

from fastapi import APIRouter
from studio_core.errors import NotFoundError
from studio_db.models import Repository
from studio_orchestrator.trust import TrustPromoter

from studio_api.deps import SessionDep, SettingsDep
from studio_api.schemas import TrustReportOut

router = APIRouter(tags=["trust"])


@router.get("/repositories/{repo_id}/trust", response_model=TrustReportOut)
async def repository_trust(repo_id: str, session: SessionDep, cfg: SettingsDep) -> TrustReportOut:
    """Suggest lane promotions for this repository's globs without applying them."""
    repo = await session.get(Repository, repo_id)
    if repo is None:
        raise NotFoundError(f"no repository {repo_id}")
    report = await TrustPromoter(session, cfg).evaluate_repo(repo_id)
    return TrustReportOut.model_validate(report.to_json())
