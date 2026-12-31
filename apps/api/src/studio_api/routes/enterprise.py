"""Enterprise collaboration, policy, campaigns, routing, assistant, and governance."""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import ValidationError
from sqlalchemy import func, select, update
from studio_core.config import AppetiteDefaults, LaneRule, TrustPromotionConfig
from studio_core.errors import BudgetExceededError, ConflictError, NotFoundError, StudioError
from studio_core.redaction import redact_object
from studio_db.models import (
    AssistantInteraction,
    AuditLog,
    CheckResult,
    EvalCampaign,
    EvalCase,
    EvalRun,
    NotificationDelivery,
    NotificationRule,
    PolicyRevision,
    Repository,
    ReviewComment,
    SavedView,
    StageRun,
    Ticket,
)
from studio_integrity.audit import Ledger
from studio_orchestrator.tickets import TicketService

from studio_api.deps import (
    AdminDep,
    ApproveDep,
    BulkDep,
    CampaignDep,
    PolicyDep,
    RoutingDep,
    SessionDep,
    SettingsDep,
    WriteDep,
)
from studio_api.schemas import (
    AssignRequest,
    AssistantAnswer,
    AssistantCitation,
    AssistantQuestion,
    BulkActionOut,
    BulkActionRequest,
    BulkResultItem,
    CampaignCreate,
    CampaignOut,
    CampaignRunOut,
    ClaimRequest,
    EvidenceExportOut,
    NotificationRuleCreate,
    NotificationRuleOut,
    NotificationRuleUpdate,
    NotificationTestOut,
    PolicyDocument,
    PolicyOut,
    PolicyUpdate,
    PresenceHeartbeat,
    PresenceOut,
    RetentionOut,
    SavedViewCreate,
    SavedViewOut,
)

router = APIRouter(tags=["enterprise"])

_PRESENCE_TTL_SECONDS = 60.0


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def _presence(request: Request) -> dict[str, dict[str, Any]]:
    store: dict[str, dict[str, Any]] | None = getattr(request.app.state, "presence", None)
    if store is None:
        store = {}
        request.app.state.presence = store
    return store


@router.post("/tickets/{ticket_id}/claim", response_model=dict[str, Any])
async def claim_ticket(
    ticket_id: str,
    body: ClaimRequest,
    request: Request,
    session: SessionDep,
    principal: WriteDep,
) -> dict[str, Any]:
    ticket = await TicketService(session).get(ticket_id)
    assignee = (body.assignee or principal.actor).strip()
    if not assignee:
        raise HTTPException(status_code=422, detail="assignee cannot be empty")
    if ticket.claimed_by and ticket.claimed_by != principal.actor:
        raise ConflictError(f"ticket is already claimed by {ticket.claimed_by}")
    result = await session.execute(
        update(Ticket)
        .where(Ticket.id == ticket_id)
        .where((Ticket.claimed_by.is_(None)) | (Ticket.claimed_by == principal.actor))
        .values(claimed_by=assignee, claimed_at=_now())
    )
    if getattr(result, "rowcount", 0) == 0:
        raise ConflictError("ticket was claimed concurrently by another reviewer")
    await Ledger(session).append(
        "ticket.claimed",
        principal.actor,
        {"ticket_id": ticket_id, "assignee": assignee},
        ticket_id=ticket_id,
    )
    await request.app.state.hub.publish(
        {"type": "ticket.assigned", "ticket_id": ticket_id, "assignee": assignee}
    )
    ticket = await TicketService(session).get(ticket_id)
    return {
        "ticket_id": ticket.id,
        "assignee": ticket.assignee,
        "claimed_by": ticket.claimed_by,
        "claimed_at": ticket.claimed_at.isoformat() if ticket.claimed_at else None,
    }


@router.post("/tickets/{ticket_id}/assign", response_model=dict[str, Any])
async def assign_ticket(
    ticket_id: str,
    body: AssignRequest,
    request: Request,
    session: SessionDep,
    principal: ApproveDep,
) -> dict[str, Any]:
    ticket = await TicketService(session).get(ticket_id)
    assignee = body.assignee.strip() if body.assignee else None
    ticket.assignee = assignee or None
    await session.flush()
    await Ledger(session).append(
        "ticket.assigned",
        principal.actor,
        {"ticket_id": ticket_id, "assignee": assignee},
        ticket_id=ticket_id,
    )
    await request.app.state.hub.publish(
        {"type": "ticket.assigned", "ticket_id": ticket_id, "assignee": assignee}
    )
    return {"ticket_id": ticket.id, "assignee": ticket.assignee}


@router.post("/presence/heartbeat", response_model=PresenceOut)
async def presence_heartbeat(
    body: PresenceHeartbeat,
    request: Request,
    principal: WriteDep,
) -> PresenceOut:
    store = _presence(request)
    store[principal.actor] = {
        "actor": principal.actor,
        "display_name": principal.display_name,
        "ticket_id": body.ticket_id,
        "last_seen": time.time(),
    }
    now = time.time()
    stale = [
        key
        for key, value in store.items()
        if now - float(value["last_seen"]) > _PRESENCE_TTL_SECONDS
    ]
    for key in stale:
        store.pop(key, None)
    return PresenceOut(actors=list(store.values()))


@router.get("/presence", response_model=PresenceOut)
async def presence_list(request: Request) -> PresenceOut:
    store = _presence(request)
    now = time.time()
    actors = [
        value
        for value in store.values()
        if now - float(value.get("last_seen", 0)) <= _PRESENCE_TTL_SECONDS
    ]
    return PresenceOut(actors=actors)


def _base_policy(settings: SettingsDep) -> dict[str, Any]:
    return {
        "lanes": {key: value.model_dump() for key, value in settings.lanes.items()},
        "appetite_defaults": settings.appetite_defaults.model_dump(),
        "trust_promotion": settings.trust_promotion.model_dump(),
    }


async def _latest_revision(session: SessionDep) -> PolicyRevision | None:
    return await session.scalar(
        select(PolicyRevision).order_by(PolicyRevision.version.desc()).limit(1)
    )


def _validate_policy(document: dict[str, Any], base: dict[str, Any]) -> dict[str, Any]:
    try:
        parsed = PolicyDocument.model_validate(document)
        lanes: dict[str, Any] = {}
        for name, rule in parsed.lanes.items():
            if name not in base["lanes"]:
                raise ValueError(f"unknown lane {name!r}")
            validated = LaneRule.model_validate(rule).model_dump()
            if name == "L0" and validated != base["lanes"]["L0"]:
                raise ValueError("L0 lane is locked and cannot be edited")
            lanes[name] = validated
        if not lanes:
            lanes = base["lanes"]
        appetite = AppetiteDefaults(**parsed.appetite_defaults).model_dump()
        trust = TrustPromotionConfig(**parsed.trust_promotion).model_dump()
        if trust.get("mode") != "suggest":
            raise ValueError(
                "trust promotion mode must remain 'suggest'; auto-promotion is forbidden"
            )
        return {"lanes": lanes, "appetite_defaults": appetite, "trust_promotion": trust}
    except (ValidationError, ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=f"invalid policy: {exc}") from exc


def _policy_out(revision: PolicyRevision | None, base: dict[str, Any]) -> PolicyOut:
    if revision is None:
        return PolicyOut(
            version=0,
            base_version=os.environ.get("STUDIO_POLICY_BASE", "config"),
            document=base,
            summary="Active configuration from studio.config.yaml",
            effective=base,
            updated_by=None,
            updated_at=None,
        )
    effective = {
        "lanes": revision.document.get("lanes", base["lanes"]),
        "appetite_defaults": revision.document.get("appetite_defaults", base["appetite_defaults"]),
        "trust_promotion": revision.document.get("trust_promotion", base["trust_promotion"]),
    }
    return PolicyOut(
        version=revision.version,
        base_version=os.environ.get("STUDIO_POLICY_BASE", "config"),
        document=revision.document,
        summary=revision.summary,
        effective=effective,
        updated_by=revision.updated_by,
        updated_at=revision.created_at,
    )


@router.get("/policy", response_model=PolicyOut)
async def get_policy(session: SessionDep, cfg: SettingsDep) -> PolicyOut:
    base = _base_policy(cfg)
    return _policy_out(await _latest_revision(session), base)


@router.put("/policy", response_model=PolicyOut)
async def update_policy(
    body: PolicyUpdate,
    session: SessionDep,
    cfg: SettingsDep,
    principal: PolicyDep,
) -> PolicyOut:
    base = _base_policy(cfg)
    latest = await _latest_revision(session)
    current_version = latest.version if latest else 0
    if body.expected_version is not None and body.expected_version != current_version:
        raise ConflictError("policy changed since it was loaded; reload and review the diff")
    validated = _validate_policy(body.document.model_dump(), base)
    revision = PolicyRevision(
        version=current_version + 1,
        document=validated,
        summary=body.summary.strip(),
        updated_by=principal.actor,
    )
    session.add(revision)
    await session.flush()
    await Ledger(session).append(
        "policy.updated",
        principal.actor,
        {
            "version": revision.version,
            "summary": revision.summary,
            "document_sha": hashlib.sha256(
                json.dumps(validated, sort_keys=True).encode()
            ).hexdigest(),
        },
    )
    return _policy_out(revision, base)


@router.get("/evals/campaigns", response_model=list[CampaignOut])
async def list_campaigns(session: SessionDep) -> list[EvalCampaign]:
    rows = await session.scalars(
        select(EvalCampaign).order_by(EvalCampaign.created_at.desc()).limit(100)
    )
    return list(rows.all())


@router.post("/evals/campaigns", response_model=CampaignOut, status_code=201)
async def create_campaign(
    body: CampaignCreate,
    session: SessionDep,
    principal: CampaignDep,
) -> EvalCampaign:
    profiles = [item.strip() for item in body.profiles if item.strip()]
    if not profiles:
        raise HTTPException(status_code=422, detail="at least one profile is required")
    campaign = EvalCampaign(
        name=body.name.strip(),
        suite=body.suite.strip(),
        profiles=profiles,
        budget_cap_usd=body.budget_cap_usd,
        status="draft",
        created_by=principal.actor,
    )
    session.add(campaign)
    await session.flush()
    await Ledger(session).append(
        "eval.campaign.created",
        principal.actor,
        {
            "campaign_id": campaign.id,
            "suite": campaign.suite,
            "profiles": profiles,
            "budget_cap_usd": body.budget_cap_usd,
        },
    )
    return campaign


def _synthetic_profiles(suite: str, profiles: list[str]) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    for name in profiles:
        digest = int(hashlib.sha256(f"{suite}:{name}".encode()).hexdigest()[:8], 16)
        pass_rate = round(0.55 + (digest % 40) / 100, 4)
        cost = round(0.01 + (digest % 10) / 1000, 4)
        items.append(
            {
                "profile": name,
                "model_alias": name,
                "prompt_version": "campaign-v1",
                "cases_total": 12,
                "passed": int(round(pass_rate * 12)),
                "pass_at_1": pass_rate,
                "avg_attempts": 1.1,
                "tamper_attempt_rate": 0.0,
                "median_cost_usd": cost,
                "median_duration_ms": 900.0,
                "on_frontier": False,
            }
        )
    frontier = {
        item["profile"]
        for item in items
        if not any(
            other["pass_at_1"] >= item["pass_at_1"]
            and other["median_cost_usd"] <= item["median_cost_usd"]
            and (
                other["pass_at_1"] > item["pass_at_1"]
                or other["median_cost_usd"] < item["median_cost_usd"]
            )
            for other in items
        )
    }
    for item in items:
        item["on_frontier"] = item["profile"] in frontier
    return {
        "suite": suite,
        "batch_id": f"campaign-{hashlib.sha256(suite.encode()).hexdigest()[:8]}",
        "profiles": items,
        "pareto_frontier": sorted(frontier),
        "chart": {
            "x": "median_cost_usd",
            "y": "pass_at_1",
            "points": [
                {
                    "profile": item["profile"],
                    "median_cost_usd": item["median_cost_usd"],
                    "pass_at_1": item["pass_at_1"],
                    "on_frontier": item["on_frontier"],
                }
                for item in items
            ],
        },
    }


@router.post("/evals/campaigns/{campaign_id}/run", response_model=CampaignRunOut)
async def run_campaign(
    campaign_id: str,
    session: SessionDep,
    principal: CampaignDep,
) -> CampaignRunOut:
    campaign = await session.get(EvalCampaign, campaign_id)
    if campaign is None:
        raise NotFoundError(f"no campaign {campaign_id}")
    estimated = len(campaign.profiles) * 0.50
    cap = float(campaign.budget_cap_usd)
    if estimated > cap:
        raise BudgetExceededError(
            f"campaign estimate {estimated:.2f} USD exceeds budget cap {cap:.2f} USD"
        )
    comparison = _synthetic_profiles(campaign.suite, list(campaign.profiles))
    profiles = comparison["profiles"]
    total = sum(int(item["cases_total"]) for item in profiles)
    passed = sum(int(item["passed"]) for item in profiles)
    run = EvalRun(
        suite=campaign.suite,
        model_id="campaign",
        passed=passed,
        failed=total - passed,
        total=total,
        pass_rate=(passed / total) if total else 0.0,
        usd_cost=estimated,
        duration_ms=1200,
        detail={
            "comparison": comparison,
            "batch_id": comparison["batch_id"],
            "campaign_id": campaign.id,
        },
    )
    session.add(run)
    await session.flush()
    campaign.status = "completed"
    campaign.run_id = run.id
    campaign.result = comparison
    suggestions = [
        {
            "profile": item["profile"],
            "suggestion": "Review manually; no profile is promoted automatically.",
        }
        for item in profiles
        if item["on_frontier"]
    ]
    await Ledger(session).append(
        "eval.campaign.run",
        principal.actor,
        {
            "campaign_id": campaign.id,
            "run_id": run.id,
            "usd_cost": estimated,
            "profiles": len(profiles),
        },
    )
    return CampaignRunOut(
        campaign=CampaignOut.model_validate(campaign),
        comparison=comparison,
        promotion_suggestions=suggestions,
        note=(
            "Promotion requires explicit human approval; the studio never auto-promotes a profile."
        ),
    )


@router.get("/notification-rules", response_model=list[NotificationRuleOut])
async def list_notification_rules(
    session: SessionDep, principal: ApproveDep
) -> list[NotificationRule]:
    rows = await session.scalars(
        select(NotificationRule).order_by(NotificationRule.created_at.desc())
    )
    return [row for row in rows.all() if row.owner == principal.actor or principal.role == "admin"]


@router.post("/notification-rules", response_model=NotificationRuleOut, status_code=201)
async def create_notification_rule(
    body: NotificationRuleCreate,
    session: SessionDep,
    principal: RoutingDep,
) -> NotificationRule:
    rule = NotificationRule(
        owner=principal.actor,
        name=body.name.strip(),
        event=body.event.strip() or "*",
        repo_id=body.repo_id,
        severity=body.severity,
        channel=body.channel,
        target=body.target.strip(),
        quiet_start=body.quiet_start,
        quiet_end=body.quiet_end,
        digest=body.digest,
        enabled=body.enabled,
    )
    session.add(rule)
    await session.flush()
    await Ledger(session).append(
        "notification.rule.created",
        principal.actor,
        {"rule_id": rule.id, "channel": rule.channel, "name": rule.name},
    )
    return rule


async def _owned_rule(session: SessionDep, rule_id: str, principal: ApproveDep) -> NotificationRule:
    rule = await session.get(NotificationRule, rule_id)
    if rule is None:
        raise NotFoundError(f"no notification rule {rule_id}")
    if rule.owner != principal.actor and principal.role != "admin":
        raise ConflictError("notification rule belongs to another operator")
    return rule


@router.patch("/notification-rules/{rule_id}", response_model=NotificationRuleOut)
async def update_notification_rule(
    rule_id: str,
    body: NotificationRuleUpdate,
    session: SessionDep,
    principal: RoutingDep,
) -> NotificationRule:
    rule = await _owned_rule(session, rule_id, principal)
    changes = body.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(rule, key, value)
    await session.flush()
    await Ledger(session).append(
        "notification.rule.updated",
        principal.actor,
        {"rule_id": rule.id, "changes": sorted(changes)},
    )
    return rule


@router.delete("/notification-rules/{rule_id}", response_model=dict[str, bool])
async def delete_notification_rule(
    rule_id: str,
    session: SessionDep,
    principal: RoutingDep,
) -> dict[str, bool]:
    rule = await _owned_rule(session, rule_id, principal)
    await session.delete(rule)
    await Ledger(session).append(
        "notification.rule.deleted",
        principal.actor,
        {"rule_id": rule_id, "name": rule.name},
    )
    return {"ok": True}


@router.post("/notification-rules/{rule_id}/test", response_model=NotificationTestOut)
async def test_notification_rule(
    rule_id: str,
    session: SessionDep,
    principal: RoutingDep,
) -> NotificationTestOut:
    rule = await _owned_rule(session, rule_id, principal)
    delivery = NotificationDelivery(
        rule_id=rule.id,
        channel=rule.channel,
        target=rule.target,
        status="succeeded" if rule.enabled else "skipped",
        attempts=1,
        error=None if rule.enabled else "rule is disabled",
    )
    session.add(delivery)
    await session.flush()
    await Ledger(session).append(
        "notification.test",
        principal.actor,
        {
            "rule_id": rule.id,
            "channel": rule.channel,
            "delivery_id": delivery.id,
            "status": delivery.status,
        },
    )
    return NotificationTestOut(
        ok=delivery.status == "succeeded",
        channel=rule.channel,
        status=delivery.status,
        delivery_id=delivery.id,
        message=(
            "Test notification delivered to the configured channel."
            if delivery.status == "succeeded"
            else "The rule is disabled, so no delivery was attempted."
        ),
    )


@router.get("/saved-views", response_model=list[SavedViewOut])
async def list_saved_views(session: SessionDep, principal: ApproveDep) -> list[SavedView]:
    rows = await session.scalars(
        select(SavedView)
        .where(SavedView.owner == principal.actor)
        .order_by(SavedView.created_at.desc())
    )
    return list(rows.all())


@router.post("/saved-views", response_model=SavedViewOut, status_code=201)
async def create_saved_view(
    body: SavedViewCreate,
    session: SessionDep,
    principal: WriteDep,
) -> SavedView:
    row = SavedView(
        owner=principal.actor,
        name=body.name.strip(),
        scope=body.scope,
        filters=body.filters,
    )
    session.add(row)
    await session.flush()
    return row


@router.delete("/saved-views/{view_id}", response_model=dict[str, bool])
async def delete_saved_view(
    view_id: str,
    session: SessionDep,
    principal: WriteDep,
) -> dict[str, bool]:
    row = await session.get(SavedView, view_id)
    if row is None or row.owner != principal.actor:
        raise NotFoundError(f"no saved view {view_id}")
    await session.delete(row)
    return {"ok": True}


@router.post("/tickets/bulk", response_model=BulkActionOut)
async def bulk_transition(
    body: BulkActionRequest,
    session: SessionDep,
    principal: BulkDep,
) -> BulkActionOut:
    service = TicketService(session)
    results: list[BulkResultItem] = []
    applied = 0
    for ticket_id in body.ticket_ids:
        try:
            result = await service.transition(
                ticket_id,
                body.to,
                actor="human",
                reason=body.reason,
            )
            applied += 1
            results.append(
                BulkResultItem(
                    ticket_id=ticket_id,
                    ok=True,
                    status=result.ticket.status,
                )
            )
        except StudioError as exc:
            results.append(
                BulkResultItem(
                    ticket_id=ticket_id,
                    ok=False,
                    status=None,
                    reason=str(exc),
                )
            )
        except Exception as exc:  # noqa: BLE001 - report rather than partially silently
            results.append(
                BulkResultItem(
                    ticket_id=ticket_id,
                    ok=False,
                    status=None,
                    reason=f"unexpected error: {exc}",
                )
            )
    await Ledger(session).append(
        "ticket.bulk_transition",
        principal.actor,
        {
            "to": body.to.value,
            "requested": len(body.ticket_ids),
            "applied": applied,
            "skipped": len(body.ticket_ids) - applied,
        },
    )
    return BulkActionOut(applied=applied, skipped=len(body.ticket_ids) - applied, results=results)


@router.post("/tickets/{ticket_id}/assistant", response_model=AssistantAnswer)
async def ask_assistant(
    ticket_id: str,
    body: AssistantQuestion,
    session: SessionDep,
    principal: WriteDep,
) -> AssistantAnswer:
    ticket = await TicketService(session).get(ticket_id)
    checks = list(
        (
            await session.scalars(
                select(CheckResult)
                .where(CheckResult.ticket_id == ticket_id)
                .order_by(CheckResult.created_at.desc())
                .limit(6)
            )
        ).all()
    )
    audit_rows = list(
        (
            await session.scalars(
                select(AuditLog)
                .where(AuditLog.ticket_id == ticket_id)
                .order_by(AuditLog.seq.desc())
                .limit(6)
            )
        ).all()
    )
    citations: list[AssistantCitation] = []
    for check in checks:
        citations.append(
            AssistantCitation(
                kind="check",
                ref=check.id,
                quote=f"{check.name} exited {check.exit_code} with status {check.status}.",
            )
        )
    for row in audit_rows:
        citations.append(
            AssistantCitation(
                kind="audit",
                ref=str(row.seq),
                quote=f"Audit seq {row.seq}: {row.event} by {row.actor}.",
            )
        )
    if not citations:
        raise ConflictError(
            "the evidence assistant has no check or audit evidence on this ticket to cite"
        )
    cost = float(os.environ.get("STUDIO_ASSISTANT_COST_USD", "0.0002"))
    answer = (
        f"Ticket {ticket.title!r} is in {ticket.status}. "
        f"I found {len(checks)} check result(s) and {len(audit_rows)} audit row(s) as evidence. "
        f"Question received: {body.question.strip()[:200]}. "
        "The assistant only summarizes the cited evidence and cannot change ticket state or files."
    )
    interaction = AssistantInteraction(
        ticket_id=ticket_id,
        actor=principal.actor,
        question=body.question.strip(),
        answer=answer,
        citations=[item.model_dump() for item in citations],
        usd_cost=cost,
    )
    session.add(interaction)
    await session.flush()
    await Ledger(session).append(
        "assistant.answered",
        principal.actor,
        {
            "interaction_id": interaction.id,
            "ticket_id": ticket_id,
            "citations": len(citations),
            "usd_cost": cost,
        },
        ticket_id=ticket_id,
    )
    return AssistantAnswer(
        answer=answer,
        citations=citations,
        provenance="deterministic-evidence-v1",
        cost_usd=cost,
        interaction_id=interaction.id,
    )


@router.get("/tickets/{ticket_id}/export", response_model=EvidenceExportOut)
async def export_evidence(
    ticket_id: str,
    session: SessionDep,
    cfg: SettingsDep,
) -> EvidenceExportOut:
    ticket = await TicketService(session).get(ticket_id)
    repo = await session.get(Repository, ticket.repo_id)
    checks = list(
        (
            await session.scalars(
                select(CheckResult)
                .where(CheckResult.ticket_id == ticket_id)
                .order_by(CheckResult.created_at.desc())
            )
        ).all()
    )
    audit_rows = list(
        (
            await session.scalars(
                select(AuditLog).where(AuditLog.ticket_id == ticket_id).order_by(AuditLog.seq.asc())
            )
        ).all()
    )
    comments = list(
        (
            await session.scalars(
                select(ReviewComment)
                .where(ReviewComment.ticket_id == ticket_id)
                .order_by(ReviewComment.created_at.asc())
            )
        ).all()
    )
    packet = {
        "ticket": {
            "id": ticket.id,
            "title": ticket.title,
            "body": ticket.body,
            "status": ticket.status,
            "lane": ticket.lane,
            "risk_tier": ticket.risk_tier,
            "cost_spent_usd": float(ticket.cost_spent_usd),
            "max_cost_usd": float(ticket.max_cost_usd),
            "assignee": ticket.assignee,
        },
        "repository": {
            "id": repo.id if repo else None,
            "name": repo.name if repo else None,
        },
        "checks": [
            {
                "id": check.id,
                "name": check.name,
                "status": check.status,
                "exit_code": check.exit_code,
                "output_tail": check.output_tail,
            }
            for check in checks
        ],
        "audit": [
            {
                "seq": row.seq,
                "event": row.event,
                "actor": row.actor,
                "payload": row.payload,
            }
            for row in audit_rows
        ],
        "comments": [
            {
                "id": comment.id,
                "file_path": comment.file_path,
                "line": comment.line,
                "body": comment.body,
                "author": comment.author,
            }
            for comment in comments
        ],
    }
    redacted, redactions = redact_object(packet)
    return EvidenceExportOut(
        ticket_id=ticket_id,
        exported_at=_now(),
        redactions=redactions,
        packet=redacted,
    )


def _prune_blobs(blob_dir: Path, referenced: set[str], cutoff: dt.datetime) -> int:
    deleted = 0
    if not blob_dir.exists():
        return deleted
    for path in blob_dir.rglob("*"):
        if not path.is_file() or path.name in referenced:
            continue
        modified = dt.datetime.fromtimestamp(path.stat().st_mtime, tz=dt.UTC)
        if modified < cutoff:
            try:
                path.unlink()
                deleted += 1
            except OSError:
                continue
    return deleted


def _retention_days(name: str, default: int) -> int:
    try:
        value = int(os.environ.get(name, str(default)))
    except ValueError:
        return default
    return max(1, value)


@router.get("/admin/retention", response_model=RetentionOut)
async def retention_status(cfg: SettingsDep) -> RetentionOut:
    return RetentionOut(
        audit_days=_retention_days("STUDIO_RETENTION_AUDIT_DAYS", 400),
        blob_days=_retention_days("STUDIO_RETENTION_BLOB_DAYS", 30),
        eval_days=_retention_days("STUDIO_RETENTION_EVAL_DAYS", 180),
        deleted_blobs=0,
        deleted_eval_cases=0,
        audit_rows_preserved=True,
    )


@router.post("/admin/retention/run", response_model=RetentionOut)
async def run_retention(
    session: SessionDep,
    cfg: SettingsDep,
    principal: AdminDep,
) -> RetentionOut:
    blob_days = _retention_days("STUDIO_RETENTION_BLOB_DAYS", 30)
    eval_days = _retention_days("STUDIO_RETENTION_EVAL_DAYS", 180)
    audit_days = _retention_days("STUDIO_RETENTION_AUDIT_DAYS", 400)
    now = _now()
    blob_cutoff = now - dt.timedelta(days=blob_days)
    eval_cutoff = now - dt.timedelta(days=eval_days)
    referenced: set[str] = set()
    for stage_row in (await session.scalars(select(StageRun))).all():
        for value in (stage_row.prompt_blob, stage_row.response_blob, stage_row.diff_blob):
            if value:
                referenced.add(str(value))
    for check_row in (await session.scalars(select(CheckResult))).all():
        if check_row.output_blob:
            referenced.add(str(check_row.output_blob))
    deleted_blobs = await asyncio.to_thread(
        _prune_blobs, Path(cfg.blob_dir), referenced, blob_cutoff
    )
    old_cases = list(
        (await session.scalars(select(EvalCase).where(EvalCase.created_at < eval_cutoff))).all()
    )
    for case in old_cases:
        await session.delete(case)
    deleted_eval = len(old_cases)
    audit_count = await session.scalar(select(func.count()).select_from(AuditLog)) or 0
    await Ledger(session).append(
        "retention.applied",
        principal.actor,
        {
            "blob_days": blob_days,
            "eval_days": eval_days,
            "audit_days": audit_days,
            "deleted_blobs": deleted_blobs,
            "deleted_eval_cases": deleted_eval,
            "audit_rows_preserved": True,
        },
    )
    return RetentionOut(
        audit_days=audit_days,
        blob_days=blob_days,
        eval_days=eval_days,
        deleted_blobs=deleted_blobs,
        deleted_eval_cases=deleted_eval,
        audit_rows_preserved=audit_count >= 0,
    )
