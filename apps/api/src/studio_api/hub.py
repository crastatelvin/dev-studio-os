"""The live event hub behind the cockpit's WebSocket (D-3.1).

Tickets change status in bursts -- a transition writes an audit row and a stage run in
the same breath -- and a UI that received one frame per row would repaint several
times for a single move. The hub therefore coalesces: events published inside the
``coalesce_ms`` window (16ms, from ``studio.ws_coalesce_ms``) leave as one frame.

The hub is deliberately in-process. It carries UI fan-out, not durable state; the
audit ledger is the record, and a client that missed a frame re-reads the REST v1
endpoints rather than replaying the socket.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import Any

#: The frame type every batch carries, so a client can tell a coalesced batch from a
#: future single-event frame without guessing by shape.
EVENTS_FRAME = "events"


class EventHub:
    """Fan-out of coalesced event frames to connected subscribers."""

    def __init__(self, *, coalesce_ms: int = 16, max_queue: int = 256) -> None:
        self.coalesce_ms = coalesce_ms
        self.max_queue = max_queue
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self._pending: list[dict[str, Any]] = []
        self._flusher: asyncio.Task[None] | None = None

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        """Register a subscriber; the caller reads frames from the returned queue."""
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=self.max_queue)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.discard(queue)

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)

    async def publish(self, event: dict[str, Any]) -> None:
        """Queue an event for the next coalesced frame."""
        self._pending.append(event)
        if self._flusher is None or self._flusher.done():
            self._flusher = asyncio.create_task(self._flush_after_window())

    async def _flush_after_window(self) -> None:
        await asyncio.sleep(self.coalesce_ms / 1000)
        batch = self._pending
        self._pending = []
        if not batch:
            return
        frame = {"type": EVENTS_FRAME, "events": batch}
        for queue in list(self._subscribers):
            try:
                queue.put_nowait(frame)
            except asyncio.QueueFull:
                # A slow consumer loses a frame rather than stalling the hub; it can
                # re-read the REST endpoints, which are the record.
                continue

    async def close(self) -> None:
        """Cancel any pending flush, e.g. on shutdown."""
        if self._flusher is not None and not self._flusher.done():
            self._flusher.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._flusher
        self._pending.clear()


__all__ = ["EVENTS_FRAME", "EventHub"]
