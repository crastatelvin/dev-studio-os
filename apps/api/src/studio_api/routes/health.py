"""Health and readiness.

The version of health that matters here is not "did the process start" but "can
this system still be trusted": the database answers, the audit chain verifies, and
the configuration does not violate an invariant. A control plane that reports
healthy while its ledger is broken is worse than one that reports unhealthy.
"""

from __future__ import annotations

from fastapi import APIRouter, Response, status
from studio_integrity.audit import verify_chain_of_record

from studio_api import __version__
from studio_api.deps import DatabaseDep, SessionDep, SettingsDep
from studio_api.schemas import HealthOut

router = APIRouter(tags=["health"])


@router.get("/healthz", response_model=HealthOut)
async def healthz(
    response: Response,
    session: SessionDep,
    database: DatabaseDep,
    cfg: SettingsDep,
) -> HealthOut:
    """Liveness plus integrity. Returns 503 when the ledger does not verify."""
    db_ok = await database.health()
    chain_ok = False
    detail = "database unavailable"
    if db_ok:
        # The chain of record, not a bare chain walk: the walk is circular and cannot
        # see a truncation, which is the one attack the ledger exists to expose.
        result = await verify_chain_of_record(
            session,
            secret=cfg.audit_chain_key_bytes(),
            anchor_dir=cfg.anchor_path(),
        )
        chain_ok = result.ok
        detail = result.detail

    violations = cfg.validate_invariants()
    healthy = db_ok and chain_ok and not violations
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return HealthOut(
        status="ok" if healthy else "degraded",
        database=db_ok,
        audit_chain_ok=chain_ok,
        audit_detail=detail,
        config_violations=violations,
        version=__version__,
    )
