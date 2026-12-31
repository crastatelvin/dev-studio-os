"""FastAPI dependencies: settings, database, auth, and per-request sessions.

The API never owns business logic. It parses input, delegates to a service, and
maps domain errors onto status codes. Keeping that boundary strict is what stops
HTTP handlers from becoming a second, unaudited way to change ticket state.
"""

from __future__ import annotations

import hmac
import os
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated, Any

import jwt
from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from studio_core.config import Settings
from studio_core.errors import ForbiddenError
from studio_db import Database

from studio_api.oidc import OidcConfig, OidcError, OidcIdentity, verify_oidc_token

SESSION_COOKIE = "studio_session"
CSRF_COOKIE = "studio_csrf"
SESSION_TTL_SECONDS = 8 * 3600

ROLE_CAPABILITIES: dict[str, tuple[str, ...]] = {
    "viewer": ("read",),
    "reviewer": ("read", "write", "approve", "manage_routing"),
    "admin": (
        "read",
        "write",
        "approve",
        "halt",
        "manage_repositories",
        "manage_settings",
        "manage_policy",
        "manage_campaigns",
        "manage_routing",
        "bulk",
    ),
}


@dataclass(frozen=True, slots=True)
class HumanPrincipal:
    """The authenticated human and the capabilities this request may use."""

    actor: str
    display_name: str
    email: str | None
    role: str
    auth_method: str
    csrf: str | None = None
    subject: str | None = None

    @property
    def capabilities(self) -> tuple[str, ...]:
        return ROLE_CAPABILITIES.get(self.role, ROLE_CAPABILITIES["viewer"])

    def can(self, capability: str) -> bool:
        return capability in self.capabilities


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
    async with database.session() as session:
        yield session


def _bearer(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip() or None
    return None


def session_secret(settings: Settings) -> str:
    """Secret for signing local sessions. Never derived from an empty value."""
    secret = (
        os.environ.get("STUDIO_SESSION_SECRET")
        or settings.human_token
        or os.environ.get("STUDIO_AUDIT_CHAIN_KEY")
        or settings.audit_chain_key
    )
    if not secret:
        raise ForbiddenError("session signing is not configured")
    return str(secret)


def role_for_identity(identity: OidcIdentity) -> str:
    if identity.is_admin:
        return "admin"
    raw = os.environ.get("STUDIO_OIDC_VIEWER_GROUPS", "viewers,read-only")
    viewer_groups = {item.strip().lower() for item in raw.split(",") if item.strip()}
    groups = {group.lower() for group in identity.groups}
    if groups & viewer_groups:
        return "viewer"
    return "reviewer"


def issue_session_token(
    settings: Settings,
    *,
    actor: str,
    display_name: str,
    email: str | None,
    role: str,
    subject: str | None = None,
    csrf: str,
    ttl_seconds: int = SESSION_TTL_SECONDS,
) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "sub": subject or actor,
            "actor": actor,
            "name": display_name,
            "email": email,
            "role": role,
            "csrf": csrf,
            "auth_method": "session",
            "iat": now,
            "exp": now + ttl_seconds,
        },
        session_secret(settings),
        algorithm="HS256",
    )


def _principal_from_session(settings: Settings, token: str) -> HumanPrincipal | None:
    try:
        claims = jwt.decode(token, session_secret(settings), algorithms=["HS256"])
    except Exception:  # noqa: BLE001 - an invalid session is simply anonymous
        return None
    role = str(claims.get("role") or "viewer")
    if role not in ROLE_CAPABILITIES:
        return None
    return HumanPrincipal(
        actor=str(claims.get("actor") or claims.get("email") or claims.get("sub") or "human"),
        display_name=str(claims.get("name") or claims.get("email") or "Human lead"),
        email=str(claims["email"]) if claims.get("email") else None,
        role=role,
        auth_method="session",
        csrf=str(claims.get("csrf")) if claims.get("csrf") else None,
        subject=str(claims.get("sub")) if claims.get("sub") else None,
    )


async def resolve_principal(request: Request, settings: Settings) -> HumanPrincipal | None:
    """Resolve a bearer credential or the server-side session cookie."""
    operator_name = os.environ.get("STUDIO_OPERATOR_NAME", "Human lead")
    token = _bearer(request.headers.get("authorization"))
    if token:
        if settings.human_token and hmac.compare_digest(token, settings.human_token):
            return HumanPrincipal(
                actor="human",
                display_name=operator_name,
                email=None,
                role="admin",
                auth_method="operator",
            )
        oidc = OidcConfig.from_env()
        if oidc is not None:
            try:
                identity = await verify_oidc_token(token, oidc)
            except OidcError:
                return None
            role = role_for_identity(identity)
            return HumanPrincipal(
                actor=identity.email or identity.subject,
                display_name=identity.name or identity.email or operator_name,
                email=identity.email,
                role=role,
                auth_method="oidc",
                subject=identity.subject,
            )
        return None
    cookie = request.cookies.get(SESSION_COOKIE)
    if cookie:
        return _principal_from_session(settings, cookie)
    return None


async def require_human_auth(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> HumanPrincipal:
    """Accept the operator token, a verified OIDC bearer token, or a session.

    Session-authenticated mutations require the matching CSRF header. Every
    mutation endpoint fails closed when no human credential is configured.
    """
    principal = await resolve_principal(request, settings)
    if principal is None:
        raise ForbiddenError("human action requires 'Authorization: Bearer <token>' or a session")
    if principal.auth_method == "session" and request.method.upper() not in {
        "GET",
        "HEAD",
        "OPTIONS",
    }:
        presented = request.headers.get("x-csrf-token")
        if (
            not principal.csrf
            or not presented
            or not hmac.compare_digest(presented, principal.csrf)
        ):
            raise ForbiddenError("session mutation requires a matching X-CSRF-Token header")
    return principal


def require_capability(capability: str) -> Any:
    async def dependency(
        principal: Annotated[HumanPrincipal, Depends(require_human_auth)],
    ) -> HumanPrincipal:
        if not principal.can(capability):
            raise ForbiddenError(f"role {principal.role!r} lacks the {capability!r} capability")
        return principal

    return dependency


SettingsDep = Annotated[Settings, Depends(get_settings)]
DatabaseDep = Annotated[Database, Depends(get_database)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]
HumanDep = Annotated[HumanPrincipal, Depends(require_human_auth)]
WriteDep = Annotated[HumanPrincipal, Depends(require_capability("write"))]
ApproveDep = Annotated[HumanPrincipal, Depends(require_capability("approve"))]
AdminDep = Annotated[HumanPrincipal, Depends(require_capability("manage_settings"))]
PolicyDep = Annotated[HumanPrincipal, Depends(require_capability("manage_policy"))]
CampaignDep = Annotated[HumanPrincipal, Depends(require_capability("manage_campaigns"))]
RoutingDep = Annotated[HumanPrincipal, Depends(require_capability("manage_routing"))]
BulkDep = Annotated[HumanPrincipal, Depends(require_capability("bulk"))]


def require_human_token(
    settings: Settings,
    authorization: str | None,
) -> None:
    """Legacy synchronous operator-token guard kept for older route helpers."""
    expected = settings.human_token
    if not expected:
        raise ForbiddenError("human actions are disabled: STUDIO_HUMAN_TOKEN is not configured")
    token = _bearer(authorization)
    if not token or not hmac.compare_digest(token, expected):
        raise ForbiddenError("invalid human token")


async def verify_bearer_token(settings: Settings, authorization: str | None) -> bool:
    """Check a bearer credential for non-HTTP callers such as WebSockets."""
    token = _bearer(authorization)
    if not token:
        return False
    if settings.human_token and hmac.compare_digest(token, settings.human_token):
        return True
    oidc = OidcConfig.from_env()
    if oidc is None:
        return False
    try:
        await verify_oidc_token(token, oidc)
    except OidcError:
        return False
    return True
