"""Slack and Linear notifications for states humans must act on (D-5.4)."""

from __future__ import annotations

import asyncio
import json
import os
import urllib.request
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

NOTIFY_STATES = frozenset({"HUMAN_REVIEW", "BLOCKED_HUMAN"})
Sender = Callable[[str, dict[str, Any]], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class NotificationConfig:
    slack_webhook_url: str | None = None
    linear_webhook_url: str | None = None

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
