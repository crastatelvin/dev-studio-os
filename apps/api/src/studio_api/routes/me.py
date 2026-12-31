"""Operator identity for the cockpit shell and capability-aware controls."""

from __future__ import annotations

import hmac
import os
from typing import Annotated

from fastapi import APIRouter, Header

from studio_api.deps import SettingsDep
from studio_api.oidc import OidcConfig, OidcError, verify_oidc_token
from studio_api.schemas import MeOut

router = APIRouter(tags=["identity"])

_READ = ["read"]
_ADMIN = ["read", "write", "approve", "halt", "manage_repositories", "manage_settings"]


def _bearer(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip() or None
    return None


@router.get("/me", response_model=MeOut)
async def whoami(
    settings: SettingsDep,
    authorization: Annotated[str | None, Header()] = None,
) -> MeOut:
    """Report who the caller is, without turning an anonymous read into a 401.

    The read side of the studio is intentionally viewable without credentials. The
    UI uses the authenticated flag to explain why mutating actions need sign-in;
    the server still enforces human credentials on every mutation.
    """
    oidc = OidcConfig.from_env()
    operator_name = os.environ.get("STUDIO_OPERATOR_NAME", "Human lead")
    token = _bearer(authorization)
    if token:
        if settings.human_token and hmac.compare_digest(token, settings.human_token):
            return MeOut(
                authenticated=True,
                actor="human",
                display_name=operator_name,
                email=None,
                auth_method="operator",
                roles=["admin"],
                capabilities=_ADMIN,
                oidc_enabled=oidc is not None,
                operator_name=operator_name,
            )
        if oidc is not None:
            try:
                identity = await verify_oidc_token(token, oidc)
            except OidcError:
                pass
            else:
                return MeOut(
                    authenticated=True,
                    actor=identity.email or identity.subject,
                    display_name=identity.name or identity.email or "Human lead",
                    email=identity.email,
                    auth_method="oidc",
                    roles=["admin"] if identity.is_admin else ["reviewer"],
                    capabilities=_ADMIN if identity.is_admin else _READ + ["write", "approve"],
                    oidc_enabled=True,
                    operator_name=operator_name,
                )
    return MeOut(
        authenticated=False,
        actor="guest",
        display_name="Read-only viewer",
        email=None,
        auth_method="none",
        roles=["viewer"],
        capabilities=_READ,
        oidc_enabled=oidc is not None,
        operator_name=operator_name,
    )
