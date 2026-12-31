"""The complete schema.

Nine core tables from the handoff plus the additions mandated by ``docs/DECISIONS.md``:
``cost_ledger`` (D-10), ``audit_anchor`` (D-09), ``spec_claims`` (D-17), the
``max_wall_minutes``/``review_*``/``spec_approved_*`` columns (D-05, D-14) and the
``stage_runs`` idempotency key (D-11).
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Mapped, mapped_column, relationship
from studio_core.enums import (
    CheckKind,
    EscalationStatus,
    Lane,
    RiskTier,
    StageOutcome,
    TicketState,
)

from studio_db.base import Base, TimestampMixin, new_id, utcnow


def _state_values() -> str:
    return ", ".join(f"'{s.value}'" for s in TicketState)


class Repository(Base, TimestampMixin):
    """An onboarded git repository."""

    __tablename__ = "repositories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    github_full_name: Mapped[str | None] = mapped_column(String(300))
    default_branch: Mapped[str] = mapped_column(String(200), nullable=False, default="main")
    local_path: Mapped[str] = mapped_column(Text, nullable=False)
    language_stack: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    # Populated by D-1.6 repo indexing; consumed as Architect context.
    repo_map: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    repo_map_sha: Mapped[str | None] = mapped_column(String(64))
    indexed_commit: Mapped[str | None] = mapped_column(String(64))
    # Per-repo monthly ceiling (D-5.4). Appetite caps each ticket; this caps the
    # whole repository so one busy repo cannot consume every other repo's capacity.
    budget_ceiling_usd: Mapped[float | None] = mapped_column(Numeric(10, 4))
    # Default human reviewer for packets from this repository.
    reviewer_assignee: Mapped[str | None] = mapped_column(String(200))

    tickets: Mapped[list[Ticket]] = relationship(back_populates="repository")

    __table_args__ = (
        CheckConstraint("length(default_branch) > 0", name="default_branch_nonempty"),
    )


class Ticket(Base, TimestampMixin):
    """One unit of work, end to end: spec, sealed tests, build, review, merge."""

    __tablename__ = "tickets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    repo_id: Mapped[str] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False
    )
    external_id: Mapped[str | None] = mapped_column(String(200))
    # Attacker-controlled. Never rendered as markup (DECISIONS D-15).
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False, default="")

    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=TicketState.INTAKE.value
    )
    lane: Mapped[str] = mapped_column(String(8), nullable=False, default=Lane.L1.value)
    risk_tier: Mapped[str] = mapped_column(
        String(16), nullable=False, default=RiskTier.MEDIUM.value
    )
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)

    # --- appetite (DS-07). All five are mandatory and non-null by design. ---
    max_cost_usd: Mapped[float] = mapped_column(Numeric(10, 4), nullable=False, default=2.50)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    max_diff_lines: Mapped[int] = mapped_column(Integer, nullable=False, default=500)
    max_wall_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=60)  # D-05
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # D-06

    # Derived cache of SUM(cost_ledger.usd_cost) -- the ledger is the truth (D-10).
    cost_spent_usd: Mapped[float] = mapped_column(Numeric(10, 4), nullable=False, default=0)

    # --- spec gate (the one human approval that is not the merge) ---
    spec_approved_by: Mapped[str | None] = mapped_column(String(200))  # D-14
    spec_approved_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    spec_sha: Mapped[str | None] = mapped_column(String(64))

    # --- sealed tests ---
    sealed_manifest: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    seal_sha: Mapped[str | None] = mapped_column(String(64))
    sealed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    # --- workspace + branch ---
    worktree_path: Mapped[str | None] = mapped_column(Text)
    branch_name: Mapped[str | None] = mapped_column(String(300))
    base_commit: Mapped[str | None] = mapped_column(String(64))
    head_commit: Mapped[str | None] = mapped_column(String(64))

    # --- outcome ---
    pr_url: Mapped[str | None] = mapped_column(Text)
    merged_commit: Mapped[str | None] = mapped_column(String(64))
    blocked_reason: Mapped[str | None] = mapped_column(Text)
    last_error_hash: Mapped[str | None] = mapped_column(String(64))
    last_error_text: Mapped[str | None] = mapped_column(Text)

    assignee: Mapped[str | None] = mapped_column(String(200))
    claimed_by: Mapped[str | None] = mapped_column(String(200))
    claimed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    # --- human review timing (KPI-3, D-14) ---
    review_started_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    review_finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    started_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    deadline_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    # --- stacked PR split (D-4.5) ---
    # A large ticket is split into ordered sub-tickets linked back to the parent.
    # Each slice after the first waits for its predecessor to merge.
    parent_ticket_id: Mapped[str | None] = mapped_column(
        ForeignKey("tickets.id", ondelete="CASCADE")
    )
    depends_on_ticket_id: Mapped[str | None] = mapped_column(ForeignKey("tickets.id"))
    stack_index: Mapped[int | None] = mapped_column(Integer)
    stack_total: Mapped[int | None] = mapped_column(Integer)

    repository: Mapped[Repository] = relationship(back_populates="tickets")
    stage_runs: Mapped[list[StageRun]] = relationship(
        back_populates="ticket", cascade="all, delete-orphan"
    )
    escalations: Mapped[list[Escalation]] = relationship(
        back_populates="ticket", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint(f"status IN ({_state_values()})", name="status_valid"),
        CheckConstraint("lane IN ('L0', 'L1', 'L2', 'L3')", name="lane_valid"),
        CheckConstraint(
            "risk_tier IN ('low', 'medium', 'high', 'critical')", name="risk_tier_valid"
        ),
        CheckConstraint("max_cost_usd > 0", name="max_cost_positive"),
        CheckConstraint("max_attempts BETWEEN 1 AND 10", name="max_attempts_range"),
        CheckConstraint("max_diff_lines BETWEEN 1 AND 5000", name="max_diff_lines_range"),
        CheckConstraint("max_wall_minutes BETWEEN 1 AND 10080", name="max_wall_minutes_range"),
        CheckConstraint("attempt_count >= 0", name="attempt_count_nonneg"),
        CheckConstraint("cost_spent_usd >= 0", name="cost_nonneg"),
        Index("ix_tickets_queue", "status", "priority", "created_at"),
        Index("ix_tickets_repo_status", "repo_id", "status"),
    )


class StageRun(Base, TimestampMixin):
    """One attempt by one employee at one stage. The unit of cost and of replay."""

    __tablename__ = "stage_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False)
    # Hash of everything that went into the call: makes retries idempotent (D-11).
    input_digest: Mapped[str] = mapped_column(String(64), nullable=False)

    state_from: Mapped[str | None] = mapped_column(String(32))
    state_to: Mapped[str | None] = mapped_column(String(32))
    outcome: Mapped[str] = mapped_column(String(16), nullable=False, default=StageOutcome.OK.value)

    model_id: Mapped[str | None] = mapped_column(String(200))
    model_family: Mapped[str | None] = mapped_column(String(64))
    provider: Mapped[str | None] = mapped_column(String(32))

    prompt_blob: Mapped[str | None] = mapped_column(String(64))
    response_blob: Mapped[str | None] = mapped_column(String(64))
    diff_blob: Mapped[str | None] = mapped_column(String(64))
    patch_stat: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    usd_cost: Mapped[float] = mapped_column(Numeric(10, 4), nullable=False, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    error_text: Mapped[str | None] = mapped_column(Text)
    error_hash: Mapped[str | None] = mapped_column(String(64))
    started_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    ticket: Mapped[Ticket] = relationship(back_populates="stage_runs")
    checks: Mapped[list[CheckResult]] = relationship(
        back_populates="stage_run", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint(
            "ticket_id", "role", "attempt", "input_digest", name="uq_stage_runs_idempotency"
        ),
        CheckConstraint("outcome IN ('ok', 'retry', 'escalate', 'blocked')", name="outcome_valid"),
        Index("ix_stage_runs_ticket_role", "ticket_id", "role"),
    )


class CheckResult(Base, TimestampMixin):
    """The outcome of one machine-gate check against one stage run."""

    __tablename__ = "check_results"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    stage_run_id: Mapped[str | None] = mapped_column(
        ForeignKey("stage_runs.id", ondelete="CASCADE")
    )
    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(
        String(16), nullable=False, default=CheckKind.ACCEPTANCE.value
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    exit_code: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Bounded, so a runaway test suite cannot fill the database.
    output_tail: Mapped[str | None] = mapped_column(Text)
    output_blob: Mapped[str | None] = mapped_column(String(64))
    command: Mapped[str | None] = mapped_column(Text)
    error_hash: Mapped[str | None] = mapped_column(String(64))

    stage_run: Mapped[StageRun | None] = relationship(back_populates="checks")

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'running', 'pass', 'fail', 'error', 'skipped')",
            name="check_status_valid",
        ),
        Index("ix_check_results_ticket_kind", "ticket_id", "kind"),
    )


class Review(Base, TimestampMixin):
    """The cross-family reviewer's verdict on one diff."""

    __tablename__ = "reviews"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False
    )
    stage_run_id: Mapped[str | None] = mapped_column(ForeignKey("stage_runs.id"))
    verdict: Mapped[str] = mapped_column(String(16), nullable=False)
    rubric: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    findings: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    reviewer_model: Mapped[str | None] = mapped_column(String(200))
    reviewer_family: Mapped[str | None] = mapped_column(String(64))
    builder_model: Mapped[str | None] = mapped_column(String(200))
    builder_family: Mapped[str | None] = mapped_column(String(64))
    diff_sha: Mapped[str | None] = mapped_column(String(64))
    summary: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint("verdict IN ('approve', 'reject', 'needs_work')", name="verdict_valid"),
        # DS-03, enforced by the database and not merely by application code.
        CheckConstraint(
            "builder_family IS NULL OR reviewer_family IS NULL "
            "OR builder_family <> reviewer_family",
            name="cross_family",
        ),
        Index("ix_reviews_ticket", "ticket_id"),
    )


class HumanDecision(Base, TimestampMixin):
    """One explicit act by the human on a ticket. The record of who owns ``main``."""

    __tablename__ = "human_decisions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False
    )
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    actor: Mapped[str] = mapped_column(String(200), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    diff_sha: Mapped[str | None] = mapped_column(String(64))
    review_seconds: Mapped[int | None] = mapped_column(Integer)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    __table_args__ = (
        CheckConstraint(
            "decision IN ('approve_spec', 'reject_spec', 'merge', 'reject', 'revert', "
            "'request_changes', 'answer_escalation', 'reseal_tests', 'close')",
            name="decision_valid",
        ),
        Index("ix_human_decisions_ticket", "ticket_id"),
    )


class Escalation(Base, TimestampMixin):
    """A question or blocker the studio cannot resolve without the human."""

    __tablename__ = "escalations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    context: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    options: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=EscalationStatus.OPEN.value
    )
    human_answer: Mapped[str | None] = mapped_column(Text)
    answered_by: Mapped[str | None] = mapped_column(String(200))
    answered_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    # Where the answer was written so the Architect can retrieve it as precedent (D-18).
    precedent_doc_path: Mapped[str | None] = mapped_column(Text)

    ticket: Mapped[Ticket] = relationship(back_populates="escalations")

    __table_args__ = (
        CheckConstraint(
            "kind IN ('SPEC_AMBIGUITY', 'BUDGET', 'TAMPER', 'REVIEW_REJECT', 'BLOCKER')",
            name="escalation_kind_valid",
        ),
        CheckConstraint(
            "status IN ('open', 'answered', 'cancelled')", name="escalation_status_valid"
        ),
        Index("ix_escalations_open", "status", "created_at"),
    )


class VisualDiff(Base, TimestampMixin):
    """A before/after screenshot pair captured for a frontend ticket (D-4.6)."""

    __tablename__ = "visual_diffs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False
    )
    before_blob: Mapped[str] = mapped_column(String(64), nullable=False)
    after_blob: Mapped[str] = mapped_column(String(64), nullable=False)
    diff_blob: Mapped[str | None] = mapped_column(String(64))
    pixel_delta_percent: Mapped[float] = mapped_column(Numeric(8, 4), nullable=False, default=0)
    changed_pixels: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_pixels: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    width: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    height: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    __table_args__ = (Index("ix_visual_diffs_ticket", "ticket_id"),)


class EvalCase(Base, TimestampMixin):
    """A regression fixture captured from a real ticket or a post-merge revert (DS-10).

    The golden eval harness replays these cases in clean worktrees across candidate
    model profiles, so the case must carry the prompt, the base commit and the sealed
    patch that defines correctness -- not a prose description of what went wrong.
    """

    __tablename__ = "eval_cases"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    repo_id: Mapped[str] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False
    )
    source_ticket_id: Mapped[str | None] = mapped_column(ForeignKey("tickets.id"))
    base_commit_sha: Mapped[str] = mapped_column(String(64), nullable=False)
    prompt_spec: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    sealed_eval_patch: Mapped[str] = mapped_column(Text, nullable=False, default="")
    difficulty: Mapped[str] = mapped_column(String(16), nullable=False, default="MEDIUM")

    __table_args__ = (
        CheckConstraint("difficulty IN ('EASY', 'MEDIUM', 'HARD')", name="difficulty_valid"),
        Index("ix_eval_cases_repo", "repo_id"),
    )


class EvalRun(Base, TimestampMixin):
    """One offline eval suite execution (D-4.x). Guards model swaps and DS-10."""

    __tablename__ = "eval_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    suite: Mapped[str] = mapped_column(String(200), nullable=False)
    model_id: Mapped[str | None] = mapped_column(String(200))
    baseline_run_id: Mapped[str | None] = mapped_column(ForeignKey("eval_runs.id"))
    passed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pass_rate: Mapped[float] = mapped_column(Numeric(6, 4), nullable=False, default=0)
    baseline_pass_rate: Mapped[float | None] = mapped_column(Numeric(6, 4))
    regression: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    usd_cost: Mapped[float] = mapped_column(Numeric(10, 4), nullable=False, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    __table_args__ = (Index("ix_eval_runs_suite", "suite", "created_at"),)


#: SQLite autoincrements only a column declared exactly ``INTEGER PRIMARY KEY``, while
#: Postgres wants ``BIGINT`` for an append-only ledger. One logical type, two dialects.
SeqPK = (
    BigInteger()
    .with_variant(sqlite.INTEGER(), "sqlite")
    .with_variant(postgresql.BIGINT(), "postgresql")
)


class AuditLog(Base):
    """Append-only, hash-chained record of everything that happened (DS-09).

    There is deliberately no ``updated_at``: rows are written once. The application
    role is granted INSERT and SELECT only, enforced in the migration.
    """

    __tablename__ = "audit_log"

    seq: Mapped[int] = mapped_column(SeqPK, primary_key=True, autoincrement=True)
    ts: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    ticket_id: Mapped[str | None] = mapped_column(String(36))
    event: Mapped[str] = mapped_column(String(64), nullable=False)
    actor: Mapped[str] = mapped_column(String(200), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    prev_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    row_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)

    __table_args__ = (Index("ix_audit_log_ticket", "ticket_id", "seq"),)


class ProviderReservation(Base, TimestampMixin):
    """A reserved slot on a model family, so a burst cannot trip rate limits (D-19)."""

    __tablename__ = "provider_reservations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    model_family: Mapped[str] = mapped_column(String(64), nullable=False)
    released_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint("ticket_id", "model_family", name="uq_reservation_ticket_family"),
        Index("ix_reservations_family", "model_family", "released_at"),
    )


class CostLedger(Base):
    """Append-only per-call cost record (DECISIONS D-10).

    ``tickets.cost_spent_usd`` is a cache; this table can always rebuild it.
    """

    __tablename__ = "cost_ledger"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    ticket_id: Mapped[str | None] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"))
    stage_run_id: Mapped[str | None] = mapped_column(ForeignKey("stage_runs.id"))
    ts: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    role: Mapped[str | None] = mapped_column(String(32))
    provider: Mapped[str | None] = mapped_column(String(32))
    model_id: Mapped[str | None] = mapped_column(String(200))
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    usd_cost: Mapped[float] = mapped_column(Numeric(10, 6), nullable=False, default=0)
    provider_usage_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    __table_args__ = (Index("ix_cost_ledger_ticket", "ticket_id", "ts"),)


class AuditAnchor(Base):
    """External, signed checkpoint of the audit chain head (DECISIONS D-09).

    ``verify_chain()`` compares the database against the newest anchor, so deleting or
    recomputing rows from genesis is detectable.
    """

    __tablename__ = "audit_anchor"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    seq: Mapped[int] = mapped_column(SeqPK, nullable=False)
    row_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    signature: Mapped[str] = mapped_column(String(64), nullable=False)
    anchor_path: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    __table_args__ = (Index("ix_audit_anchor_seq", "seq"),)


class SpecClaim(Base, TimestampMixin):
    """Traceability from a promised behaviour to the test that proves it (D-17).

    Makes ``D-3.5``'s "spec checklist mapped to acceptance test names" real data
    instead of an invented narrative.
    """

    __tablename__ = "spec_claims"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False
    )
    claim: Mapped[str] = mapped_column(Text, nullable=False)
    spec_anchor: Mapped[str | None] = mapped_column(String(200))
    test_node_id: Mapped[str | None] = mapped_column(String(500))
    sealed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    claimed_hunks: Mapped[list[str]] = mapped_column(JSON, default=list)

    __table_args__ = (Index("ix_spec_claims_ticket", "ticket_id"),)


class PathLock(Base, TimestampMixin):
    """Advisory lock over a path glob, to stop two parallel tickets colliding.

    Uniqueness is on the (would-be) overlapping glob handled in application code
    (DECISIONS D-12), because SQL cannot express glob intersection.
    """

    __tablename__ = "path_locks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    repo_id: Mapped[str] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False
    )
    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False
    )
    path_glob: Mapped[str] = mapped_column(String(500), nullable=False)
    released_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint("repo_id", "ticket_id", "path_glob", name="uq_path_lock_identity"),
        Index("ix_path_locks_active", "repo_id", "released_at"),
    )


class Blob(Base, TimestampMixin):
    """Metadata for a content-addressed blob on disk or in object storage."""

    __tablename__ = "blobs"

    sha256: Mapped[str] = mapped_column(String(64), primary_key=True)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    media_type: Mapped[str] = mapped_column(
        String(100), nullable=False, default="application/octet-stream"
    )
    backend: Mapped[str] = mapped_column(String(32), nullable=False, default="local")
    key: Mapped[str] = mapped_column(Text, nullable=False)
    ref_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Blobs holding attacker-controlled text are flagged so the UI never renders them.
    untrusted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


#: Symbol embeddings are deliberately small: the AST map produces a few thousand
#: symbols, and a 64-dim hashed vector is enough to rank lexical neighbours without
#: making the fixture test suite depend on an embedding API.
EMBEDDING_DIM = 64


class SymbolEmbedding(Base, TimestampMixin):
    """Vector index over the Tree-sitter symbol map (D-5.1).

    Postgres stores this as ``vector(64)`` and searches with the ``<=>`` cosine
    operator. SQLite stores the same list as JSON and the Python fallback computes the
    same similarity, so local development keeps parity with the scalable database.
    """

    __tablename__ = "symbol_embeddings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    repo_id: Mapped[str] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False
    )
    symbol_key: Mapped[str] = mapped_column(String(600), nullable=False)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    file: Mapped[str] = mapped_column(Text, nullable=False)
    line: Mapped[int] = mapped_column(Integer, nullable=False)
    signature: Mapped[str] = mapped_column(Text, nullable=False, default="")
    embedding: Mapped[list[float]] = mapped_column(
        Vector(EMBEDDING_DIM).with_variant(JSON(), "sqlite"), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("repo_id", "symbol_key", name="uq_symbol_embedding_identity"),
        Index("ix_symbol_embeddings_repo", "repo_id"),
    )


class QueueJob(Base, TimestampMixin):
    """Durable worker queue row (D-5.3).

    The unique ticket id makes enqueue idempotent and guarantees one active job per
    ticket. A worker owns a row only while its lease is unexpired; an expired running
    row is reclaimed rather than re-queued as a second duplicate.
    """

    __tablename__ = "queue_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    available_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    lease_owner: Mapped[str | None] = mapped_column(String(200))
    lease_expires_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'running', 'done', 'failed')", name="queue_status_valid"
        ),
        CheckConstraint("attempts >= 0", name="queue_attempts_nonneg"),
        Index("ix_queue_jobs_claim", "status", "available_at", "created_at"),
        Index("ix_queue_jobs_ticket", "ticket_id"),
    )


class ReviewComment(Base, TimestampMixin):
    """One inline review comment anchored to a diff line."""

    __tablename__ = "review_comments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False
    )
    file_path: Mapped[str] = mapped_column(Text, nullable=False)
    line: Mapped[int] = mapped_column(Integer, nullable=False)
    side: Mapped[str] = mapped_column(String(8), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    author: Mapped[str] = mapped_column(String(200), nullable=False)
    resolved_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("review_comments.id"))

    __table_args__ = (
        CheckConstraint("line >= 1", name="comment_line_positive"),
        CheckConstraint("side IN ('old', 'new')", name="comment_side_valid"),
        CheckConstraint("length(body) > 0", name="comment_body_nonempty"),
        Index("ix_review_comments_ticket", "ticket_id", "file_path", "line"),
    )


class PolicyRevision(Base, TimestampMixin):
    """A reviewed, validated policy document revision."""

    __tablename__ = "policy_revisions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    version: Mapped[int] = mapped_column(Integer, nullable=False, unique=True)
    document: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    updated_by: Mapped[str] = mapped_column(String(200), nullable=False)


class EvalCampaign(Base, TimestampMixin):
    """A bounded batch of candidate profiles compared in one run."""

    __tablename__ = "eval_campaigns"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    suite: Mapped[str] = mapped_column(String(200), nullable=False)
    profiles: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    budget_cap_usd: Mapped[float] = mapped_column(Numeric(10, 4), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")
    run_id: Mapped[str | None] = mapped_column(ForeignKey("eval_runs.id"))
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    created_by: Mapped[str] = mapped_column(String(200), nullable=False)


class NotificationRule(Base, TimestampMixin):
    """A per-user routing rule for notifications."""

    __tablename__ = "notification_rules"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner: Mapped[str] = mapped_column(String(200), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    event: Mapped[str] = mapped_column(String(80), nullable=False, default="*")
    repo_id: Mapped[str | None] = mapped_column(String(36))
    severity: Mapped[str | None] = mapped_column(String(16))
    channel: Mapped[str] = mapped_column(String(24), nullable=False)
    target: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    quiet_start: Mapped[str | None] = mapped_column(String(5))
    quiet_end: Mapped[str | None] = mapped_column(String(5))
    digest: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class NotificationDelivery(Base, TimestampMixin):
    """Delivery attempt record for routing rules, without secrets."""

    __tablename__ = "notification_deliveries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    rule_id: Mapped[str | None] = mapped_column(
        ForeignKey("notification_rules.id", ondelete="SET NULL")
    )
    channel: Mapped[str] = mapped_column(String(24), nullable=False)
    target: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error: Mapped[str | None] = mapped_column(Text)


class SavedView(Base, TimestampMixin):
    """A named filter view owned by one operator."""

    __tablename__ = "saved_views"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner: Mapped[str] = mapped_column(String(200), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    scope: Mapped[str] = mapped_column(String(32), nullable=False, default="board")
    filters: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class AssistantInteraction(Base, TimestampMixin):
    """An evidence assistant question and its cited answer."""

    __tablename__ = "assistant_interactions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False
    )
    actor: Mapped[str] = mapped_column(String(200), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    citations: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    usd_cost: Mapped[float] = mapped_column(Numeric(10, 4), nullable=False, default=0)
