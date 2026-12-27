"""Health and readiness.

The version of health that matters here is not "did the process start" but "can
this system still be trusted": the database answers, the audit chain verifies, and
the configuration does not violate an invariant. A control plane that reports
healthy while its ledger is broken is worse than one that reports unhealthy.
"""

from __future__ import annotations

from fastapi import APIRouter, Response, status
from studio_integrity.audit import Ledger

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
    if db_ok:
        ok, _bad_seq = await Ledger(session).verify()
        chain_ok = ok

    violations = cfg.validate_invariants()
    healthy = db_ok and chain_ok and not violations
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return HealthOut(
        status="ok" if healthy else "degraded",
        database=db_ok,
        audit_chain_ok=chain_ok,
        config_violations=violations,
        version=__version__,
    )
