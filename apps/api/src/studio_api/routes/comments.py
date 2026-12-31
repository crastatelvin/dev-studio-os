"""Inline review comments, anchored to a ticket diff line."""

from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from studio_core.errors import NotFoundError
from studio_db.models import ReviewComment, Ticket
from studio_integrity.audit import Ledger

from studio_api.deps import SessionDep, WriteDep
from studio_api.schemas import ReviewCommentCreate, ReviewCommentOut

router = APIRouter(prefix="/tickets", tags=["comments"])


def _validate_path(raw: str) -> str:
    path = raw.strip()
    if (
        not path
        or path.startswith("/")
        or "\\" in path
        or "\x00" in path
        or any(part in {"", ".", ".."} for part in path.split("/"))
    ):
        raise HTTPException(status_code=422, detail="file_path must be a relative repository path")
    if len(path) > 500:
        raise HTTPException(status_code=422, detail="file_path is too long")
    return path


@router.get("/{ticket_id}/comments", response_model=list[ReviewCommentOut])
async def list_comments(ticket_id: str, session: SessionDep) -> list[ReviewComment]:
    if await session.get(Ticket, ticket_id) is None:
        raise NotFoundError(f"no ticket {ticket_id}")
    rows = await session.scalars(
        select(ReviewComment)
        .where(ReviewComment.ticket_id == ticket_id)
        .order_by(ReviewComment.created_at.asc(), ReviewComment.id.asc())
    )
    return list(rows)


@router.post("/{ticket_id}/comments", response_model=ReviewCommentOut, status_code=201)
async def create_comment(
    ticket_id: str,
    body: ReviewCommentCreate,
    session: SessionDep,
    _human: WriteDep,
) -> ReviewComment:
    if await session.get(Ticket, ticket_id) is None:
        raise NotFoundError(f"no ticket {ticket_id}")
    path = _validate_path(body.file_path)
    text = body.body.strip()
    if not text:
        raise HTTPException(status_code=422, detail="comment body cannot be empty")
    if body.parent_id is not None:
        parent = await session.get(ReviewComment, body.parent_id)
        if parent is None or parent.ticket_id != ticket_id:
            raise NotFoundError(f"no parent comment {body.parent_id} on this ticket")
    row = ReviewComment(
        ticket_id=ticket_id,
        file_path=path,
        line=body.line,
        side=body.side,
        body=text,
        author="human",
        parent_id=body.parent_id,
    )
    session.add(row)
    await session.flush()
    await Ledger(session).append(
        "comment.created",
        "human",
        {
            "comment_id": row.id,
            "file_path": row.file_path,
            "line": row.line,
            "side": row.side,
            "body_length": len(text),
        },
        ticket_id=ticket_id,
    )
    return row


@router.post("/{ticket_id}/comments/{comment_id}/resolve", response_model=ReviewCommentOut)
async def resolve_comment(
    ticket_id: str,
    comment_id: str,
    session: SessionDep,
    _human: WriteDep,
) -> ReviewComment:
    row = await session.scalar(
        select(ReviewComment).where(
            ReviewComment.id == comment_id, ReviewComment.ticket_id == ticket_id
        )
    )
    if row is None:
        raise NotFoundError(f"no comment {comment_id} on ticket {ticket_id}")
    if row.resolved_at is None:
        row.resolved_at = dt.datetime.now(dt.UTC)
        await Ledger(session).append(
            "comment.resolved",
            "human",
            {"comment_id": row.id, "file_path": row.file_path, "line": row.line},
            ticket_id=ticket_id,
        )
    return row
