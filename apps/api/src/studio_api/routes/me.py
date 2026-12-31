"""Operator identity for the cockpit shell and capability-aware controls."""

from __future__ import annotations

import os
from typing import Annotated

from fastapi import APIRouter, Header, Request

from studio_api.deps import ROLE_CAPABILITIES, SettingsDep, resolve_principal
from studio_api.oidc import OidcConfig
from studio_api.schemas import MeOut

router = APIRouter(tags=["identity"])


@router.get("/me", response_model=MeOut)
async def whoami(
    request: Request,
    settings: SettingsDep,
    authorization: Annotated[str | None, Header()] = None,
) -> MeOut:
    """Report who the caller is, without turning an anonymous read into a 401."""
    oidc = OidcConfig.from_env()
    operator_name = os.environ.get("STUDIO_OPERATOR_NAME", "Human lead")
    principal = await resolve_principal(request, settings)
    if principal is not None:
        return MeOut(
            authenticated=True,
            actor=principal.actor,
            display_name=principal.display_name,
            email=principal.email,
            auth_method=principal.auth_method,
            roles=[principal.role],
            capabilities=list(principal.capabilities),
            oidc_enabled=oidc is not None,
            operator_name=operator_name,
        )
    return MeOut(
        authenticated=False,
        actor="guest",
        display_name="Read-only viewer",
        email=None,
        auth_method="none",
        roles=["viewer"],
        capabilities=list(ROLE_CAPABILITIES["viewer"]),
        oidc_enabled=oidc is not None,
        operator_name=operator_name,
    )
