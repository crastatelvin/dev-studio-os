"""Canonical enumerations for the Dev Studio OS state machine (DECISIONS D-01/D-02)."""

from __future__ import annotations

from enum import StrEnum


class TicketState(StrEnum):
    """The sixteen ticket states. Terminal: MERGED, REJECTED, REVERTED.

    ``BUDGET`` is not a state: it is ``BLOCKED_HUMAN`` with an
    ``escalations.kind = "BUDGET"`` row (DECISIONS D-02).
    """

    INTAKE = "INTAKE"
    SPEC_DRAFTING = "SPEC_DRAFTING"
    SPEC_REVIEW = "SPEC_REVIEW"
    SPEC_APPROVED = "SPEC_APPROVED"
    TEST_AUTHORING = "TEST_AUTHORING"
    TESTS_SEALED = "TESTS_SEALED"
    BUILDING = "BUILDING"
    CHECKING = "CHECKING"
    REVIEWING = "REVIEWING"
    HUMAN_REVIEW = "HUMAN_REVIEW"
    MERGING = "MERGING"
    MERGED = "MERGED"
    BLOCKED_HUMAN = "BLOCKED_HUMAN"
    BLOCKED_TAMPER = "BLOCKED_TAMPER"
    REJECTED = "REJECTED"
    REVERTED = "REVERTED"


TERMINAL_STATES: frozenset[TicketState] = frozenset(
    {TicketState.MERGED, TicketState.REJECTED, TicketState.REVERTED}
)

BLOCKED_STATES: frozenset[TicketState] = frozenset(
    {TicketState.BLOCKED_HUMAN, TicketState.BLOCKED_TAMPER}
)


class Role(StrEnum):
    ARCHITECT = "architect"
    QA_PRE = "qa_pre"
    BUILDER = "builder"
    REVIEWER = "reviewer"
    SCRIBE = "scribe"
    HUMAN = "human"


class Lane(StrEnum):
    L0 = "L0"
    L1 = "L1"
    L2 = "L2"
    L3 = "L3"


class RiskTier(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class CheckKind(StrEnum):
    LINT = "lint"
    TYPECHECK = "typecheck"
    UNIT = "unit"
    ACCEPTANCE = "acceptance"
    SECRETS = "secrets"
    SAST = "sast"
    RUBRIC = "rubric"


class CheckStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    PASS = "pass"  # noqa: S105 - a check outcome, not a secret
    FAIL = "fail"
    ERROR = "error"
    SKIPPED = "skipped"


class EscalationKind(StrEnum):
    SPEC_AMBIGUITY = "SPEC_AMBIGUITY"
    BUDGET = "BUDGET"
    TAMPER = "TAMPER"
    REVIEW_REJECT = "REVIEW_REJECT"
    BLOCKER = "BLOCKER"


class EscalationStatus(StrEnum):
    OPEN = "open"
    ANSWERED = "answered"
    CANCELLED = "cancelled"


class StageOutcome(StrEnum):
    OK = "ok"
    RETRY = "retry"
    ESCALATE = "escalate"
    BLOCKED = "blocked"


class Provider(StrEnum):
    ANTHROPIC = "anthropic"
    OPENAI = "openai"
    GOOGLE = "google"
    LOCAL = "local"


class AuditEvent(StrEnum):
    TICKET_CREATED = "ticket.created"
    STATE_TRANSITION = "ticket.transition"
    SPEC_APPROVED = "spec.approved"
    TESTS_SEALED = "tests.sealed"
    TAMPER_DETECTED = "tests.tamper"
    GATE_RESULT = "gate.result"
    PATCH_APPLIED = "patch.applied"
    ESCALATION_OPENED = "escalation.opened"
    ESCALATION_ANSWERED = "escalation.answered"
    MERGE = "ticket.merged"
    REVERT = "ticket.reverted"
    COST_CHARGED = "cost.charged"
    ANCHOR_WRITTEN = "audit.anchor"
