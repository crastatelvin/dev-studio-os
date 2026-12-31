"""Graduated L0..L3 trust promotion (D-4.4).

A path glob earns more autonomy only from evidence: consecutive clean merged PRs,
with no reverts and no tamper events. The evaluator **suggests** promotion; it never
edits configuration or ticket lanes, because the human retains ownership of
autonomy changes (DS-01). ``L0`` is permanently locked out of promotion.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from studio_core.config import Settings
from studio_core.enums import AuditEvent, TicketState
from studio_core.globs import overlaps
from studio_db.models import AuditLog, PathLock, Ticket

_NEXT_LANE: dict[str, str] = {"L1": "L2", "L2": "L3"}


@dataclass(frozen=True, slots=True)
class GlobTrust:
    path_glob: str
    lane: str
    clean_merged_prs: int
    consecutive_clean_prs: int
    reverts: int
    tampers: int
    locked: bool
    suggested_lane: str | None
    required_clean_prs: int
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclass(frozen=True, slots=True)
class TrustReport:
    repo_id: str
    mode: str
    globs: tuple[GlobTrust, ...]

    @property
    def suggestions(self) -> tuple[GlobTrust, ...]:
        return tuple(g for g in self.globs if g.suggested_lane is not None)

    def to_json(self) -> dict[str, Any]:
        return {
            "repo_id": self.repo_id,
            "mode": self.mode,
            "globs": [g.to_dict() for g in self.globs],
            "suggestions": [g.to_dict() for g in self.suggestions],
        }


def _ts(value: dt.datetime | None) -> float:
    if value is None:
        return 0.0
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt.UTC)
    return value.timestamp()


class TrustPromoter:
    """Collects path-glob trust evidence and produces non-binding suggestions."""

    def __init__(self, session: AsyncSession, cfg: Settings) -> None:
        self.session = session
        self.cfg = cfg

    async def evaluate_repo(self, repo_id: str) -> TrustReport:
        tickets = {
            t.id: t
            for t in await self.session.scalars(select(Ticket).where(Ticket.repo_id == repo_id))
        }
        locks = list(
            await self.session.scalars(select(PathLock).where(PathLock.repo_id == repo_id))
        )
        tamper_rows = await self.session.scalars(
            select(AuditLog.ticket_id).where(AuditLog.event == AuditEvent.TAMPER_DETECTED.value)
        )
        tamper_event_tickets = {tid for tid in tamper_rows if tid is not None}

        globs: list[GlobTrust] = []
        for lane_key in sorted(self.cfg.lanes):
            rule = self.cfg.lanes[lane_key]
            for path_glob in rule.globs:
                linked = {lock.ticket_id for lock in locks if overlaps(lock.path_glob, path_glob)}
                linked_tickets = [tickets[tid] for tid in linked if tid in tickets]
                globs.append(
                    self._evaluate_glob(path_glob, lane_key, linked_tickets, tamper_event_tickets)
                )
        return TrustReport(repo_id=repo_id, mode=self.cfg.trust_promotion.mode, globs=tuple(globs))

    def _evaluate_glob(
        self,
        path_glob: str,
        lane: str,
        tickets: list[Ticket],
        tamper_event_tickets: set[str],
    ) -> GlobTrust:
        events: list[tuple[float, str]] = []
        clean_merged = 0
        reverts = 0
        tampers = 0
        for ticket in tickets:
            tampered = (
                ticket.status == TicketState.BLOCKED_TAMPER.value
                or ticket.id in tamper_event_tickets
            )
            if tampered:
                tampers += 1
                events.append((_ts(ticket.finished_at or ticket.created_at), "tamper"))
                continue
            if ticket.status == TicketState.REVERTED.value:
                reverts += 1
                events.append((_ts(ticket.finished_at or ticket.created_at), "revert"))
                continue
            if ticket.status == TicketState.MERGED.value:
                clean_merged += 1
                events.append((_ts(ticket.finished_at or ticket.created_at), "clean"))

        consecutive = 0
        for _, kind in sorted(events, key=lambda item: item[0]):
            consecutive = consecutive + 1 if kind == "clean" else 0

        config = self.cfg.trust_promotion
        locked = lane == "L0"
        target = _NEXT_LANE.get(lane)
        if locked:
            reason = "L0 paths are permanently locked"
            suggested = None
        elif target is None:
            reason = "already in the highest lane"
            suggested = None
        elif reverts > config.max_reverts:
            reason = f"{reverts} revert(s) exceed the allowed {config.max_reverts}"
            suggested = None
        elif tampers > config.max_tampers:
            reason = f"{tampers} tamper event(s) exceed the allowed {config.max_tampers}"
            suggested = None
        elif consecutive < config.min_clean_prs:
            reason = f"{consecutive}/{config.min_clean_prs} consecutive clean merged PRs"
            suggested = None
        else:
            reason = "threshold met — promotion suggested, never forced"
            suggested = target

        return GlobTrust(
            path_glob=path_glob,
            lane=lane,
            clean_merged_prs=clean_merged,
            consecutive_clean_prs=consecutive,
            reverts=reverts,
            tampers=tampers,
            locked=locked,
            suggested_lane=suggested,
            required_clean_prs=config.min_clean_prs,
            reason=reason,
        )


__all__ = ["GlobTrust", "TrustPromoter", "TrustReport"]
