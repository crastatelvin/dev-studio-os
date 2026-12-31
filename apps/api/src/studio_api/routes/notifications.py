"""Derived notifications with durable read state in the audit ledger."""

from __future__ import annotations

import datetime as dt

from fastapi import APIRouter
from sqlalchemy import select
from studio_core.errors import NotFoundError
from studio_db.models import AuditLog, Escalation, QueueJob, Ticket
from studio_integrity.audit import Ledger, verify_chain_of_record

from studio_api.deps import HumanDep, SessionDep, SettingsDep
from studio_api.schemas import NotificationListOut, NotificationOut, NotificationReadOut

router = APIRouter(prefix="/notifications", tags=["notifications"])

_QUEUE_STALL_SECONDS = 300
_TERMINAL = {"MERGED", "REJECTED", "REVERTED"}


def _aware(value: dt.datetime) -> dt.datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=dt.UTC)


async def _read_ids(session: SessionDep) -> set[str]:
    rows = await session.scalars(
        select(AuditLog).where(AuditLog.event.in_(["notification.read", "notification.read_all"]))
    )
    read: set[str] = set()
    for row in rows:
        ids = row.payload.get("ids") if isinstance(row.payload, dict) else None
        if isinstance(ids, list):
            read.update(str(item) for item in ids)
    return read


async def _derive(session: SessionDep, cfg: SettingsDep) -> list[NotificationOut]:
    now = dt.datetime.now(dt.UTC)
    items: list[NotificationOut] = []

    escalations = await session.scalars(
        select(Escalation).where(Escalation.status == "open").order_by(Escalation.created_at.desc())
    )
    for escalation in escalations:
        severity = (
            "critical"
            if escalation.kind == "TAMPER"
            else "high"
            if escalation.kind in {"BLOCKER", "BUDGET"}
            else "medium"
        )
        items.append(
            NotificationOut(
                id=f"escalation:{escalation.id}",
                category="needs_you",
                severity=severity,
                title=f"{escalation.kind.replace('_', ' ').title()} question needs an answer",
                body=escalation.question[:240],
                ticket_id=escalation.ticket_id,
                escalation_id=escalation.id,
                href=f"/inbox?id={escalation.id}",
                created_at=escalation.created_at,
            )
        )

    tickets = list((await session.scalars(select(Ticket))).all())
    for ticket in tickets:
        if ticket.status == "BLOCKED_TAMPER":
            items.append(
                NotificationOut(
                    id=f"tamper:{ticket.id}",
                    category="needs_you",
                    severity="critical",
                    title=f"Tamper blocked: {ticket.title}",
                    body="The studio stopped this ticket because its evidence seal did not verify.",
                    ticket_id=ticket.id,
                    href=f"/t/{ticket.id}?tab=audit",
                    created_at=ticket.updated_at,
                )
            )
        elif ticket.status == "HUMAN_REVIEW":
            items.append(
                NotificationOut(
                    id=f"review:{ticket.id}",
                    category="needs_you",
                    severity="high" if ticket.risk_tier in {"high", "critical"} else "medium",
                    title=f"Review waiting: {ticket.title}",
                    body="The packet is ready for a human decision.",
                    ticket_id=ticket.id,
                    href=f"/t/{ticket.id}",
                    created_at=ticket.updated_at,
                )
            )
        if ticket.status not in _TERMINAL and ticket.max_cost_usd and ticket.max_cost_usd > 0:
            ratio = float(ticket.cost_spent_usd) / float(ticket.max_cost_usd)
            if ratio >= 0.8:
                items.append(
                    NotificationOut(
                        id=f"budget:{ticket.id}",
                        category="studio_activity",
                        severity="high" if ratio >= 0.95 else "medium",
                        title=f"Budget threshold reached: {ticket.title}",
                        body=(
                            f"${float(ticket.cost_spent_usd):.4f} of "
                            f"${float(ticket.max_cost_usd):.2f} used."
                        ),
                        ticket_id=ticket.id,
                        href=f"/t/{ticket.id}",
                        created_at=ticket.updated_at,
                    )
                )

    jobs = list(
        (
            await session.scalars(
                select(QueueJob).where(QueueJob.status.in_(["pending", "running"]))
            )
        ).all()
    )
    for job in jobs:
        stalled = False
        body = ""
        if job.status == "pending" and job.available_at is not None:
            age = max(0.0, (now - _aware(job.available_at)).total_seconds())
            if age > _QUEUE_STALL_SECONDS:
                stalled = True
                body = f"The job has been pending for {int(age)} seconds."
        if job.status == "running" and (job.lease_expires_at is None or job.lease_expires_at < now):
            stalled = True
            body = "The worker lease expired without a completion."
        if stalled:
            items.append(
                NotificationOut(
                    id=f"queue:{job.id}",
                    category="system",
                    severity="high",
                    title="Queue job stalled",
                    body=body,
                    ticket_id=job.ticket_id,
                    href=f"/t/{job.ticket_id}",
                    created_at=job.created_at,
                )
            )

    chain = await verify_chain_of_record(
        session,
        secret=cfg.audit_chain_key_bytes(),
        anchor_dir=cfg.anchor_path(),
    )
    if not chain.ok:
        items.append(
            NotificationOut(
                id="chain",
                category="system",
                severity="critical",
                title="Audit chain requires attention",
                body=chain.detail,
                href="/metrics",
                created_at=now,
            )
        )

    items.sort(key=lambda item: item.created_at or now, reverse=True)
    return items


@router.get("", response_model=NotificationListOut)
async def list_notifications(session: SessionDep, cfg: SettingsDep) -> NotificationListOut:
    """Derived notifications with the session's durable read state."""
    read = await _read_ids(session)
    items = await _derive(session, cfg)
    for item in items:
        item.read = item.id in read
    return NotificationListOut(
        unread_count=sum(1 for item in items if not item.read),
        items=items,
    )


@router.post("/read-all", response_model=NotificationReadOut)
async def mark_all_read(
    session: SessionDep,
    cfg: SettingsDep,
    _human: HumanDep,
) -> NotificationReadOut:
    ids = [item.id for item in await _derive(session, cfg)]
    if ids:
        await Ledger(session).append("notification.read_all", "human", {"ids": ids})
    return NotificationReadOut(read=True, unread_count=0)


@router.post("/{notification_id}/read", response_model=NotificationReadOut)
async def mark_read(
    notification_id: str,
    session: SessionDep,
    cfg: SettingsDep,
    _human: HumanDep,
) -> NotificationReadOut:
    ids = {item.id for item in await _derive(session, cfg)}
    if notification_id not in ids:
        raise NotFoundError(f"no notification {notification_id}")
    await Ledger(session).append("notification.read", "human", {"ids": [notification_id]})
    read = await _read_ids(session)
    items = await _derive(session, cfg)
    return NotificationReadOut(
        read=True,
        unread_count=sum(1 for item in items if item.id not in read and item.id != notification_id),
    )
