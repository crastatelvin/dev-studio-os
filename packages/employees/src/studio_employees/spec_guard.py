"""Turning a model's answer into a decision, and refusing the wasteful ones (D-2.2).

The Architect's model returns JSON that is *one of two things*: a specification, or a
question for a human. This module is where that answer stops being text. Two rules
drive the design:

**An ambiguous ticket must park, not guess.** A spec invented to fill a gap looks
exactly like a spec produced from knowledge, and a reviewer has no way to tell them
apart -- they see a confident requirement list either way. So when the answer is a
question, the ticket goes to ``BLOCKED_HUMAN`` with an escalation row, which is
recoverable; a fabricated spec is not.

**A machine-checkable answer can still be out of bounds.** ``allowed_paths`` is chosen
by the model, so it can quietly include ``infra/prod/**`` or a sealed test tree. Scope
enforcement is therefore a gate on the *spec*, applied after schema validation, not a
note in the prompt asking the model to be careful.

Lane resolution lives here rather than in ``studio_core`` because it reads the live
``Settings.lanes`` config, and a schema that consults settings cannot be validated from
a fixture.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Final

from pydantic import ValidationError
from studio_core.config import Settings
from studio_core.enums import Lane, RiskTier
from studio_core.globs import matches, matches_any

from studio_employees.schemas import EscalationRequest, SpecContract

__all__ = [
    "AmbiguousSpecError",
    "SpecGuard",
    "SpecRefused",
    "classify",
    "resolve_lane",
]


class SpecRefused(Exception):
    """The model's answer was well-formed but not something the studio may run.

    Deliberately *not* a ``ValueError``: the Architect's recovery arm catches
    ``OSError`` and ``ValueError`` to mean "infrastructure broke, park and blame the
    error", whereas a refusal is a decision about the spec that must reach the
    escalation record intact. Subclassing ``ValueError`` would funnel the second case
    into the first and lose the reason.
    """

    def __init__(self, reason: str, *, detail: str = "") -> None:
        self.reason = reason
        self.detail = detail
        super().__init__(f"spec refused: {reason}" + (f" ({detail})" if detail else ""))


class AmbiguousSpecError(SpecRefused):
    """The model asked a question instead of producing a spec. Not a failure."""

    def __init__(self, request: EscalationRequest) -> None:
        self.request = request
        super().__init__("SPEC_AMBIGUITY", detail=request.question)


def _as_json(text: str) -> dict[str, object]:
    """Parse a model answer, tolerating a fenced block around otherwise-valid JSON.

    Models wrap JSON in ``` fences even when told not to. Failing on that would burn a
    retry over punctuation, so the fence is stripped; anything else malformed is a real
    error and is raised rather than guessed at.
    """
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        # Drop the opening fence (which may carry a language tag) and the closing one.
        body = lines[1:]
        if body and body[-1].strip().startswith("```"):
            body = body[:-1]
        stripped = "\n".join(body).strip()
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise SpecRefused("NOT_JSON", detail=f"{exc.msg} at char {exc.pos}") from exc
    if not isinstance(parsed, dict):
        raise SpecRefused("NOT_AN_OBJECT", detail=type(parsed).__name__)
    return parsed


def classify(text: str) -> SpecContract | EscalationRequest:
    """Decide whether an answer is a spec or an escalation, and validate its shape.

    The discriminator is the presence of ``question``: a spec has a ``goal`` and
    requirements, an escalation has a question and options. Both are strict models, so
    an answer carrying fields from neither is rejected rather than coerced into the
    closer-looking shape.
    """
    payload = _as_json(text)
    is_escalation = "question" in payload and "goal" not in payload
    model_cls: type[SpecContract] | type[EscalationRequest] = (
        EscalationRequest if is_escalation else SpecContract
    )
    try:
        return model_cls.model_validate(payload)
    except ValidationError as exc:
        first = exc.errors()[0]
        location = ".".join(str(p) for p in first["loc"]) or "<root>"
        raise SpecRefused(
            "INVALID_ESCALATION" if is_escalation else "INVALID_SPEC",
            detail=f"{location}: {first['msg']}",
        ) from exc


def resolve_lane(path: str, settings: Settings) -> Lane:
    """The most specific lane whose globs cover ``path``; ``L1`` when none do.

    Most-specific-wins is deliberate: a file under both ``packages/**`` (L1) and
    ``billing/**`` (L0) must inherit the stricter lane, which in the shipped config is
    also the deeper glob. Specificity is ranked by literal prefix length, matching the
    method the path-lock scheduler uses so the two never disagree about a file.
    """
    best: tuple[int, Lane] | None = None
    for name, rule in settings.lanes.items():
        if not matches_any(path, rule.globs):
            continue
        depth = max(
            (len(g.split("*")[0].rstrip("/")) for g in rule.globs if matches(path, g)),
            default=0,
        )
        lane = Lane(name)
        if best is None or depth > best[0]:
            best = (depth, lane)
    return best[1] if best else Lane.L1


@dataclass(frozen=True, slots=True)
class SpecGuard:
    """Enforces the boundaries a model does not get to choose for itself."""

    settings: Settings
    # Lanes the Builder may not touch without a human. Read from config so the policy
    # lives in ``studio.config.yaml``, next to the globs it is about.
    blocked_autonomy: frozenset[str] = field(
        default_factory=lambda: frozenset({"spec-and-audit-only", "human-required"})
    )

    def check(self, spec: SpecContract) -> SpecContract:
        """Refuse a spec whose paths reach outside what autonomy allows.

        Returns the spec unchanged when it passes, so a caller can write
        ``spec = guard.check(spec)`` and get a failure by exception rather than by a
        return code nobody checks.

        Sealed paths are already rejected while ``SpecContract`` parses (DS-02), so
        this checks the boundary the schema cannot know: which lane a path lands in,
        and whether that lane's configured autonomy permits an autonomous Builder.
        """
        for path in spec.allowed_paths:
            if self.settings.is_sealed(path):
                raise SpecRefused(
                    "SEALED_PATH",
                    detail=f"{path} matches a sealed path in studio.config.yaml",
                )
            lane = resolve_lane(path, self.settings)
            autonomy = self.settings.lanes[lane.value].autonomy
            if autonomy in self.blocked_autonomy:
                raise SpecRefused(
                    "LANE_REQUIRES_HUMAN",
                    detail=f"{path} resolves to {lane.value} ({autonomy})",
                )

        if spec.split_required:
            # A spec that already admits it cannot land in one diff is not a ticket the
            # Builder can finish. Escalating is what turns that admission into a split.
            raise SpecRefused(
                "SPLIT_REQUIRED",
                detail=f"spec asks to be split into more than one change: {spec.goal}",
            )

        if spec.risk_tier is RiskTier.CRITICAL and len(spec.test_plan) < 2:
            # Critical work needs more than one proof; a single test is a sample, not a
            # check. This is a floor, not a substitute for the reviewer's judgement.
            raise SpecRefused(
                "CRITICAL_NEEDS_TEST_PLAN",
                detail="critical risk requires at least two acceptance tests",
            )
        return spec


def describe_lanes(settings: Settings) -> str:
    """One-line-per-lane rendering of the boundary, for the prompt's context."""
    lines: Final[list[str]] = []
    for name, rule in settings.lanes.items():
        lines.append(f"- {name} ({rule.autonomy}): {', '.join(rule.globs)}")
    return "\n".join(lines)
