"""Golden eval comparison routes (D-4.3): latest run for the Eval Lab screen."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from sqlalchemy import select
from studio_core.errors import NotFoundError
from studio_db.models import EvalCase, EvalRun

from studio_api.deps import SessionDep
from studio_api.schemas import (
    EvalComparisonOut,
    EvalRunSummaryOut,
    RegressionCaseOut,
)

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


@router.get("/runs", response_model=list[EvalRunSummaryOut])
async def list_eval_runs(
    session: SessionDep,
    limit: int = 50,
) -> list[EvalRunSummaryOut]:
    """Newest persisted eval runs, including suite and batch metadata."""
    capped = max(1, min(limit, 200))
    runs = list(
        (
            await session.scalars(
                select(EvalRun).order_by(EvalRun.created_at.desc(), EvalRun.id.desc()).limit(capped)
            )
        ).all()
    )
    summaries: list[EvalRunSummaryOut] = []
    for run in runs:
        detail = run.detail if isinstance(run.detail, dict) else {}
        comparison = detail.get("comparison")
        profiles = comparison.get("profiles") if isinstance(comparison, dict) else None
        batch_id = detail.get("batch_id")
        summaries.append(
            EvalRunSummaryOut(
                id=run.id,
                suite=run.suite,
                model_id=run.model_id,
                passed=run.passed,
                failed=run.failed,
                total=run.total,
                pass_rate=float(run.pass_rate),
                usd_cost=float(run.usd_cost),
                duration_ms=run.duration_ms,
                baseline_run_id=run.baseline_run_id,
                baseline_pass_rate=(
                    float(run.baseline_pass_rate) if run.baseline_pass_rate is not None else None
                ),
                regression=run.regression,
                batch_id=str(batch_id) if batch_id is not None else None,
                candidate_count=len(profiles) if isinstance(profiles, list) else 1,
                created_at=run.created_at,
            )
        )
    return summaries


@router.get("/runs/{run_id}")
async def get_eval_run(run_id: str, session: SessionDep) -> dict[str, Any]:
    """One persisted evaluation run, with its full metric detail."""
    run = await session.get(EvalRun, run_id)
    if run is None:
        raise NotFoundError(f"no eval run {run_id}")
    cases = list(
        (
            await session.scalars(
                select(EvalCase)
                .where(EvalCase.source_ticket_id.is_not(None))
                .order_by(EvalCase.created_at.desc())
                .limit(100)
            )
        ).all()
    )
    regression_cases = [
        RegressionCaseOut(
            id=case.id,
            source_ticket_id=case.source_ticket_id,
            difficulty=case.difficulty,
            base_commit_sha=case.base_commit_sha,
            created_at=case.created_at,
        ).model_dump()
        for case in cases
    ]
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
        "regression_cases": regression_cases,
        "created_at": run.created_at,
    }
