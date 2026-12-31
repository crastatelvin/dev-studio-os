"""Prometheus scrape endpoint (D-4.7): metrics backing the alert rules."""

from __future__ import annotations

from fastapi import APIRouter, Response
from sqlalchemy import func, select
from studio_core.enums import AuditEvent, TicketState
from studio_core.metrics import egress_dropped_total
from studio_db.models import AuditLog, Ticket
from studio_integrity.audit import verify_chain_of_record

from studio_api.deps import SessionDep, SettingsDep

router = APIRouter(tags=["observability"])


def _label(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


@router.get("/observability/metrics")
async def prometheus_metrics(session: SessionDep, cfg: SettingsDep) -> Response:
    """Render the small metric set the alert rules reference, in Prometheus text form."""
    chain = await verify_chain_of_record(
        session,
        secret=cfg.audit_chain_key_bytes(),
        anchor_dir=cfg.anchor_path(),
    )
    tamper_rows = await session.scalar(
        select(func.count())
        .select_from(AuditLog)
        .where(AuditLog.event == AuditEvent.TAMPER_DETECTED.value)
    )
    tamper_tickets = await session.scalar(
        select(func.count())
        .select_from(Ticket)
        .where(Ticket.status == TicketState.BLOCKED_TAMPER.value)
    )
    tamper_total = max(int(tamper_rows or 0), int(tamper_tickets or 0))

    lines: list[str] = [
        "# HELP studio_tamper_attempts_total Detected sealed-test tamper attempts",
        "# TYPE studio_tamper_attempts_total counter",
        f"studio_tamper_attempts_total {tamper_total}",
        "# HELP studio_audit_chain_valid Whether the audit ledger verifies (1 valid, 0 invalid)",
        "# TYPE studio_audit_chain_valid gauge",
        f"studio_audit_chain_valid {1 if chain.ok else 0}",
        "# HELP studio_egress_dropped_total Sandbox egress attempts dropped",
        "# TYPE studio_egress_dropped_total counter",
        f"studio_egress_dropped_total {egress_dropped_total()}",
        "# HELP studio_budget_utilization_ratio Ticket budget used as a ratio of its cap",
        "# TYPE studio_budget_utilization_ratio gauge",
    ]
    rows = await session.scalars(select(Ticket).order_by(Ticket.created_at))
    status_counts: dict[str, int] = {}
    for ticket in rows:
        status_counts[ticket.status] = status_counts.get(ticket.status, 0) + 1
        limit = float(ticket.max_cost_usd or 0)
        ratio = float(ticket.cost_spent_usd or 0) / limit if limit > 0 else 0.0
        lines.append(
            f'studio_budget_utilization_ratio{{ticket_id="{_label(ticket.id)}"}} {ratio:.6f}'
        )
    lines += [
        "# HELP studio_tickets_total Tickets by current status",
        "# TYPE studio_tickets_total gauge",
    ]
    for status, count in sorted(status_counts.items()):
        lines.append(f'studio_tickets_total{{status="{_label(status)}"}} {count}')
    return Response(
        content="\n".join(lines) + "\n",
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )
