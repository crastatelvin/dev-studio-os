"""The live event hub: coalescing, fan-out, and unsubscribe (D-3.1)."""

from __future__ import annotations

import asyncio

import pytest
from studio_api.hub import EVENTS_FRAME, EventHub

pytestmark = pytest.mark.unit


async def test_events_in_one_window_leave_as_a_single_frame() -> None:
    hub = EventHub(coalesce_ms=16)
    queue = hub.subscribe()
    for seq in range(50):
        await hub.publish({"seq": seq})

    frame = await asyncio.wait_for(queue.get(), timeout=1.0)

    assert frame["type"] == EVENTS_FRAME
    assert [e["seq"] for e in frame["events"]] == list(range(50))
    assert queue.empty()
    await hub.close()


async def test_events_past_the_window_are_separate_frames() -> None:
    hub = EventHub(coalesce_ms=16)
    queue = hub.subscribe()

    await hub.publish({"n": 1})
    first = await asyncio.wait_for(queue.get(), timeout=1.0)
    await hub.publish({"n": 2})
    second = await asyncio.wait_for(queue.get(), timeout=1.0)

    assert [e["n"] for e in first["events"]] == [1]
    assert [e["n"] for e in second["events"]] == [2]
    await hub.close()


async def test_every_subscriber_gets_the_frame() -> None:
    hub = EventHub(coalesce_ms=5)
    a = hub.subscribe()
    b = hub.subscribe()
    assert hub.subscriber_count == 2

    await hub.publish({"x": 1})

    fa = await asyncio.wait_for(a.get(), timeout=1.0)
    fb = await asyncio.wait_for(b.get(), timeout=1.0)
    assert fa == fb
    await hub.close()


async def test_unsubscribe_stops_delivery() -> None:
    hub = EventHub(coalesce_ms=5)
    queue = hub.subscribe()
    hub.unsubscribe(queue)
    assert hub.subscriber_count == 0

    await hub.publish({"x": 1})
    await asyncio.sleep(0.03)

    assert queue.empty()
    await hub.close()
