"""Slack and Linear notifications for states humans must act on (D-5.4)."""

from __future__ import annotations

import asyncio
import json
import os
import urllib.parse
import urllib.request
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

NOTIFY_STATES = frozenset({"HUMAN_REVIEW", "BLOCKED_HUMAN", "BLOCKED_TAMPER"})
Sender = Callable[[str, dict[str, Any]], Awaitable[None]]


def _validated_webhook(url: str | None, *, name: str) -> str | None:
    if url is None or url == "":
        return None
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError(f"{name} must be an https URL with a hostname")
    return url


@dataclass(frozen=True, slots=True)
class NotificationConfig:
    slack_webhook_url: str | None = None
    linear_webhook_url: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "slack_webhook_url",
            _validated_webhook(self.slack_webhook_url, name="slack_webhook_url"),
        )
        object.__setattr__(
            self,
            "linear_webhook_url",
            _validated_webhook(self.linear_webhook_url, name="linear_webhook_url"),
        )

    @classmethod
    def from_env(cls) -> NotificationConfig:
        return cls(
            slack_webhook_url=os.environ.get("STUDIO_SLACK_WEBHOOK_URL") or None,
            linear_webhook_url=os.environ.get("STUDIO_LINEAR_WEBHOOK_URL") or None,
        )


def _post_json(url: str, payload: dict[str, Any]) -> None:
    request = urllib.request.Request(  # noqa: S310 - operator-controlled webhook URL
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310 - operator URL
        response.read()


async def _default_send(url: str, payload: dict[str, Any]) -> None:
    await asyncio.to_thread(_post_json, url, payload)


async def notify_state(
    *,
    ticket_id: str,
    title: str,
    state: str,
    config: NotificationConfig | None = None,
    sender: Sender | None = None,
) -> list[str]:
    """Send the human-action state to configured Slack/Linear webhooks."""
    if state not in NOTIFY_STATES:
        return []
    cfg = config or NotificationConfig.from_env()
    send = sender or _default_send
    message = f"Dev Studio OS: {ticket_id} '{title}' is now {state}"
    targets: list[tuple[str, str, dict[str, Any]]] = []
    if cfg.slack_webhook_url:
        targets.append(("slack", cfg.slack_webhook_url, {"text": message}))
    if cfg.linear_webhook_url:
        targets.append(
            (
                "linear",
                cfg.linear_webhook_url,
                {
                    "action": "create",
                    "type": "issue",
                    "data": {
                        "title": message,
                        "description": f"Ticket {ticket_id} reached {state}",
                    },
                },
            )
        )
    delivered: list[str] = []
    for name, url, payload in targets:
        await send(url, payload)
        delivered.append(name)
    return delivered


__all__ = ["NOTIFY_STATES", "NotificationConfig", "notify_state"]
