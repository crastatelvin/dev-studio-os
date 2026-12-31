"""Studio-level pause and resume controls (human-only, audit-chained)."""

from __future__ import annotations

from fastapi import APIRouter, Request
from studio_db.studio_state import HALT_EVENT, RESUME_EVENT, StudioRuntimeState, read_studio_state
from studio_integrity.audit import Ledger

from studio_api.deps import HumanDep, SessionDep
from studio_api.hub import EVENTS_FRAME
from studio_api.schemas import StudioControlRequest, StudioStateOut

router = APIRouter(prefix="/studio", tags=["studio"])


def _out(state: StudioRuntimeState) -> StudioStateOut:
    return StudioStateOut(
        halted=state.halted,
        reason=state.reason,
        changed_by=state.changed_by,
        changed_at=state.changed_at.isoformat() if state.changed_at is not None else None,
        seq=state.seq,
    )


@router.get("/state", response_model=StudioStateOut)
async def studio_state(session: SessionDep) -> StudioStateOut:
    return _out(await read_studio_state(session))


async def _set_paused(
    request: Request,
    session: SessionDep,
    body: StudioControlRequest,
    event: str,
) -> StudioStateOut:
    row = await Ledger(session).append(event, "human", {"reason": body.reason})
    await request.app.state.hub.publish(
        {
            "type": EVENTS_FRAME,
            "events": [
                {
                    "type": event,
                    "reason": body.reason,
                    "seq": row.seq,
                }
            ],
        }
    )
    return _out(await read_studio_state(session))


@router.post("/halt", response_model=StudioStateOut)
async def halt_studio(
    body: StudioControlRequest,
    request: Request,
    session: SessionDep,
    _human: HumanDep,
) -> StudioStateOut:
    return await _set_paused(request, session, body, HALT_EVENT)


@router.post("/resume", response_model=StudioStateOut)
async def resume_studio(
    body: StudioControlRequest,
    request: Request,
    session: SessionDep,
    _human: HumanDep,
) -> StudioStateOut:
    return await _set_paused(request, session, body, RESUME_EVENT)
