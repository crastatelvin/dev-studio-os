"""FastAPI dependencies: settings, database, and per-request sessions.

The API never owns business logic. It parses input, delegates to a service, and
maps domain errors onto status codes. Keeping that boundary strict is what stops
HTTP handlers from becoming a second, unaudited way to change ticket state.
"""

from __future__ import annotations

import hmac
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession
from studio_core.config import Settings
from studio_core.errors import ForbiddenError
from studio_db import Database

from studio_api.oidc import OidcConfig, OidcError, verify_oidc_token


def get_settings(request: Request) -> Settings:
    """Settings loaded once at application startup."""
    settings: Settings = request.app.state.settings
    return settings


def get_database(request: Request) -> Database:
    database: Database = request.app.state.database
    return database


async def get_session(
    database: Annotated[Database, Depends(get_database)],
) -> AsyncIterator[AsyncSession]:
    """One committed-or-rolled-back session per request.

    A handler that raises rolls back; a handler that returns commits. Route code
    therefore must not call ``commit`` itself -- transactions are the boundary's job.
    """
    async with database.session() as session:
        yield session


def require_human_token(
    settings: Annotated[Settings, Depends(get_settings)],
    authorization: Annotated[str | None, Header()] = None,
) -> None:
    """Prove the caller is the human before it may act as one (DS-01).

    A human-only transition is the approval step, and the ``actor`` field in the request
    body is a claim, not evidence: unauthenticated, any client could send
    ``{"actor": "human"}`` and approve its own merge. The shared operator secret is the
    only evidence this deployment has, so a human action has to present it.

    Fails closed. If ``STUDIO_HUMAN_TOKEN`` is unset, no human action is possible rather
    than every human action being allowed -- a missing secret must not collapse into an
    open door. A deployment that wants human approvals must configure the token.

    Only human actions go through here. Machine roles (architect, builder, reviewer,
    scribe) are dispatched by the orchestrator itself, not by remote callers, so
    requiring a bearer token from them would guard nothing and break the pipeline.
    """
    expected = settings.human_token
    if not expected:
        raise ForbiddenError(
            "human actions are disabled: STUDIO_HUMAN_TOKEN is not configured, so the "
            "caller cannot be proven to be the human"
        )
    if not authorization or not authorization.lower().startswith("bearer "):
        raise ForbiddenError("human action requires 'Authorization: Bearer <STUDIO_HUMAN_TOKEN>'")
    presented = authorization[7:].strip()
    # Constant-time: a byte-by-byte comparison leaks the secret through response timing.
    if not hmac.compare_digest(presented, expected):
        raise ForbiddenError("invalid human token")


async def require_human_auth(
    settings: Annotated[Settings, Depends(get_settings)],
    authorization: Annotated[str | None, Header()] = None,
) -> None:
    """Accept the operator bearer token or a verified OIDC human token.

    Both are human credentials. Fail closed when neither is configured, and never
    fall back to an unauthenticated request.
    """
    if not authorization or not authorization.lower().startswith("bearer "):
        raise ForbiddenError("human action requires 'Authorization: Bearer <token>'")
    presented = authorization[7:].strip()
    expected = settings.human_token
    if expected and hmac.compare_digest(presented, expected):
        return
    oidc = OidcConfig.from_env()
    if oidc is not None:
        try:
            await verify_oidc_token(presented, oidc)
        except OidcError as exc:
            raise ForbiddenError(f"invalid human credentials: {exc}") from exc
        return
    if not expected:
        raise ForbiddenError(
            "human actions are disabled: STUDIO_HUMAN_TOKEN and OIDC are not configured"
        )
    raise ForbiddenError("invalid human token")


SettingsDep = Annotated[Settings, Depends(get_settings)]
DatabaseDep = Annotated[Database, Depends(get_database)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]
HumanDep = Annotated[None, Depends(require_human_auth)]
