"""Model Router & Maker != Checker Enforcer (D-1.11)."""

from __future__ import annotations

import dataclasses
from typing import Any

from studio_core.config import ModelSpec, Settings
from studio_core.errors import ConfigError, StudioError


class InvariantViolationError(StudioError):
    code = "studio.routing.invariant"


class BudgetWarning(StudioError):
    code = "studio.routing.budget_warning"


@dataclasses.dataclass
class TokenEstimate:
    input_tokens: int
    output_tokens: int
    usd_cost: float


@dataclasses.dataclass
class RouterState:
    total_usd: float = 0.0
    per_role_usd: dict = dataclasses.field(default_factory=dict)
    per_ticket_usd: dict = dataclasses.field(default_factory=dict)
    budget_cap: float = 2.50
    soft_warning_pct: float = 0.75

    def record(self, role, ticket_id, usd):
        self.total_usd += usd
        self.per_role_usd[role] = self.per_role_usd.get(role, 0.0) + usd
        if ticket_id:
            self.per_ticket_usd[ticket_id] = self.per_ticket_usd.get(ticket_id, 0.0) + usd

    def budget_status(self):
        if self.budget_cap <= 0:
            return "OK"
        pct = self.total_usd / self.budget_cap
        if pct >= 1.0:
            return "HARD"
        if pct >= self.soft_warning_pct:
            return "SOFT"
        return "OK"

    def check_budget(self):
        if self.total_usd >= self.budget_cap:
            raise StudioError(
                f"Budget exceeded: ${self.total_usd:.4f} >= ${self.budget_cap:.4f}",
            )


class ModelRouter:
    def __init__(self, settings, *, provider=None):
        self.settings = settings
        self.provider = provider
        self.state = RouterState(budget_cap=settings.appetite.max_cost_usd)
        self._check_invariant()

    def _check_invariant(self):
        builder_family = self.settings.models.family("builder")
        reviewer_family = self.settings.models.family("reviewer")
        if builder_family == reviewer_family:
            raise InvariantViolationError(
                f"Maker != Checker violated: builder and reviewer share family '{builder_family}'",
            )

    def enforce_maker_checker(self):
        self._check_invariant()

    def estimate_tokens(self, text, chars_per_token=4.0):
        return max(1, int(len(text) / chars_per_token))

    def preflight_estimate(self, role, system, user, max_output_tokens=8000):
        model = getattr(self.settings.models, role)
        input_tokens = self.estimate_tokens(system + user)
        output_tokens = max_output_tokens
        usd = model.cost_for(input_tokens, output_tokens)
        return TokenEstimate(input_tokens=input_tokens, output_tokens=output_tokens, usd_cost=usd)

    async def complete(self, role, system, user, *, ticket_id=None, max_usd=None):
        self.enforce_maker_checker()
        model = getattr(self.settings.models, role)
        if self.provider is None:
            raise ConfigError("No provider configured")
        if self.state.budget_status() == "HARD":
            raise StudioError("Budget hard cap reached")
        result = await self.provider.complete(
            system=system, user=user, model=model, max_usd=max_usd,
        )
        self.state.record(role, ticket_id, result.usd_cost)
        return result

    def check_budget(self):
        self.state.check_budget()

    def budget_status(self):
        return self.state.budget_status()


class MockLLMProvider:
    def __init__(self, responses=None):
        self.responses = responses or {}
        self.call_count = 0

    async def complete(self, *, system, user, model, max_usd=None):
        self.call_count += 1
        key = user[:50]
        text = self.responses.get(key, f"Mock response #{self.call_count}")
        from studio_routing.provider import Completion
        return Completion(
            text=text,
            model_id=model.model_id,
            provider=model.provider,
            input_tokens=len(system + user) // 4,
            output_tokens=len(text) // 4,
            usd_cost=0.0,
            latency_ms=1,
        )


__all__ = [
    "InvariantViolationError",
    "BudgetWarning",
    "TokenEstimate",
    "RouterState",
    "ModelRouter",
    "MockLLMProvider",
]
