"""Visual screenshot diff gate (D-4.6): clean capture, pixel delta and blob storage."""

from __future__ import annotations

import functools
import http.server
import io
import shutil
import threading
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy import select
from studio_db import Database, Repository, sqlite_memory
from studio_db.blobstore import BlobStore
from studio_db.models import Ticket, VisualDiff
from studio_evals.visual_diff import (
    NodePlaywrightScreenshotter,
    VisualDiffGate,
    compare_pngs,
)
from studio_orchestrator.tickets import TicketService

pytestmark = pytest.mark.unit


def _png(color: tuple[int, int, int], *, box: tuple[int, int, int, int] | None = None) -> bytes:
    img = Image.new("RGB", (100, 100), color)
    if box is not None:
        for x in range(box[0], box[2]):
            for y in range(box[1], box[3]):
                img.putpixel((x, y), (255, 0, 0))
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    return buffer.getvalue()


def test_compare_pngs_counts_changed_pixels() -> None:
    before = _png((255, 255, 255))
    after = _png((255, 255, 255), box=(10, 10, 20, 20))
    delta = compare_pngs(before, after)
    assert delta.changed_pixels == 100
    assert delta.total_pixels == 10_000
    assert delta.pixel_delta_percent == 1.0
    assert delta.width == 100 and delta.height == 100
    assert delta.diff_png.startswith(b"\x89PNG")


def test_identical_pngs_have_zero_delta() -> None:
    data = _png((20, 30, 40))
    delta = compare_pngs(data, data)
    assert delta.changed_pixels == 0
    assert delta.pixel_delta_percent == 0.0


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _playwright_available() -> bool:
    return (
        shutil.which("node") is not None
        and (_repo_root() / "apps" / "web" / "node_modules" / "@playwright" / "test").exists()
    )


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        return


@pytest.fixture()
async def database() -> AsyncIterator[Database]:
    db = await sqlite_memory()
    yield db
    await db.close()


@pytest.fixture()
async def ticket(database: Database) -> Ticket:
    async with database.session() as session:
        repo = Repository(name="demo", local_path="/tmp/demo", default_branch="main")
        session.add(repo)
        await session.flush()
        row = await TicketService(session).create(
            repo_id=repo.id, title="Style the submit button", body="Make the CTA visible."
        )
        await session.commit()
        return row


@pytest.mark.skipif(
    not _playwright_available(),
    reason="node Playwright workspace is not installed",
)
async def test_one_button_css_break_is_visible_in_before_after_capture(
    database: Database, ticket: Ticket, tmp_path: Path
) -> None:
    site = tmp_path / "site"
    site.mkdir()
    page_html = (
        "<!doctype html><html><head><link rel='stylesheet' href='{css}'></head>"
        "<body><h1>Checkout</h1><button id='cta'>Submit</button></body></html>"
    )
    (site / "before.html").write_text(page_html.format(css="before.css"), encoding="utf-8")
    (site / "after.html").write_text(page_html.format(css="after.css"), encoding="utf-8")
    (site / "before.css").write_text(
        "body { background: #ffffff; font-family: sans-serif; }"
        "#cta { background: #13a463; color: #ffffff; padding: 12px 24px; border: 0; }",
        encoding="utf-8",
    )
    (site / "after.css").write_text(
        "body { background: #ffffff; font-family: sans-serif; }#cta { display: none; }",
        encoding="utf-8",
    )
    handler = functools.partial(_QuietHandler, directory=str(site))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_port}"
        blobs = BlobStore(tmp_path / "blobs")
        async with database.session() as session:
            row = await session.get(Ticket, ticket.id)
            assert row is not None
            gate = VisualDiffGate(
                session,
                blobs=blobs,
                screenshotter=NodePlaywrightScreenshotter(),
                viewport=(480, 240),
            )
            result = await gate.capture(
                row,
                before_url=f"{base}/before.html",
                after_url=f"{base}/after.html",
            )
            await session.commit()

        assert result.pixel_delta_percent > 0.5
        assert result.width == 480 and result.height == 240
        assert result.before_blob != result.after_blob
        assert result.before_blob != result.diff_blob

        async with database.session() as session:
            persisted = (await session.scalars(select(VisualDiff))).one()
            assert persisted.ticket_id == ticket.id
            assert float(persisted.pixel_delta_percent) == pytest.approx(result.pixel_delta_percent)
        assert blobs.read_bytes(result.before_blob).startswith(b"\x89PNG")
        assert blobs.read_bytes(result.after_blob).startswith(b"\x89PNG")
        assert blobs.read_bytes(result.diff_blob).startswith(b"\x89PNG")
    finally:
        server.shutdown()
        server.server_close()
