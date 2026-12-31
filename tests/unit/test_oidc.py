"""D-5.4: OIDC token verification and Slack/Linear notification payloads."""

from __future__ import annotations

import time
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from studio_api.oidc import OidcConfig, OidcError, verify_oidc_token
from studio_orchestrator.notifications import NotificationConfig, notify_state

pytestmark = pytest.mark.unit


def _keypair() -> tuple[rsa.RSAPrivateKey, dict[str, Any]]:
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = private.public_key()
    numbers = public.public_numbers()
    import base64

    def b64(number: int) -> str:
        raw = number.to_bytes((number.bit_length() + 7) // 8, "big")
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    return private, {
        "keys": [
            {
                "kty": "RSA",
                "kid": "test-key",
                "use": "sig",
                "alg": "RS256",
                "n": b64(numbers.n),
                "e": b64(numbers.e),
            }
        ]
    }


@pytest.fixture()
def oidc_config() -> OidcConfig:
    return OidcConfig(
        issuer="https://idp.example",
        audience="studio",
        jwks_url="https://idp.example/.well-known/jwks.json",
        admin_emails=("admin@example.com",),
        email_domain="example.com",
    )


async def test_valid_oidc_token_yields_identity(oidc_config: OidcConfig) -> None:
    private, jwks = _keypair()
    now = int(time.time())
    token = jwt.encode(
        {
            "iss": oidc_config.issuer,
            "aud": oidc_config.audience,
            "sub": "user-1",
            "email": "dev@example.com",
            "name": "Dev",
            "groups": ["reviewers"],
            "iat": now,
            "exp": now + 300,
        },
        private,
        algorithm="RS256",
        headers={"kid": "test-key"},
    )

    async def fetch(_url: str) -> dict[str, Any]:
        return jwks

    identity = await verify_oidc_token(token, oidc_config, fetcher=fetch)
    assert identity.subject == "user-1"
    assert identity.email == "dev@example.com"
    assert identity.groups == ("reviewers",)


async def test_oidc_rejects_wrong_issuer_and_domain(oidc_config: OidcConfig) -> None:
    private, jwks = _keypair()
    now = int(time.time())

    async def fetch(_url: str) -> dict[str, Any]:
        return jwks

    bad_issuer = jwt.encode(
        {
            "iss": "https://evil.example",
            "aud": oidc_config.audience,
            "sub": "u",
            "email": "dev@example.com",
            "iat": now,
            "exp": now + 300,
        },
        private,
        algorithm="RS256",
        headers={"kid": "test-key"},
    )
    with pytest.raises(OidcError, match="rejected"):
        await verify_oidc_token(bad_issuer, oidc_config, fetcher=fetch)

    bad_domain = jwt.encode(
        {
            "iss": oidc_config.issuer,
            "aud": oidc_config.audience,
            "sub": "u",
            "email": "dev@outside.test",
            "iat": now,
            "exp": now + 300,
        },
        private,
        algorithm="RS256",
        headers={"kid": "test-key"},
    )
    with pytest.raises(OidcError, match="domain"):
        await verify_oidc_token(bad_domain, oidc_config, fetcher=fetch)


async def test_slack_and_linear_notifications_only_fire_for_human_states() -> None:
    delivered: list[tuple[str, dict[str, Any]]] = []

    async def send(url: str, payload: dict[str, Any]) -> None:
        delivered.append((url, payload))

    config = NotificationConfig(
        slack_webhook_url="https://hooks.slack.test/abc",
        linear_webhook_url="https://hooks.linear.test/def",
    )
    assert (
        await notify_state(
            ticket_id="t1", title="Fix it", state="BUILDING", config=config, sender=send
        )
        == []
    )
    names = await notify_state(
        ticket_id="t1", title="Fix it", state="HUMAN_REVIEW", config=config, sender=send
    )
    assert names == ["slack", "linear"]
    assert {url for url, _ in delivered} == {
        "https://hooks.slack.test/abc",
        "https://hooks.linear.test/def",
    }


async def test_oidc_admin_identity_and_hardening(oidc_config: OidcConfig) -> None:
    private, jwks = _keypair()
    now = int(time.time())
    admin = jwt.encode(
        {
            "iss": oidc_config.issuer,
            "aud": oidc_config.audience,
            "sub": "admin-1",
            "email": "admin@example.com",
            "iat": now,
            "exp": now + 300,
        },
        private,
        algorithm="RS256",
        headers={"kid": "test-key"},
    )

    async def fetch(_url: str) -> dict[str, Any]:
        return jwks

    identity = await verify_oidc_token(admin, oidc_config, allow_admin=True, fetcher=fetch)
    assert identity.is_admin is True

    missing_kid = jwt.encode(
        {
            "iss": oidc_config.issuer,
            "aud": oidc_config.audience,
            "sub": "admin-1",
            "email": "admin@example.com",
            "iat": now,
            "exp": now + 300,
        },
        private,
        algorithm="RS256",
    )
    with pytest.raises(OidcError, match="kid"):
        await verify_oidc_token(missing_kid, oidc_config, fetcher=fetch)

    with pytest.raises(OidcError, match="https"):
        OidcConfig(
            issuer="http://idp.example",
            audience="studio",
            jwks_url="https://idp.example/jwks.json",
        )
