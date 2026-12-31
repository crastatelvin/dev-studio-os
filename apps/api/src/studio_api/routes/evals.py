"""Golden eval comparison routes (D-4.3): latest run for the Eval Lab screen."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from sqlalchemy import select
from studio_core.errors import NotFoundError
from studio_db.models import EvalRun

from studio_api.deps import SessionDep
from studio_api.schemas import EvalComparisonOut

router = APIRouter(prefix="/evals", tags=["evals"])


def _empty() -> EvalComparisonOut:
    return EvalComparisonOut()


@router.get("", response_model=EvalComparisonOut)
async def latest_eval_comparison(session: SessionDep) -> EvalComparisonOut:
    """The newest comparison across two or more candidate profiles."""
    latest = await session.scalar(
        select(EvalRun).order_by(EvalRun.created_at.desc(), EvalRun.id.desc()).limit(1)
    )
    if latest is None or not isinstance(latest.detail, dict):
        return _empty()
    comparison = latest.detail.get("comparison")
    if not isinstance(comparison, dict):
        return _empty()
    return EvalComparisonOut.model_validate(comparison)


@router.get("/runs/{run_id}")
async def get_eval_run(run_id: str, session: SessionDep) -> dict[str, Any]:
    """One persisted evaluation run, with its full metric detail."""
    run = await session.get(EvalRun, run_id)
    if run is None:
        raise NotFoundError(f"no eval run {run_id}")
    return {
        "id": run.id,
        "suite": run.suite,
        "model_id": run.model_id,
        "passed": run.passed,
        "failed": run.failed,
        "total": run.total,
        "pass_rate": float(run.pass_rate),
        "usd_cost": float(run.usd_cost),
        "duration_ms": run.duration_ms,
        "detail": run.detail,
        "created_at": run.created_at,
    }
