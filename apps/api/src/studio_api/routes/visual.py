"""Visual diff evidence (D-4.6): latest before/after pair plus blob serving."""

from __future__ import annotations

import re

from fastapi import APIRouter, Response
from sqlalchemy import select
from studio_core.errors import NotFoundError
from studio_db.blobstore import BlobStore
from studio_db.models import Blob, VisualDiff

from studio_api.deps import SessionDep, SettingsDep
from studio_api.schemas import VisualDiffOut

router = APIRouter(tags=["visual"])

_DIGEST = re.compile(r"^[0-9a-f]{64}$")


def _blob_url(digest: str) -> str:
    return f"/api/v1/blobs/{digest}"


@router.get("/tickets/{ticket_id}/visual-diff", response_model=VisualDiffOut)
async def get_visual_diff(ticket_id: str, session: SessionDep) -> VisualDiffOut:
    """The newest captured before/after pair for this ticket, if any."""
    row = await session.scalar(
        select(VisualDiff)
        .where(VisualDiff.ticket_id == ticket_id)
        .order_by(VisualDiff.created_at.desc())
        .limit(1)
    )
    if row is None:
        raise NotFoundError(f"no visual diff for ticket {ticket_id}")
    return VisualDiffOut(
        id=row.id,
        ticket_id=row.ticket_id,
        before_url=_blob_url(row.before_blob),
        after_url=_blob_url(row.after_blob),
        diff_url=_blob_url(row.diff_blob) if row.diff_blob else None,
        pixel_delta_percent=float(row.pixel_delta_percent),
        changed_pixels=row.changed_pixels,
        total_pixels=row.total_pixels,
        width=row.width,
        height=row.height,
    )


@router.get("/blobs/{digest}")
async def get_blob(
    digest: str,
    session: SessionDep,
    cfg: SettingsDep,
) -> Response:
    """Serve one content-addressed blob, as text or image evidence."""
    if not _DIGEST.match(digest):
        raise NotFoundError("not a valid blob digest")
    blob = await session.get(Blob, digest)
    if blob is None:
        raise NotFoundError(f"no blob {digest}")
    try:
        data = BlobStore(cfg.blob_dir).read_bytes(digest)
    except (OSError, ValueError) as exc:
        raise NotFoundError(f"blob {digest} is missing from disk") from exc
    return Response(
        content=data,
        media_type=blob.media_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "public, max-age=31536000, immutable",
        },
    )
