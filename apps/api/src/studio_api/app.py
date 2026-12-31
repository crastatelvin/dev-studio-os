"""FastAPI application: the HTTP control plane.

Route handlers parse input, call a service, and map domain errors to status codes.
They never write ticket state directly -- the audited transition service is the only
path a status change can take, and an endpoint that bypassed it would be a hole in
the guarantees the rest of the system is built on.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from studio_core.config import Settings, load_settings
from studio_core.errors import StudioError
from studio_core.tracing import setup_tracing, shutdown_tracing
from studio_db import Database

from studio_api import __version__
from studio_api.deps import verify_bearer_token
from studio_api.hub import EventHub
from studio_api.routes.audit import router as audit_router
from studio_api.routes.auth import router as auth_router
from studio_api.routes.comments import router as comments_router
from studio_api.routes.enterprise import router as enterprise_router
from studio_api.routes.escalations import router as escalations_router
from studio_api.routes.evals import router as evals_router
from studio_api.routes.health import router as health_router
from studio_api.routes.me import router as me_router
from studio_api.routes.metrics import router as metrics_router
from studio_api.routes.notifications import router as notifications_router
from studio_api.routes.prometheus import router as prometheus_router
from studio_api.routes.repositories import router as repositories_router
from studio_api.routes.stages import router as stages_router
from studio_api.routes.status import router as status_router
from studio_api.routes.studio import router as studio_router
from studio_api.routes.team import router as team_router
from studio_api.routes.tickets import router as tickets_router
from studio_api.routes.trust import router as trust_router
from studio_api.routes.visual import router as visual_router
from studio_api.routes.webhooks import router as webhooks_router
from studio_api.routes.ws import router as ws_router
from studio_api.ws_auth import verify_ws_ticket

# Domain errors map to HTTP status once, here, rather than by every handler. The
# `code` the client sees is the stable StudioError code, not a bespoke string.
_STATUS_BY_CODE = {
    "studio.not_found": 404,
    "studio.ticket.not_found": 404,
    # A legal request that the state machine refuses is a conflict with current
    # state, not a malformed request: the caller's payload was well-formed.
    "studio.ticket": 409,
    "studio.conflict": 409,
    # DS-01: the caller could not be proven entitled to the action (e.g. a human-only
    # transition without the operator token). Not a conflict with state -- retrying
    # unchanged will fail identically -- and not a 500, which would read as a bug.
    "studio.forbidden": 403,
    "studio.budget": 402,
    "studio.tamper": 409,
    "studio.gate": 422,
    "studio.sandbox": 503,
    "studio.provider": 502,
    "studio.provider.rate_limited": 429,
}


def _status_for(exc: StudioError) -> int:
    code = getattr(exc, "code", "studio.error")
    if code in _STATUS_BY_CODE:
        return _STATUS_BY_CODE[code]
    if code.startswith("studio.provider"):
        return 502
    return 500


async def _studio_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StudioError)
    return JSONResponse(
        status_code=_status_for(exc),
        content={"code": exc.code, "message": str(exc), "detail": None},
    )


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Open the database once, close it on shutdown."""
    settings: Settings = getattr(app.state, "settings", None) or load_settings()

    # An unset chain key would mean an unsigned ledger: the anchors could be
    # rewritten by anyone with write access, so refuse to start rather than
    # advertise integrity the system does not provide.
    #
    # ``require_signing_key=True`` is what makes that promise real. The default call
    # skipped it, so the comment above described a refusal that could never happen: an
    # instance with no key started happily and then reported a ledger it could not
    # verify.
    problems = settings.validate_invariants(require_signing_key=True)
    if problems:
        raise RuntimeError("configuration violates invariants: " + "; ".join(problems))

    setup_tracing()

    database = getattr(app.state, "database", None) or Database(str(settings.db_url))
    # mkdir is a blocking syscall; in a lifespan it would stall the event loop that is
    # about to serve requests, so it goes to a worker thread.
    await asyncio.to_thread(Path(settings.blob_dir).mkdir, parents=True, exist_ok=True)

    app.state.settings = settings
    app.state.database = database
    try:
        yield
    finally:
        await database.close()
        shutdown_tracing()


def create_app(settings: Settings | None = None, database: Database | None = None) -> FastAPI:
    """Build the app. Tests pass their own settings and database."""
    app = FastAPI(
        title="Dev Studio OS",
        version=__version__,
        description="Autonomous engineering control plane with an audited state machine.",
        lifespan=lifespan,
    )
    if settings is not None:
        app.state.settings = settings
    if database is not None:
        app.state.database = database

    app.add_exception_handler(StudioError, _studio_error_handler)
    app.state.hub = EventHub(
        coalesce_ms=(settings.studio.ws_coalesce_ms if settings is not None else 16)
    )
    app.state.ws_tickets_used = {}
    app.include_router(health_router)
    app.include_router(me_router)
    app.include_router(auth_router)
    app.include_router(enterprise_router)
    app.include_router(studio_router)
    app.include_router(tickets_router)
    app.include_router(stages_router)
    app.include_router(comments_router)
    app.include_router(audit_router)
    app.include_router(repositories_router)
    app.include_router(escalations_router)
    app.include_router(team_router)
    app.include_router(metrics_router)
    app.include_router(notifications_router)
    app.include_router(status_router)
    app.include_router(evals_router)
    app.include_router(trust_router)
    app.include_router(visual_router)
    app.include_router(prometheus_router)
    app.include_router(webhooks_router)
    app.include_router(ws_router)
    # The versioned surface the cockpit and external clients target. The unprefixed
    # routes stay for the existing CLI/tests during the transition.
    for versioned in (
        health_router,
        me_router,
        auth_router,
        enterprise_router,
        studio_router,
        tickets_router,
        stages_router,
        comments_router,
        audit_router,
        repositories_router,
        escalations_router,
        team_router,
        metrics_router,
        notifications_router,
        status_router,
        evals_router,
        trust_router,
        visual_router,
        ws_router,
    ):
        app.include_router(versioned, prefix="/api/v1")
    _websocket_route(app)
    return app


def _websocket_route(app: FastAPI) -> None:
    @app.websocket("/ws")
    async def events(websocket: WebSocket) -> None:
        """Stream coalesced event frames to one cockpit client."""
        settings: Settings = websocket.app.state.settings
        authorization = websocket.headers.get("authorization")
        authorized = await verify_bearer_token(settings, authorization) if authorization else False
        if not authorized:
            ticket = websocket.query_params.get("ticket")
            if not ticket or not verify_ws_ticket(
                settings, ticket, websocket.app.state.ws_tickets_used
            ):
                await websocket.close(code=1008)
                return
        await websocket.accept()
        hub: EventHub = websocket.app.state.hub
        queue = hub.subscribe()
        try:
            while True:
                frame = await queue.get()
                await websocket.send_json(frame)
        except WebSocketDisconnect:
            return
        finally:
            hub.unsubscribe(queue)


def _dump(app: FastAPI) -> dict[str, Any]:
    """OpenAPI document. Exposed for the UI codegen and for contract tests."""
    return app.openapi()


app = create_app()
