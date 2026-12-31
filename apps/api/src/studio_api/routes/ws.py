"""Short-lived WebSocket ticket endpoint."""

from __future__ import annotations

from fastapi import APIRouter

from studio_api.deps import HumanDep, SettingsDep
from studio_api.ws_auth import create_ws_ticket

router = APIRouter(tags=["auth"])


@router.post("/ws-ticket")
async def issue_ws_ticket(cfg: SettingsDep, _human: HumanDep) -> dict[str, object]:
    """Mint a short-lived, single-use ticket for the cockpit WebSocket."""
    return {"ticket": create_ws_ticket(cfg), "expires_in": 60}
