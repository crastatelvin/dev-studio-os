"""Model Router & Maker != Checker Enforcer (D-1.11).

The router is the one place that answers "may this role call a model right now, and
what will it cost". Two rules make it more than a convenience wrapper:

* **Maker != Checker** is enforced on every call, not at start-up only. A builder and
  reviewer sharing a model family turn the review into a self-consistency check, so
  the invariant is re-checked before each call rather than trusted from construction.
* **Budget is checked before spending**, and the estimate comes from the declared
  price table plus the actual prompt length, so the figure tracks what is about to be
  sent instead of an average from a cheaper model.
"""

from __future__ import annotations

import dataclasses
from typing import Protocol

from studio_core.config import ModelSpec, Settings
from studio_core.errors import BudgetExceededError, ConfigError, StudioError
from studio_core.tracing import span

from studio_routing.provider import BudgetExceededByCall, Completion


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
    # Roles and tickets are both free-form keys here; the ledger is the authority on
    # what they mean, this is an in-process running total.
    per_role_usd: dict[str, float] = dataclasses.field(default_factory=dict)
    per_ticket_usd: dict[str, float] = dataclasses.field(default_factory=dict)
    budget_cap: float = 2.50
    soft_warning_pct: float = 0.75

    def record(self, role: str, ticket_id: str | None, usd: float) -> None:
        self.total_usd += usd
        self.per_role_usd[role] = self.per_role_usd.get(role, 0.0) + usd
        if ticket_id:
            self.per_ticket_usd[ticket_id] = self.per_ticket_usd.get(ticket_id, 0.0) + usd

    def budget_status(self) -> str:
        if self.budget_cap <= 0:
            return "OK"
        pct = self.total_usd / self.budget_cap
        if pct >= 1.0:
            return "HARD"
        if pct >= self.soft_warning_pct:
            return "SOFT"
        return "OK"

    def check_budget(self) -> None:
        if self.total_usd >= self.budget_cap:
            raise BudgetExceededError(
                f"Budget exceeded: ${self.total_usd:.4f} >= ${self.budget_cap:.4f}",
            )


class _Completer(Protocol):
    """What the router needs from whatever provider it was handed."""

    async def complete(
        self,
        *,
        system: str,
        user: str,
        model: ModelSpec,
        max_usd: float | None = None,
    ) -> Completion: ...


class ModelRouter:
    def __init__(self, settings: Settings, *, provider: _Completer | None = None) -> None:
        self.settings = settings
        self.provider = provider
        # The per-ticket appetite overrides this once a ticket exists; at construction
        # the router only knows the global default, which is what DS-07 falls back to.
        self.state = RouterState(budget_cap=settings.appetite_defaults.max_cost_usd)
        self._check_invariant()

    def _check_invariant(self) -> None:
        builder_family = self.settings.models.family("builder")
        reviewer_family = self.settings.models.family("reviewer")
        if builder_family == reviewer_family or not self.settings.reviewer_family_differs():
            raise InvariantViolationError(
                f"Maker != Checker violated: builder and reviewer share family '{builder_family}'",
            )

    def enforce_maker_checker(self) -> None:
        self._check_invariant()

    def estimate_tokens(self, text: str, chars_per_token: float = 4.0) -> int:
        return max(1, int(len(text) / chars_per_token))

    def preflight_estimate(
        self, role: str, system: str, user: str, max_output_tokens: int = 8000
    ) -> TokenEstimate:
        model = self._model(role)
        input_tokens = self.estimate_tokens(system + user)
        output_tokens = max_output_tokens
        usd = model.cost_for(input_tokens, output_tokens)
        return TokenEstimate(input_tokens=input_tokens, output_tokens=output_tokens, usd_cost=usd)

    def _model(self, role: str) -> ModelSpec:
        # ``getattr`` would return whatever attribute name was passed; an unknown role
        # should be a typed error rather than an AttributeError deep in a call.
        try:
            model = getattr(self.settings.models, role)
        except AttributeError as exc:
            raise ConfigError(f"no model configured for role {role!r}") from exc
        if not isinstance(model, ModelSpec):
            raise ConfigError(f"role {role!r} is not a model configuration")
        return model

    async def complete(
        self,
        role: str,
        system: str,
        user: str,
        *,
        ticket_id: str | None = None,
        max_usd: float | None = None,
    ) -> Completion:
        self.enforce_maker_checker()
        model = self._model(role)
        if self.provider is None:
            raise ConfigError("No provider configured")
        if self.state.budget_status() == "HARD":
            raise BudgetExceededError("Budget hard cap reached")
        if ticket_id is not None and max_usd is not None:
            spent_for_ticket = self.state.per_ticket_usd.get(ticket_id, 0.0)
            if spent_for_ticket >= max_usd:
                raise BudgetExceededError(
                    f"Ticket {ticket_id} reached its ${max_usd:.4f} allowance "
                    f"(spent ${spent_for_ticket:.4f})"
                )
        with span(
            "gen_ai.chat",
            {
                "gen_ai.system": model.provider,
                "gen_ai.request.model": model.model_id,
                "studio.role": role,
            },
        ):
            try:
                result = await self.provider.complete(
                    system=system,
                    user=user,
                    model=model,
                    max_usd=max_usd,
                )
            except BudgetExceededByCall as exc:
                self.state.record(role, ticket_id, exc.completion.usd_cost)
                raise
        self.state.record(role, ticket_id, result.usd_cost)
        return result

    def check_budget(self) -> None:
        self.state.check_budget()

    def budget_status(self) -> str:
        return self.state.budget_status()


class MockLLMProvider:
    """Offline stand-in for a real provider (Phase 2 exit gate runs on this)."""

    def __init__(self, responses: dict[str, str] | None = None) -> None:
        self.responses = responses or {}
        self.call_count = 0

    async def complete(
        self,
        *,
        system: str,
        user: str,
        model: ModelSpec,
        max_usd: float | None = None,
    ) -> Completion:
        self.call_count += 1
        key = user[:50]
        text = self.responses.get(key, f"Mock response #{self.call_count}")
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
    "BudgetWarning",
    "InvariantViolationError",
    "MockLLMProvider",
    "ModelRouter",
    "RouterState",
    "TokenEstimate",
]
