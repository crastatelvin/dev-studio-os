from __future__ import annotations

import base64
import json

import pytest
from studio_api.ws_auth import create_ws_ticket, verify_ws_ticket
from studio_core.config import Settings, load_settings

pytestmark = pytest.mark.unit


def _settings() -> Settings:
    base = load_settings()
    return base.model_copy(
        update={"hmac_secret": "unit-test-secret", "audit_chain_key": "unit-test-key"}
    )


def _nonce(ticket: str) -> str:
    encoded = ticket.rsplit(".", 1)[0]
    payload = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
    return str(payload["nonce"])


def test_replayed_ticket_is_rejected() -> None:
    settings = _settings()
    used: dict[str, int] = {}
    ticket = create_ws_ticket(settings)
    assert verify_ws_ticket(settings, ticket, used) is True
    assert verify_ws_ticket(settings, ticket, used) is False


def test_expired_ticket_is_rejected() -> None:
    settings = _settings()
    used: dict[str, int] = {}
    ticket = create_ws_ticket(settings, ttl_seconds=-1)
    assert verify_ws_ticket(settings, ticket, used) is False
    assert used == {}


def test_expired_nonces_are_evicted_on_subsequent_verification(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import studio_api.ws_auth as ws_auth

    clock = {"now": 1_000_000.0}
    monkeypatch.setattr(ws_auth.time, "time", lambda: clock["now"])
    settings = _settings()
    used: dict[str, int] = {}
    old_ticket = create_ws_ticket(settings, ttl_seconds=60)
    old_nonce = _nonce(old_ticket)
    assert verify_ws_ticket(settings, old_ticket, used) is True
    assert old_nonce in used

    clock["now"] += 61
    new_ticket = create_ws_ticket(settings, ttl_seconds=60)
    assert verify_ws_ticket(settings, new_ticket, used) is True
    assert old_nonce not in used
    assert len(used) == 1
