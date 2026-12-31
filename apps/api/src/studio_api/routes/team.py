"""Team & routing route (D-3.7): roles, DS-03 status and the trust lanes."""

from __future__ import annotations

from fastapi import APIRouter

from studio_api.deps import SettingsDep
from studio_api.schemas import LaneOut, RoleOut, TeamOut

router = APIRouter(tags=["team"])

ROLES = ("architect", "builder", "qa", "reviewer", "scribe")


@router.get("/team", response_model=TeamOut)
def team(cfg: SettingsDep) -> TeamOut:
    """The routing picture the Team screen renders."""
    roles = []
    for role in ROLES:
        spec = getattr(cfg.models, role)
        roles.append(
            RoleOut(
                role=role,
                model_id=spec.model_id,
                provider=spec.provider,
                family=cfg.models.family(role),
                input_usd_per_mtok=spec.input_usd_per_mtok,
                output_usd_per_mtok=spec.output_usd_per_mtok,
            )
        )
    lanes = [
        LaneOut(name=name, autonomy=legal.autonomy, globs=list(legal.globs))
        for name, legal in cfg.lanes.items()
    ]
    return TeamOut(roles=roles, maker_checker_ok=cfg.reviewer_family_differs(), lanes=lanes)
