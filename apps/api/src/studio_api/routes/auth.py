"""Server-side OIDC login, logout, and session cookie handling."""

from __future__ import annotations

import secrets
import time
import urllib.parse
from typing import Annotated

import httpx
import jwt
from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import RedirectResponse

from studio_api.deps import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    SESSION_TTL_SECONDS,
    HumanDep,
    SettingsDep,
    issue_session_token,
    role_for_identity,
    session_secret,
)
from studio_api.oidc import OidcConfig, OidcError, OidcIdentity, verify_oidc_token

router = APIRouter(prefix="/auth", tags=["identity"])


def _safe_next(value: str | None) -> str:
    if not value or not value.startswith("/") or value.startswith("//"):
        return "/"
    return value


async def exchange_code(config: OidcConfig, code: str) -> str:
    """Exchange an authorization code for an ID token."""
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "client_id": config.client_id,
        "redirect_uri": config.redirect_uri,
    }
    if config.client_secret:
        data["client_secret"] = config.client_secret
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(config.token_endpoint or "", data=data)
        response.raise_for_status()
        payload = response.json()
    token = payload.get("id_token") if isinstance(payload, dict) else None
    if not isinstance(token, str) or not token:
        raise OidcError("OIDC token response did not include an id_token")
    return token


def _state_token(settings: SettingsDep, next_path: str) -> str:
    now = int(time.time())
    return jwt.encode(
        {"next": next_path, "iat": now, "exp": now + 600},
        session_secret(settings),
        algorithm="HS256",
    )


@router.get("/login")
async def login(
    settings: SettingsDep,
    next: Annotated[str | None, Query()] = None,
) -> RedirectResponse:
    config = OidcConfig.from_env()
    if config is None or not config.login_configured:
        raise HTTPException(status_code=503, detail="OIDC login is not configured")
    state = _state_token(settings, _safe_next(next))
    query = urllib.parse.urlencode(
        {
            "response_type": "code",
            "client_id": config.client_id,
            "redirect_uri": config.redirect_uri,
            "scope": "openid email profile",
            "state": state,
        }
    )
    separator = "&" if "?" in (config.authorization_endpoint or "") else "?"
    return RedirectResponse(f"{config.authorization_endpoint}{separator}{query}", status_code=302)


@router.get("/callback")
async def callback(
    settings: SettingsDep,
    code: Annotated[str, Query()],
    state: Annotated[str, Query()],
) -> RedirectResponse:
    config = OidcConfig.from_env()
    if config is None:
        raise HTTPException(status_code=503, detail="OIDC login is not configured")
    try:
        claims = jwt.decode(state, session_secret(settings), algorithms=["HS256"])
    except Exception as exc:  # noqa: BLE001 - reject forged or expired state
        raise HTTPException(status_code=400, detail="invalid OIDC state") from exc
    next_path = _safe_next(str(claims.get("next") or "/"))
    try:
        id_token = await exchange_code(config, code)
        identity: OidcIdentity = await verify_oidc_token(id_token, config)
    except (OidcError, httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=401, detail=f"OIDC sign-in failed: {exc}") from exc
    role = role_for_identity(identity)
    csrf = secrets.token_urlsafe(24)
    session_token = issue_session_token(
        settings,
        actor=identity.email or identity.subject,
        display_name=identity.name or identity.email or "Human lead",
        email=identity.email,
        role=role,
        subject=identity.subject,
        csrf=csrf,
    )
    secure = request_is_secure(config)
    redirect = RedirectResponse(next_path, status_code=302)
    redirect.set_cookie(
        SESSION_COOKIE,
        session_token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/",
    )
    redirect.set_cookie(
        CSRF_COOKIE,
        csrf,
        max_age=SESSION_TTL_SECONDS,
        httponly=False,
        secure=secure,
        samesite="lax",
        path="/",
    )
    return redirect


def request_is_secure(config: OidcConfig) -> bool:
    return bool(config.redirect_uri and config.redirect_uri.startswith("https://"))


@router.post("/logout")
async def logout(response: Response, _principal: HumanDep) -> dict[str, bool]:
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    return {"ok": True}
