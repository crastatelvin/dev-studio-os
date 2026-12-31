"""OIDC SSO token validation for the control plane (D-5.4).

The API is the authority for human identity: an ID/access token is verified against
the configured issuer's JWKS, audience and expiry before an email/group is trusted.
Wrong signature, issuer, audience or expiry fails closed with ``OidcError``.
"""

from __future__ import annotations

import os
import time
import urllib.parse
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import httpx
import jwt
from jwt import PyJWKSet
from studio_core.errors import StudioError


class OidcError(StudioError):
    code = "studio.auth.oidc"


@dataclass(frozen=True, slots=True)
class OidcConfig:
    issuer: str
    audience: str
    jwks_url: str
    admin_emails: tuple[str, ...] = ()
    email_domain: str | None = None
    authorization_endpoint: str | None = None
    token_endpoint: str | None = None
    client_id: str | None = None
    client_secret: str | None = None
    redirect_uri: str | None = None

    def __post_init__(self) -> None:
        for name, value in (("issuer", self.issuer), ("jwks_url", self.jwks_url)):
            parsed = urllib.parse.urlparse(value)
            if parsed.scheme != "https" or not parsed.hostname:
                raise OidcError(f"OIDC {name} must be an https URL with a hostname")

    @classmethod
    def from_env(cls) -> OidcConfig | None:
        issuer = os.environ.get("STUDIO_OIDC_ISSUER")
        audience = os.environ.get("STUDIO_OIDC_AUDIENCE")
        jwks_url = os.environ.get("STUDIO_OIDC_JWKS_URL")
        if not issuer or not audience or not jwks_url:
            return None
        admins = os.environ.get("STUDIO_OIDC_ADMIN_EMAILS", "")
        return cls(
            issuer=issuer,
            audience=audience,
            jwks_url=jwks_url,
            admin_emails=tuple(e.strip().lower() for e in admins.split(",") if e.strip()),
            email_domain=os.environ.get("STUDIO_OIDC_EMAIL_DOMAIN") or None,
            authorization_endpoint=os.environ.get("STUDIO_OIDC_AUTHORIZATION_ENDPOINT") or None,
            token_endpoint=os.environ.get("STUDIO_OIDC_TOKEN_ENDPOINT") or None,
            client_id=os.environ.get("STUDIO_OIDC_CLIENT_ID") or None,
            client_secret=os.environ.get("STUDIO_OIDC_CLIENT_SECRET") or None,
            redirect_uri=os.environ.get("STUDIO_OIDC_REDIRECT_URI") or None,
        )

    @property
    def login_configured(self) -> bool:
        return bool(
            self.authorization_endpoint
            and self.token_endpoint
            and self.client_id
            and self.redirect_uri
        )


@dataclass(frozen=True, slots=True)
class OidcIdentity:
    subject: str
    email: str | None = None
    name: str | None = None
    groups: tuple[str, ...] = ()
    is_admin: bool = False


JwksFetcher = Callable[[str], Awaitable[dict[str, Any]]]


_JWKS_TTL_SECONDS = 300.0
_JWKS_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


async def _fetch_jwks(url: str) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.get(url)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise OidcError("OIDC JWKS response was not an object")
        return payload


async def _get_jwks(url: str) -> dict[str, Any]:
    now = time.monotonic()
    cached = _JWKS_CACHE.get(url)
    if cached is not None and now < cached[0]:
        return cached[1]
    payload = await _fetch_jwks(url)
    _JWKS_CACHE[url] = (now + _JWKS_TTL_SECONDS, payload)
    return payload


async def verify_oidc_token(
    token: str,
    config: OidcConfig,
    *,
    allow_admin: bool = False,
    fetcher: JwksFetcher | None = None,
) -> OidcIdentity:
    """Verify a bearer token and return the human identity behind it."""
    if not token:
        raise OidcError("missing OIDC bearer token")
    fetch = fetcher or _get_jwks
    try:
        jwks = await fetch(config.jwks_url)
        key_set = PyJWKSet.from_dict(jwks)
        unverified = jwt.get_unverified_header(token)
        algorithm = str(unverified.get("alg") or "")
        if algorithm not in {"RS256", "RS384", "RS512", "ES256", "ES384", "ES512"}:
            raise OidcError(f"unsupported OIDC signing algorithm: {algorithm!r}")
        kid = unverified.get("kid")
        if not isinstance(kid, str) or not kid:
            raise OidcError("OIDC token is missing the key id (kid) header")
        try:
            signing_key = key_set[kid]
        except KeyError as exc:
            raise OidcError(f"OIDC token references unknown key id: {kid}") from exc
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=[algorithm],
            audience=config.audience,
            issuer=config.issuer,
            options={"require": ["exp", "iat", "sub"]},
        )
    except OidcError:
        raise
    except Exception as exc:  # noqa: BLE001 - all token failures fail closed
        raise OidcError(f"OIDC token rejected: {exc}") from exc

    email = str(claims["email"]).lower() if claims.get("email") else None
    if config.email_domain and (
        email is None or not email.endswith("@" + config.email_domain.lower())
    ):
        raise OidcError("OIDC identity email is outside the allowed domain")
    is_admin = bool(email is not None and email in config.admin_emails)
    if allow_admin and not is_admin:
        raise OidcError("OIDC identity is not an administrator")

    groups = claims.get("groups") or []
    if isinstance(groups, str):
        groups = [groups]
    return OidcIdentity(
        subject=str(claims["sub"]),
        email=email,
        name=str(claims["name"]) if claims.get("name") else None,
        groups=tuple(str(group) for group in groups),
        is_admin=is_admin,
    )


__all__ = ["OidcConfig", "OidcError", "OidcIdentity", "verify_oidc_token"]
