"""Short-lived signed WebSocket tickets (no long-lived bearer token in URLs)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

from studio_core.config import Settings
from studio_core.errors import ForbiddenError

PREFIX = "studio-ws-v1"
DEFAULT_TTL_SECONDS = 60


def _secret(settings: Settings) -> bytes:
    value = settings.hmac_secret or settings.audit_chain_key
    if not value:
        raise ForbiddenError("WebSocket tickets require an HMAC/audit signing secret")
    return value.encode("utf-8")


def create_ws_ticket(settings: Settings, *, ttl_seconds: int = DEFAULT_TTL_SECONDS) -> str:
    payload = json.dumps(
        {"exp": int(time.time()) + ttl_seconds, "nonce": secrets.token_urlsafe(16)},
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    encoded = base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
    signature = hmac.new(
        _secret(settings), f"{PREFIX}.{encoded}".encode(), hashlib.sha256
    ).hexdigest()
    return f"{encoded}.{signature}"


def verify_ws_ticket(settings: Settings, ticket: str, used: dict[str, int] | None = None) -> bool:
    now = int(time.time())
    if used is not None:
        for used_nonce, used_exp in list(used.items()):
            if used_exp < now:
                del used[used_nonce]
    if not ticket or "." not in ticket:
        return False
    encoded, signature = ticket.rsplit(".", 1)
    try:
        expected = hmac.new(
            _secret(settings), f"{PREFIX}.{encoded}".encode(), hashlib.sha256
        ).hexdigest()
    except ForbiddenError:
        return False
    if not hmac.compare_digest(signature, expected):
        return False
    try:
        padded = encoded + "=" * (-len(encoded) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
        exp = int(payload["exp"])
        nonce = str(payload["nonce"])
    except Exception:  # noqa: BLE001 - malformed ticket fails closed
        return False
    if exp < now:
        return False
    if used is not None:
        if nonce in used:
            return False
        used[nonce] = exp
    return True


__all__ = ["create_ws_ticket", "verify_ws_ticket"]
