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
    """Every actor the state machine names. Employees plus the machine itself.

    ``SYSTEM`` and ``INTEGRITY`` are not employees: they are the orchestrator acting on
    its own behalf (advancing a gate, reacting to a tamper signal). They are first-class
    members rather than magic strings so an edge can never name a role that does not
    exist -- a mismatch that would only surface at runtime, mid-ticket.
    """

    ARCHITECT = "architect"
    QA_PRE = "qa_pre"
    BUILDER = "builder"
    REVIEWER = "reviewer"
    # Not a stage of its own. The Scribe writes the PR summary while the merge is in
    # flight, inside ``MERGING``, so no transition edge names this role -- see D-01.
    # It stays in ``EMPLOYEE_ROLES`` because it is a model-backed employee and its work
    # is billed and audited like any other, not because callers should route to it.
    SCRIBE = "scribe"
    HUMAN = "human"
    # The orchestrator, not a model: advancing CHECKING -> REVIEWING, executing a merge.
    SYSTEM = "system"
    # Raised by the tamper-integrity path (DS-02).
    INTEGRITY = "integrity"


EMPLOYEE_ROLES: frozenset[Role] = frozenset(
    {Role.ARCHITECT, Role.QA_PRE, Role.BUILDER, Role.REVIEWER, Role.SCRIBE}
)
NON_EMPLOYEE_ROLES: frozenset[Role] = frozenset({Role.SYSTEM, Role.INTEGRITY, Role.HUMAN})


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
