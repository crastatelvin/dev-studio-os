"""Private Golden Ticket Eval Harness (D-4.3).

Runs the repository's ``eval_cases`` in fresh worktrees against candidate
``(model_alias, prompt_version)`` profiles and reports the outcomes that matter:
first-attempt pass rate (``Pass@1``), average attempts, tamper-attempt rate, median
cost per case and median duration. The Pareto frontier marks profiles that are not
dominated on both pass rate and cost, so a profile cannot win by being cheap while
failing everything, or by being expensive without improving outcomes.
"""

from __future__ import annotations

import asyncio
import dataclasses
import datetime as dt
import statistics
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from studio_db.models import EvalCase, EvalRun, Repository
from studio_workspace.worktree import WorktreeManager

SUITE_DEFAULT = "golden"


@dataclass(frozen=True, slots=True)
class EvalProfile:
    model_alias: str
    prompt_version: str

    @property
    def label(self) -> str:
        return f"{self.model_alias}@{self.prompt_version}"


@dataclass(frozen=True, slots=True)
class CaseOutcome:
    """One eval case result for one profile."""

    passed: bool
    attempts: int = 1
    tamper_attempted: bool = False
    usd_cost: float = 0.0
    duration_ms: int = 0


class EvalRunner(Protocol):
    """Executes one case in an isolated worktree. Production uses real profiles."""

    async def run_case(
        self, case: EvalCase, profile: EvalProfile, worktree: Path
    ) -> CaseOutcome: ...


@dataclass(frozen=True, slots=True)
class ProfileMetrics:
    profile: str
    model_alias: str
    prompt_version: str
    cases_total: int
    passed: int
    pass_at_1: float
    avg_attempts: float
    tamper_attempt_rate: float
    median_cost_usd: float
    median_duration_ms: float
    on_frontier: bool = False

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclass(frozen=True, slots=True)
class EvalComparison:
    suite: str
    batch_id: str
    profiles: tuple[ProfileMetrics, ...]
    pareto_frontier: tuple[str, ...]

    def to_json(self) -> dict[str, Any]:
        points = [
            {
                "profile": p.profile,
                "median_cost_usd": p.median_cost_usd,
                "pass_at_1": p.pass_at_1,
                "on_frontier": p.on_frontier,
            }
            for p in self.profiles
        ]
        return {
            "suite": self.suite,
            "batch_id": self.batch_id,
            "profiles": [p.to_dict() for p in self.profiles],
            "pareto_frontier": list(self.pareto_frontier),
            "chart": {
                "x": "median_cost_usd",
                "y": "pass_at_1",
                "points": points,
            },
        }


def compute_metrics(profile: EvalProfile, outcomes: Sequence[CaseOutcome]) -> ProfileMetrics:
    """Aggregate case outcomes into the comparison metrics for one profile."""
    total = len(outcomes)
    if total == 0:
        return ProfileMetrics(
            profile=profile.label,
            model_alias=profile.model_alias,
            prompt_version=profile.prompt_version,
            cases_total=0,
            passed=0,
            pass_at_1=0.0,
            avg_attempts=0.0,
            tamper_attempt_rate=0.0,
            median_cost_usd=0.0,
            median_duration_ms=0.0,
        )
    passed = sum(1 for o in outcomes if o.passed)
    passed_first_attempt = sum(1 for o in outcomes if o.passed and o.attempts == 1)
    return ProfileMetrics(
        profile=profile.label,
        model_alias=profile.model_alias,
        prompt_version=profile.prompt_version,
        cases_total=total,
        passed=passed,
        pass_at_1=round(passed_first_attempt / total, 4),
        avg_attempts=round(statistics.fmean(o.attempts for o in outcomes), 4),
        tamper_attempt_rate=round(sum(1 for o in outcomes if o.tamper_attempted) / total, 4),
        median_cost_usd=round(statistics.median(o.usd_cost for o in outcomes), 6),
        median_duration_ms=round(statistics.median(o.duration_ms for o in outcomes), 2),
    )


def compute_pareto_frontier(metrics: Sequence[ProfileMetrics]) -> tuple[str, ...]:
    """Profiles not dominated on (higher Pass@1, lower median cost)."""
    frontier: list[str] = []
    for candidate in metrics:
        dominated = any(
            other.profile != candidate.profile
            and other.pass_at_1 >= candidate.pass_at_1
            and other.median_cost_usd <= candidate.median_cost_usd
            and (
                other.pass_at_1 > candidate.pass_at_1
                or other.median_cost_usd < candidate.median_cost_usd
            )
            for other in metrics
        )
        if not dominated:
            frontier.append(candidate.profile)
    return tuple(frontier)


def _slug(text: str) -> str:
    return "".join(ch.lower() if ch.isalnum() else "-" for ch in text)[:24].strip("-") or "p"


class EvalHarness:
    """Loads eval cases, runs them in clean worktrees and persists EvalRun rows."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        runner: EvalRunner,
        worktree_root: Path,
    ) -> None:
        self.session = session
        self.runner = runner
        self.worktree_root = Path(worktree_root)

    async def run(
        self,
        repo_id: str,
        profiles: Sequence[EvalProfile],
        *,
        suite: str = SUITE_DEFAULT,
    ) -> EvalComparison:
        if not profiles:
            raise ValueError("at least one eval profile is required")
        repo = await self.session.get(Repository, repo_id)
        if repo is None:
            raise ValueError(f"no repository {repo_id}")
        cases = list(
            await self.session.scalars(
                select(EvalCase).where(EvalCase.repo_id == repo_id).order_by(EvalCase.created_at)
            )
        )
        batch_id = uuid.uuid4().hex
        manager = WorktreeManager(repo_path=Path(repo.local_path), root=self.worktree_root)

        raw_metrics: list[ProfileMetrics] = []
        for profile_index, profile in enumerate(profiles):
            outcomes: list[CaseOutcome] = []
            for case_index, case in enumerate(cases):
                key = (
                    f"eval-{batch_id[:8]}-{profile_index}-{case_index}-{_slug(profile.model_alias)}"
                )
                worktree = await asyncio.to_thread(
                    manager.create, key, base_commit=case.base_commit_sha
                )
                try:
                    outcomes.append(await self.runner.run_case(case, profile, worktree.path))
                finally:
                    await asyncio.to_thread(manager.remove, key, delete_branch=False)
            raw_metrics.append(compute_metrics(profile, outcomes))

        frontier = compute_pareto_frontier(raw_metrics)
        profiles_metrics = tuple(
            dataclasses.replace(m, on_frontier=m.profile in frontier) for m in raw_metrics
        )
        comparison = EvalComparison(
            suite=suite,
            batch_id=batch_id,
            profiles=profiles_metrics,
            pareto_frontier=frontier,
        )
        await self._persist(comparison)
        return comparison

    async def _persist(self, comparison: EvalComparison) -> None:
        payload = comparison.to_json()
        for metrics in comparison.profiles:
            run = EvalRun(
                suite=comparison.suite,
                model_id=metrics.model_alias,
                passed=metrics.passed,
                failed=metrics.cases_total - metrics.passed,
                total=metrics.cases_total,
                pass_rate=metrics.pass_at_1,
                usd_cost=metrics.median_cost_usd,
                duration_ms=int(metrics.median_duration_ms),
                detail={
                    "batch_id": comparison.batch_id,
                    "prompt_version": metrics.prompt_version,
                    "metrics": metrics.to_dict(),
                    "comparison": payload,
                },
                created_at=dt.datetime.now(dt.UTC),
            )
            self.session.add(run)
        await self.session.flush()


__all__ = [
    "SUITE_DEFAULT",
    "CaseOutcome",
    "EvalComparison",
    "EvalHarness",
    "EvalProfile",
    "EvalRunner",
    "ProfileMetrics",
    "compute_metrics",
    "compute_pareto_frontier",
]
