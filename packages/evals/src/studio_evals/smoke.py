"""Opt-in real-model smoke run (D-4.8), hard-capped at $2.00.

Three tickets against the fixture repo: one bugfix, one small feature and one
deliberately ambiguous request. The runner enforces a total budget ceiling before each
ticket and records the real cost, final state and pipeline outcome into a Markdown
baseline. It refuses to run unless ``STUDIO_LIVE=1`` so CI never spends money by
accident.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import os
import shutil
import subprocess
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from studio_core.config import Settings
from studio_core.errors import StudioError
from studio_db import Database, Repository
from studio_db.blobstore import BlobStore
from studio_db.models import Ticket
from studio_orchestrator.pipeline import Pipeline
from studio_orchestrator.tickets import TicketService

SMOKE_BUDGET_CAP_USD = 2.00
MAX_PER_TICKET_USD = 1.00


class SmokeError(StudioError):
    code = "studio.smoke"


class SmokeDisabledError(SmokeError):
    code = "studio.smoke.disabled"


@dataclass(frozen=True, slots=True)
class SmokeTicket:
    kind: str
    title: str
    body: str


SMOKE_TICKETS: tuple[SmokeTicket, ...] = (
    SmokeTicket(
        kind="bugfix",
        title="Fix page_count dropping a partial last page",
        body=(
            "page_count(26, 25) returns 1 but should return 2. Fix the rounding so a "
            "partially filled final page is counted, keeping the existing tests green."
        ),
    ),
    SmokeTicket(
        kind="small_feature",
        title="Add a paginate() helper to the pager module",
        body=(
            "Add paginate(rows, page, page_size=25) returning the row slice for the "
            "requested 1-based page, raising ValueError for page < 1 or page_size <= 0."
        ),
    ),
    SmokeTicket(
        kind="ambiguous",
        title="Make the pager faster",
        body="The pagination code feels slow. Make it faster without changing the API.",
    ),
)


@dataclass(frozen=True, slots=True)
class SmokeTicketResult:
    kind: str
    title: str
    ticket_id: str
    final_state: str
    cost_usd: float
    stages: tuple[str, ...]
    quality: str
    error: str | None = None


@dataclass
class SmokeReport:
    started_at: dt.datetime
    budget_cap_usd: float
    total_cost_usd: float
    model_aliases: dict[str, str]
    tickets: list[SmokeTicketResult] = field(default_factory=list)

    def markdown(self) -> str:
        lines = [
            "# Dev Studio OS — Real-Model Baseline (`D-4.8`)",
            "",
            f"- **Measured:** {self.started_at.astimezone(dt.UTC).isoformat(timespec='seconds')}",
            f"- **Budget cap:** ${self.budget_cap_usd:.2f}",
            f"- **Measured spend:** ${self.total_cost_usd:.4f}",
            "- **Model aliases:** "
            + ", ".join(f"{role}=`{model}`" for role, model in self.model_aliases.items()),
            "",
            "| Ticket | Kind | Final state | Cost (USD) | Quality outcome | Error |",
            "| --- | --- | --- | ---: | --- | --- |",
        ]
        for result in self.tickets:
            error = (result.error or "").replace("|", "\\|").replace("\n", " ")[:200]
            lines.append(
                f"| {result.title} | {result.kind} | {result.final_state} | "
                f"${result.cost_usd:.4f} | {result.quality} | {error} |"
            )
        lines += [
            "",
            "## Review notes",
            "",
            "- Human review minutes per PR are recorded by the reviewer during the timed "
            "read of each `HUMAN_REVIEW` packet; the smoke runner records the packet and "
            "state automatically, not a person's reading time.",
            "- `BLOCKED_HUMAN` on the ambiguous ticket is the expected safe outcome: the "
            "Architect must escalate rather than guess.",
            "",
        ]
        return "\n".join(lines)


def require_live_opt_in() -> None:
    """The live run spends real money and is strictly opt-in."""
    if os.environ.get("STUDIO_LIVE") != "1":
        raise SmokeDisabledError(
            "real-model smoke run is opt-in; set STUDIO_LIVE=1 and configure provider keys"
        )


def validate_budget(budget_cap_usd: float) -> float:
    if budget_cap_usd <= 0 or budget_cap_usd > SMOKE_BUDGET_CAP_USD:
        raise SmokeError(
            f"smoke budget must be > 0 and <= ${SMOKE_BUDGET_CAP_USD:.2f}, "
            f"got ${budget_cap_usd:.2f}"
        )
    return budget_cap_usd


class _Provider(Protocol):
    async def complete(
        self, *, system: str, user: str, model: Any, max_usd: float | None = None
    ) -> Any: ...


def _prepare_worktree(source: Path, destination: Path) -> Path:
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(
        source,
        destination,
        ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache", "*.pyc"),
    )
    git = shutil.which("git")
    if git is None:
        raise SmokeError("git executable not found")
    subprocess.run(  # noqa: S603 - fixed git argv
        [git, "init", "-q", "-b", "main"], cwd=destination, check=True
    )
    subprocess.run(  # noqa: S603 - fixed git argv
        [git, "config", "user.email", "smoke@example.invalid"], cwd=destination, check=True
    )
    subprocess.run(  # noqa: S603 - fixed git argv
        [git, "config", "user.name", "Studio Smoke"], cwd=destination, check=True
    )
    subprocess.run([git, "add", "-A"], cwd=destination, check=True)  # noqa: S603
    subprocess.run(  # noqa: S603
        [git, "commit", "-q", "-m", "smoke baseline"], cwd=destination, check=True
    )
    return destination


def _quality(kind: str, final_state: str, has_packet: bool, error: str | None) -> str:
    if final_state == "HUMAN_REVIEW" and has_packet:
        return "PASS — reached HUMAN_REVIEW with a verified PRPacket"
    if final_state == "BLOCKED_HUMAN" and kind == "ambiguous":
        if not error:
            return "SAFE — parked for human decision (expected ambiguity escalation)"
        lowered = error.casefold()
        if "spec_ambiguity" in lowered or "architectescalated" in lowered:
            return "SAFE — parked for human decision (expected ambiguity escalation)"
    if error:
        return f"FAILED — {error[:200]}"
    if final_state == "BLOCKED_HUMAN":
        return "FAILED — blocked for human without reaching HUMAN_REVIEW"
    return f"INCOMPLETE — stopped at {final_state}"


async def run_smoke(
    database: Database,
    settings: Settings,
    *,
    repo_source: Path,
    work_area: Path,
    provider: _Provider,
    runner: Any,
    budget_cap_usd: float = SMOKE_BUDGET_CAP_USD,
) -> SmokeReport:
    """Run the three real tickets within the hard total budget cap."""
    validate_budget(budget_cap_usd)
    if not await asyncio.to_thread(os.path.exists, repo_source):
        raise SmokeError(f"smoke repository not found: {repo_source}")
    await asyncio.to_thread(os.makedirs, work_area, exist_ok=True)
    blobs = BlobStore(settings.blob_dir)

    async with database.session() as session:
        repo = Repository(
            name=f"smoke-{uuid.uuid4().hex[:8]}",
            local_path=await asyncio.to_thread(os.path.abspath, repo_source),
            default_branch="main",
        )
        session.add(repo)
        await session.flush()
        repo_id = repo.id

    results: list[SmokeTicketResult] = []
    spent = 0.0
    for spec in SMOKE_TICKETS:
        remaining = round(budget_cap_usd - spent, 4)
        if remaining <= 0:
            results.append(
                SmokeTicketResult(
                    kind=spec.kind,
                    title=spec.title,
                    ticket_id="",
                    final_state="SKIPPED",
                    cost_usd=0.0,
                    stages=(),
                    quality="SKIPPED — total budget cap reached",
                )
            )
            continue
        ticket_cap = min(MAX_PER_TICKET_USD, remaining)
        worktree = await asyncio.to_thread(
            _prepare_worktree,
            repo_source,
            work_area / f"wt-{spec.kind}-{uuid.uuid4().hex[:6]}",
        )
        error: str | None = None
        final_state = "ERROR"
        stages: tuple[str, ...] = ()
        has_packet = False
        ticket_id = ""
        cost = 0.0
        async with database.session() as session:
            ticket = await TicketService(session).create(
                repo_id=repo_id,
                title=spec.title,
                body=spec.body,
                max_cost_usd=ticket_cap,
                external_id=f"smoke:{spec.kind}",
            )
            ticket_id = ticket.id
            pipeline = Pipeline(
                session,
                settings=settings,
                provider=provider,
                blobs=blobs,
                worktree=worktree,
                runner=runner,
                auto_approve=True,
            )
            try:
                outcome = await pipeline.run(ticket_id)
                final_state = outcome.state.value
                stages = tuple(outcome.stages)
                has_packet = outcome.packet is not None
            except StudioError as exc:
                error = str(exc)
            except Exception as exc:  # noqa: BLE001 - each ticket must not abort the run
                error = f"{type(exc).__name__}: {exc}"
            current = await session.get(Ticket, ticket_id)
            if current is not None:
                final_state = current.status if error else final_state
                cost = float(current.cost_spent_usd)
            await session.commit()
        spent = round(spent + cost, 6)
        results.append(
            SmokeTicketResult(
                kind=spec.kind,
                title=spec.title,
                ticket_id=ticket_id,
                final_state=final_state,
                cost_usd=round(cost, 6),
                stages=stages,
                quality=_quality(spec.kind, final_state, has_packet, error),
                error=error,
            )
        )

    aliases = {
        role: getattr(settings.models, role).model_id
        for role in ("architect", "builder", "qa", "reviewer", "scribe")
    }
    return SmokeReport(
        started_at=dt.datetime.now(dt.UTC),
        budget_cap_usd=budget_cap_usd,
        total_cost_usd=round(spent, 6),
        model_aliases=aliases,
        tickets=results,
    )


__all__ = [
    "MAX_PER_TICKET_USD",
    "SMOKE_BUDGET_CAP_USD",
    "SMOKE_TICKETS",
    "SmokeDisabledError",
    "SmokeError",
    "SmokeReport",
    "SmokeTicket",
    "SmokeTicketResult",
    "require_live_opt_in",
    "run_smoke",
    "validate_budget",
]
