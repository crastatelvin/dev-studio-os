"""Contract: visual diff evidence and blob serving (D-4.6)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from studio_api.app import create_app
from studio_core.config import Settings, load_settings
from studio_db import Database, Repository, sqlite_memory
from studio_db.blobstore import BlobStore
from studio_db.models import Ticket, VisualDiff
from studio_orchestrator.tickets import TicketService

pytestmark = pytest.mark.contract

PNG = b"\x89PNG\r\n\x1a\n" + b"fake-image-bytes"


@pytest.fixture()
async def settings(tmp_path: Path) -> Settings:
    return load_settings().model_copy(
        update={"audit_chain_key": "test-anchor-key", "blob_dir": str(tmp_path / "blobs")}
    )


@pytest.fixture()
async def database() -> AsyncIterator[Database]:
    db = await sqlite_memory()
    yield db
    await db.close()


@pytest.fixture()
async def client(settings: Settings, database: Database) -> AsyncIterator[AsyncClient]:
    app = create_app(settings=settings, database=database)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://studio") as http:
        yield http


@pytest.fixture()
async def ticket(database: Database) -> Ticket:
    async with database.session() as session:
        repo = Repository(name="demo", local_path="/tmp/demo", default_branch="main")
        session.add(repo)
        await session.flush()
        row = await TicketService(session).create(
            repo_id=repo.id, title="Button styling", body="Fix CTA."
        )
        await session.commit()
        return row


async def test_visual_diff_returns_blob_urls_and_serves_images(
    client: AsyncClient, database: Database, ticket: Ticket, settings: Settings
) -> None:
    blobs = BlobStore(settings.blob_dir)
    async with database.session() as session:
        before = await blobs.put_binary(session, PNG + b"before", media_type="image/png")
        after = await blobs.put_binary(session, PNG + b"after", media_type="image/png")
        diff = await blobs.put_binary(session, PNG + b"diff", media_type="image/png")
        session.add(
            VisualDiff(
                ticket_id=ticket.id,
                before_blob=before,
                after_blob=after,
                diff_blob=diff,
                pixel_delta_percent=4.25,
                changed_pixels=612,
                total_pixels=14400,
                width=1280,
                height=800,
            )
        )
        await session.commit()

    response = await client.get(f"/api/v1/tickets/{ticket.id}/visual-diff")
    assert response.status_code == 200
    body = response.json()
    assert body["pixel_delta_percent"] == 4.25
    assert body["changed_pixels"] == 612
    assert body["before_url"].endswith(before)
    assert body["after_url"].endswith(after)
    assert body["diff_url"].endswith(diff)

    image = await client.get(body["before_url"])
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"
    assert image.content == PNG + b"before"
    assert image.headers["x-content-type-options"] == "nosniff"


async def test_missing_visual_diff_and_invalid_blob_return_404(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/tickets/nope/visual-diff")).status_code == 404
    assert (await client.get("/api/v1/blobs/not-a-digest")).status_code == 404
    assert (await client.get(f"/api/v1/blobs/{'0' * 64}")).status_code == 404
