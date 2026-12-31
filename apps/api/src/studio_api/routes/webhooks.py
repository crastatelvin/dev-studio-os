"""GitHub webhook ingress (D-4.2): HMAC-verified, idempotent, revert-aware.

A webhook is the only unauthenticated write path into the studio, so the signature is
checked against the raw request body before a single field is parsed. ``X-Hub-Signature-256``
is compared in constant time; a missing secret fails closed rather than accepting
unsigned deliveries.

Three events matter:

* ``issues`` labelled ``studio:ready`` becomes a ticket in ``INTAKE`` (idempotent per
  issue number so a redelivery cannot duplicate work).
* ``pull_request`` merged records a human merge decision and the review duration.
* a merged PR that looks like a revert (``Revert "..."`` title, revert-ish body/ref, or a
  hotfix label) queues an ``eval_cases`` candidate -- DS-10's regression fixture.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
from typing import Annotated, Any

from fastapi import APIRouter, Header, HTTPException, Request
from sqlalchemy import select
from studio_core.config import Settings
from studio_core.enums import AuditEvent, Role, TicketState
from studio_db.models import EvalCase, HumanDecision, Repository, Review, Ticket
from studio_integrity.audit import Ledger
from studio_orchestrator.tickets import TicketService

from studio_api.deps import SessionDep, SettingsDep

router = APIRouter(tags=["webhooks"])

_DIFFICULTY_BY_RISK: dict[str, str] = {
    "low": "EASY",
    "medium": "MEDIUM",
    "high": "HARD",
    "critical": "HARD",
}
_REVERT_LABELS: frozenset[str] = frozenset({"revert", "hotfix", "revert-needed"})


def verify_signature(secret: str | None, body: bytes, header: str | None) -> bool:
    """Constant-time check of ``X-Hub-Signature-256``. Fails closed without a secret."""
    if not secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    presented = header.removeprefix("sha256=").strip().lower()
    if len(presented) != len(expected) or any(ch not in "0123456789abcdef" for ch in presented):
        return False
    return hmac.compare_digest(expected, presented)


def _label_names(subject: dict[str, Any]) -> set[str]:
    raw = subject.get("labels")
    if not isinstance(raw, list):
        return set()
    names: set[str] = set()
    for label in raw:
        if isinstance(label, dict) and isinstance(label.get("name"), str):
            names.add(label["name"].strip().lower())
    return names


def _repo_full_name(payload: dict[str, Any]) -> str | None:
    repository = payload.get("repository")
    if not isinstance(repository, dict):
        return None
    name = repository.get("full_name")
    return name if isinstance(name, str) else None


async def _find_repository(session: SessionDep, full_name: str | None) -> Repository | None:
    if not full_name:
        return None
    return await session.scalar(select(Repository).where(Repository.github_full_name == full_name))


async def _ingest_issue(
    session: SessionDep, cfg: Settings, payload: dict[str, Any]
) -> dict[str, Any]:
    issue = payload.get("issue")
    if not isinstance(issue, dict):
        return {"status": "ignored", "reason": "no_issue"}
    ready_label = cfg.github.labels.get("ready", "studio:ready").strip().lower()
    if ready_label not in _label_names(issue):
        return {"status": "ignored", "reason": "label_not_ready"}

    repo = await _find_repository(session, _repo_full_name(payload))
    if repo is None:
        return {"status": "ignored", "reason": "repository_not_registered"}

    number = issue.get("number")
    external_id = f"github:{number}"
    existing = await session.scalar(
        select(Ticket).where(Ticket.repo_id == repo.id, Ticket.external_id == external_id)
    )
    if existing is not None:
        return {"status": "duplicate", "ticket_id": existing.id}

    title = str(issue.get("title") or f"Issue #{number}")[:500]
    body = str(issue.get("body") or "")
    appetite = cfg.appetite_defaults
    ticket = await TicketService(session).create(
        repo_id=repo.id,
        title=title,
        body=body,
        max_cost_usd=appetite.max_cost_usd,
        max_attempts=appetite.max_attempts,
        max_diff_lines=appetite.max_diff_lines,
        max_wall_minutes=appetite.max_wall_minutes,
        external_id=external_id,
    )
    return {"status": "ingested", "ticket_id": ticket.id}


def looks_like_revert(pr: dict[str, Any], labels: set[str]) -> bool:
    """Detect a revert from the PR itself or its labels (DS-10)."""
    title = str(pr.get("title") or "").lower()
    body = str(pr.get("body") or "").lower()
    head = pr.get("head")
    head_ref = str(head.get("ref") if isinstance(head, dict) else "").lower()
    if title.startswith("revert") or "revert" in title:
        return True
    if "this reverts commit" in body or "git revert" in body:
        return True
    if head_ref.startswith(("revert/", "revert-", "hotfix/")):
        return True
    return bool(labels & _REVERT_LABELS)


async def _match_ticket(session: SessionDep, pr: dict[str, Any]) -> Ticket | None:
    html_url = pr.get("html_url")
    if isinstance(html_url, str) and html_url:
        found = await session.scalar(select(Ticket).where(Ticket.pr_url == html_url))
        if found is not None:
            return found
    head = pr.get("head")
    head_ref = head.get("ref") if isinstance(head, dict) else None
    if isinstance(head_ref, str) and head_ref:
        return await session.scalar(select(Ticket).where(Ticket.branch_name == head_ref))
    return None


async def _queue_eval_case(
    session: SessionDep,
    ticket: Ticket | None,
    repo: Repository | None,
    pr: dict[str, Any],
    labels: set[str],
) -> EvalCase | None:
    if ticket is not None:
        repo_id = ticket.repo_id
    elif repo is not None:
        repo_id = repo.id
    else:
        return None

    base = pr.get("base")
    base_sha = base.get("sha") if isinstance(base, dict) else None
    if not isinstance(base_sha, str) or not base_sha:
        base_sha = (
            ticket.base_commit
            if ticket is not None and ticket.base_commit
            else str(pr.get("merge_commit_sha") or "")
        )
    if not base_sha:
        return None

    source_ticket_id = ticket.id if ticket is not None else None
    existing = await session.scalar(
        select(EvalCase).where(
            EvalCase.repo_id == repo_id,
            EvalCase.base_commit_sha == base_sha,
            EvalCase.source_ticket_id == source_ticket_id,
        )
    )
    if existing is not None:
        return existing

    sealed_patch = ""
    prompt_spec: dict[str, Any] = {
        "title": str(pr.get("title") or ""),
        "body": str(pr.get("body") or ""),
        "source": "revert",
        "revert_pr": str(pr.get("html_url") or ""),
        "labels": sorted(labels),
    }
    if ticket is not None:
        prompt_spec.update(
            {
                "ticket_id": ticket.id,
                "ticket_title": ticket.title,
                "ticket_body": ticket.body,
                "external_id": ticket.external_id,
                "spec_sha": ticket.spec_sha,
            }
        )
        if ticket.sealed_manifest:
            sealed_patch = json.dumps(ticket.sealed_manifest, sort_keys=True)
        elif ticket.seal_sha:
            sealed_patch = ticket.seal_sha

    difficulty = _DIFFICULTY_BY_RISK.get(ticket.risk_tier if ticket else "medium", "MEDIUM")
    case = EvalCase(
        repo_id=repo_id,
        source_ticket_id=source_ticket_id,
        base_commit_sha=base_sha,
        prompt_spec=prompt_spec,
        sealed_eval_patch=sealed_patch,
        difficulty=difficulty,
    )
    session.add(case)
    await session.flush()
    return case


async def _handle_pull_request(
    session: SessionDep, cfg: Settings, payload: dict[str, Any]
) -> dict[str, Any]:
    pr = payload.get("pull_request")
    if not isinstance(pr, dict):
        return {"status": "ignored", "reason": "no_pull_request"}
    if payload.get("action") != "closed" or not pr.get("merged"):
        return {"status": "ignored", "reason": "not_a_merge"}

    labels = _label_names(pr)
    revert = looks_like_revert(pr, labels)
    ticket = await _match_ticket(session, pr)
    repo = await _find_repository(session, _repo_full_name(payload))
    merged_by = pr.get("merged_by")
    actor = (
        str(merged_by.get("login"))
        if isinstance(merged_by, dict) and merged_by.get("login")
        else "github"
    )
    html_url = str(pr.get("html_url") or "")
    now = dt.datetime.now(dt.UTC)
    result: dict[str, Any] = {"status": "processed", "revert": revert}

    if ticket is not None:
        started = ticket.review_started_at
        if started is not None and started.tzinfo is None:
            started = started.replace(tzinfo=dt.UTC)
        review_seconds = max(0, int((now - started).total_seconds())) if started else None
        ticket.review_finished_at = now
        merged_commit = pr.get("merge_commit_sha")
        if not revert and isinstance(merged_commit, str) and merged_commit:
            ticket.merged_commit = merged_commit
        review = await session.scalar(
            select(Review)
            .where(Review.ticket_id == ticket.id)
            .order_by(Review.created_at.desc())
            .limit(1)
        )
        diff_sha = (review.diff_sha if review is not None else None) or ticket.seal_sha
        session.add(
            HumanDecision(
                ticket_id=ticket.id,
                decision="revert" if revert else "merge",
                actor=actor,
                note=str(pr.get("title") or "")[:2000],
                diff_sha=diff_sha,
                review_seconds=review_seconds,
                payload={
                    "pr_url": html_url,
                    "pr_number": pr.get("number"),
                    "merged_by": actor,
                    "human_review_minutes": (
                        round(review_seconds / 60, 2) if review_seconds is not None else None
                    ),
                    "revert": revert,
                },
            )
        )
        await Ledger(session).append(
            AuditEvent.REVERT.value if revert else AuditEvent.MERGE.value,
            actor=actor,
            payload={
                "pr_url": html_url,
                "pr_number": pr.get("number"),
                "revert": revert,
                "review_seconds": review_seconds,
            },
            ticket_id=ticket.id,
        )
        if revert and ticket.status == TicketState.MERGED.value:
            await TicketService(session).transition(
                ticket.id,
                TicketState.REVERTED,
                actor=Role.HUMAN.value,
                reason=f"github revert webhook: {html_url}",
            )
        elif not revert and ticket.status in {
            TicketState.HUMAN_REVIEW.value,
            TicketState.MERGING.value,
        }:
            service = TicketService(session)
            if ticket.status == TicketState.HUMAN_REVIEW.value:
                await service.transition(
                    ticket.id,
                    TicketState.MERGING,
                    actor=Role.HUMAN.value,
                    reason=f"github merge webhook: {html_url}",
                )
            await service.transition(
                ticket.id,
                TicketState.MERGED,
                actor=Role.SYSTEM.value,
                reason=f"github merge webhook: {html_url}",
            )
        result["ticket_id"] = ticket.id
        result["review_seconds"] = review_seconds

    if revert:
        case = await _queue_eval_case(session, ticket, repo, pr, labels)
        if case is not None:
            result["eval_case_id"] = case.id
    return result


@router.post("/webhooks/github")
async def github_webhook(
    request: Request,
    session: SessionDep,
    cfg: SettingsDep,
    x_hub_signature_256: Annotated[str | None, Header()] = None,
    x_github_event: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Receive one GitHub delivery after verifying its HMAC signature."""
    body = await request.body()
    if not verify_signature(cfg.github.webhook_secret, body, x_hub_signature_256):
        raise HTTPException(status_code=401, detail="invalid webhook signature")
    try:
        payload = json.loads(body or b"{}")
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="malformed JSON body") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="webhook body must be an object")

    event = (x_github_event or "").strip().lower()
    if event == "issues":
        return await _ingest_issue(session, cfg, payload)
    if event == "pull_request":
        return await _handle_pull_request(session, cfg, payload)
    return {"status": "ignored", "event": event}
