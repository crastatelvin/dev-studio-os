"""Request/response models for the control plane.

These are deliberately separate from the ORM models. Serialising ORM rows directly
would make the API contract an accidental projection of the database schema, so any
column added -- including internal fields like ``last_error_text`` that may contain
model output -- would silently become public.
"""

from __future__ import annotations

import datetime as dt
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from studio_core.enums import Role, TicketState

# A ticket title is attacker-controlled (it arrives from an issue tracker). It is
# stored and returned as inert text and never rendered as markup (D-15). The length
# cap keeps a hostile title from becoming an unbounded prompt payload later.
_TITLE_MAX = 500


class TicketCreate(BaseModel):
    """Everything needed to open a ticket."""

    model_config = ConfigDict(extra="forbid")

    repo_id: str
    title: str = Field(min_length=1, max_length=_TITLE_MAX)
    body: str = ""
    lane: str = "L1"
    priority: int = Field(default=100, ge=0, le=10_000)
    risk_tier: str = "medium"
    max_cost_usd: float = Field(default=2.50, gt=0, le=1000)
    max_attempts: int = Field(default=3, ge=1, le=10)
    max_diff_lines: int = Field(default=500, ge=1, le=5000)
    max_wall_minutes: int = Field(default=60, ge=1, le=10_080)
    external_id: str | None = None


class TransitionRequest(BaseModel):
    """A request to move a ticket to another state.

    ``to`` and ``actor`` are validated here rather than in the handler: an unknown
    state or role is malformed input (422), not a state-machine refusal (409), and
    letting ``TicketState(...)`` raise inside the handler would surface it as a 500.
    """

    model_config = ConfigDict(extra="forbid")

    to: str
    actor: str
    reason: str | None = Field(default=None, max_length=2000)

    @field_validator("to")
    @classmethod
    def _known_state(cls, value: str) -> str:
        try:
            TicketState(value)
        except ValueError as exc:
            raise ValueError(f"unknown ticket state: {value!r}") from exc
        return value

    @field_validator("actor")
    @classmethod
    def _known_role(cls, value: str) -> str:
        try:
            Role(value)
        except ValueError as exc:
            raise ValueError(f"unknown actor role: {value!r}") from exc
        return value


class TicketOut(BaseModel):
    """Public view of a ticket."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    repo_id: str
    external_id: str | None
    title: str
    status: str
    lane: str
    risk_tier: str
    priority: int
    attempt_count: int
    max_attempts: int
    max_diff_lines: int
    max_cost_usd: float
    cost_spent_usd: float
    branch_name: str | None
    pr_url: str | None
    merged_commit: str | None
    blocked_reason: str | None
    parent_ticket_id: str | None = None
    depends_on_ticket_id: str | None = None
    stack_index: int | None = None
    stack_total: int | None = None
    spec_approved_by: str | None = None
    spec_approved_at: dt.datetime | None = None
    spec_sha: str | None = None
    assignee: str | None = None
    claimed_by: str | None = None
    claimed_at: dt.datetime | None = None
    created_at: dt.datetime
    started_at: dt.datetime | None
    finished_at: dt.datetime | None


class TransitionOut(BaseModel):
    """The result of a state change, suitable for a UI transition log."""

    id: str
    status: str
    from_state: str
    to_state: str
    event: str
    audit_seq: int


class LegalMovesOut(BaseModel):
    """Which states this actor may drive the ticket to right now."""

    ticket_id: str
    status: str
    actor: str
    moves: list[str]


class AuditRowOut(BaseModel):
    """One ledger row."""

    model_config = ConfigDict(from_attributes=True)

    seq: int
    event: str
    actor: str
    ticket_id: str | None
    row_hash: str
    ts: dt.datetime
    payload: dict[str, Any] = Field(default_factory=dict)


class HealthOut(BaseModel):
    """Liveness plus the invariants that make the system trustworthy."""

    status: str
    database: bool
    audit_chain_ok: bool
    # Why the chain is or is not verified. Without it, a 503 says "something is wrong"
    # and leaves the operator to guess which of a dozen causes applies.
    audit_detail: str = ""
    config_violations: list[str]
    version: str


class StageRunOut(BaseModel):
    """One employee attempt, as the UI presents it."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    ticket_id: str
    role: str
    attempt: int
    outcome: str
    model_id: str | None
    input_tokens: int
    output_tokens: int
    usd_cost: float
    latency_ms: int
    started_at: dt.datetime
    finished_at: dt.datetime | None
    error_text: str | None


class CheckResultOut(BaseModel):
    """One machine-gate check."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    stage_run_id: str | None
    name: str
    kind: str
    status: str
    exit_code: int | None
    duration_ms: int
    output_tail: str | None


class ErrorOut(BaseModel):
    """Uniform error body. ``code`` is stable; ``message`` is for humans."""

    code: str
    message: str
    detail: dict[str, Any] | None = None


class EscalationOut(BaseModel):
    """Public view of a question the studio is waiting on a human to answer."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    ticket_id: str
    kind: str
    question: str
    options: list[dict[str, Any]] = []
    context: dict[str, Any] = {}
    status: str
    human_answer: str | None = None
    answered_by: str | None = None
    answered_at: dt.datetime | None = None


class EscalationAnswer(BaseModel):
    """A human's answer. ``answered_by`` is required: an anonymous answer is not precedent."""

    answer: str = Field(min_length=1)
    answered_by: str = Field(min_length=1)


class RoleOut(BaseModel):
    """One employee role's routing: model, family and declared prices."""

    role: str
    model_id: str
    provider: str
    family: str
    input_usd_per_mtok: float
    output_usd_per_mtok: float


class LaneOut(BaseModel):
    name: str
    autonomy: str
    globs: list[str]


class TeamOut(BaseModel):
    """The routing picture: who runs what, whether DS-03 holds, and the lanes."""

    roles: list[RoleOut]
    maker_checker_ok: bool
    lanes: list[LaneOut]


class VisualDiffOut(BaseModel):
    """Before/after screenshot evidence for a frontend ticket."""

    id: str
    ticket_id: str
    before_url: str
    after_url: str
    diff_url: str | None
    pixel_delta_percent: float
    changed_pixels: int
    total_pixels: int
    width: int
    height: int


class GlobTrustOut(BaseModel):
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


class TrustReportOut(BaseModel):
    repo_id: str
    mode: str
    globs: list[GlobTrustOut]
    suggestions: list[GlobTrustOut]


class EvalProfileOut(BaseModel):
    """One candidate profile's measured performance on the golden suite."""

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
    on_frontier: bool


class EvalChartPointOut(BaseModel):
    profile: str
    median_cost_usd: float
    pass_at_1: float
    on_frontier: bool


class EvalChartOut(BaseModel):
    x: str
    y: str
    points: list[EvalChartPointOut] = Field(default_factory=list)


class EvalComparisonOut(BaseModel):
    """Latest golden-suite comparison, plus the Pareto chart payload."""

    suite: str | None = None
    batch_id: str | None = None
    profiles: list[EvalProfileOut] = Field(default_factory=list)
    pareto_frontier: list[str] = Field(default_factory=list)
    chart: EvalChartOut = Field(
        default_factory=lambda: EvalChartOut(x="median_cost_usd", y="pass_at_1")
    )


class MeOut(BaseModel):
    """The identity and capability view used by the shell and auth gate."""

    authenticated: bool
    actor: str
    display_name: str
    email: str | None = None
    auth_method: str
    roles: list[str]
    capabilities: list[str]
    oidc_enabled: bool
    operator_name: str


class StudioControlRequest(BaseModel):
    """A reasoned halt or resume request."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=2000)


class StudioStateOut(BaseModel):
    """Current studio pause state, derived from the audit chain."""

    halted: bool
    reason: str | None = None
    changed_by: str | None = None
    changed_at: str | None = None
    seq: int | None = None


class OutcomeMetricsOut(BaseModel):
    """Ticket outcome, review, and DORA-style measures for one cohort."""

    tickets_total: int = 0
    tickets_active: int = 0
    tickets_merged: int = 0
    tickets_reverted: int = 0
    tickets_rejected: int = 0
    tickets_blocked: int = 0
    tickets_tampered: int = 0
    total_cost_usd: float = 0.0
    cost_per_merged_ticket_usd: float | None = None
    review_minutes_avg: float | None = None
    review_minutes_median: float | None = None
    change_failure_rate: float | None = None
    rework_rate: float | None = None
    pass_at_1: float | None = None
    wip_review_pressure: int = 0
    has_data: bool = False


class RepoMetricsOut(OutcomeMetricsOut):
    """The same outcome metrics scoped to one repository."""

    repo_id: str
    name: str


class MetricsOut(OutcomeMetricsOut):
    """Outcome metrics plus status distribution, window metadata, and definitions."""

    tickets_by_status: dict[str, int] = Field(default_factory=dict)
    window: str = "all"
    repo_id: str | None = None
    since: dt.datetime | None = None
    definitions: dict[str, str] = Field(default_factory=dict)
    by_repo: list[RepoMetricsOut] = Field(default_factory=list)


class AuditExplorerRowOut(AuditRowOut):
    """One global audit row, with the payload available for row expansion."""


class EvalRunSummaryOut(BaseModel):
    """One persisted eval run as shown in the run selector."""

    id: str
    suite: str
    model_id: str | None = None
    passed: int = 0
    failed: int = 0
    total: int = 0
    pass_rate: float = 0.0
    usd_cost: float = 0.0
    duration_ms: int = 0
    baseline_run_id: str | None = None
    baseline_pass_rate: float | None = None
    regression: bool = False
    batch_id: str | None = None
    candidate_count: int = 0
    created_at: dt.datetime


class RegressionCaseOut(BaseModel):
    """A revert-derived or ticket-derived eval case available for inspection."""

    id: str
    source_ticket_id: str | None = None
    difficulty: str
    base_commit_sha: str
    created_at: dt.datetime


class QueueHealthOut(BaseModel):
    """Queue depth and age without exposing job payloads."""

    pending: int = 0
    running: int = 0
    failed: int = 0
    done: int = 0
    oldest_pending_age_seconds: float | None = None
    oldest_lease_age_seconds: float | None = None


class WorkerHealthOut(BaseModel):
    """Derived worker liveness from unexpired queue leases."""

    status: str = "unknown"
    active_leases: int = 0
    lease_owners: list[str] = Field(default_factory=list)
    last_lease_expires_at: dt.datetime | None = None


class ProviderHealthOut(BaseModel):
    """Provider configuration state. Credential values are never returned."""

    name: str
    state: str
    configured: bool


class SystemStatusOut(BaseModel):
    """Safe operational status for the health strip."""

    checked_at: dt.datetime
    status: str
    api: str = "reachable"
    database: bool = False
    audit_chain_ok: bool = False
    audit_anchored: bool = False
    audit_detail: str = ""
    audit_first_bad_seq: int | None = None
    queue: QueueHealthOut = Field(default_factory=QueueHealthOut)
    worker: WorkerHealthOut = Field(default_factory=WorkerHealthOut)
    providers: list[ProviderHealthOut] = Field(default_factory=list)


class NotificationOut(BaseModel):
    """A derived, deduplicated notification."""

    id: str
    category: str
    severity: str
    title: str
    body: str
    ticket_id: str | None = None
    escalation_id: str | None = None
    href: str
    created_at: dt.datetime | None = None
    read: bool = False


class NotificationListOut(BaseModel):
    unread_count: int
    items: list[NotificationOut] = Field(default_factory=list)


class NotificationReadOut(BaseModel):
    read: bool
    unread_count: int


class BriefingCheckOut(BaseModel):
    """One machine proof cited by the Scribe briefing."""

    name: str
    status: str
    exit_code: int
    check_id: str | None = None
    log_sha: str


class BriefingSpecItemOut(BaseModel):
    requirement_id: str
    satisfied: bool
    evidence: str


class BriefingCitationOut(BaseModel):
    kind: str
    ref: str
    label: str


class BriefingOut(BaseModel):
    """Structured Scribe briefing; unavailable when no verified packet exists."""

    available: bool = False
    stage_run_id: str | None = None
    title: str = ""
    summary: str = ""
    what_changed: str = ""
    why: list[BriefingSpecItemOut] = Field(default_factory=list)
    proof: list[BriefingCheckOut] = Field(default_factory=list)
    risk: list[str] = Field(default_factory=list)
    uncertainty: list[str] = Field(default_factory=list)
    rollback_note: str = ""
    citations: list[BriefingCitationOut] = Field(default_factory=list)
    created_at: dt.datetime | None = None


class ReviewCommentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file_path: str = Field(min_length=1, max_length=500)
    line: int = Field(ge=1)
    side: Literal["old", "new"]
    body: str = Field(min_length=1, max_length=4000)
    parent_id: str | None = None


class ReviewCommentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    ticket_id: str
    file_path: str
    line: int
    side: str
    body: str
    author: str
    resolved_at: dt.datetime | None = None
    parent_id: str | None = None
    created_at: dt.datetime


class ClaimRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assignee: str | None = Field(default=None, max_length=200)


class AssignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assignee: str | None = Field(default=None, max_length=200)


class PresenceHeartbeat(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket_id: str | None = None


class PresenceOut(BaseModel):
    actors: list[dict[str, Any]] = Field(default_factory=list)


class PolicyDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lanes: dict[str, dict[str, Any]] = Field(default_factory=dict)
    appetite_defaults: dict[str, Any] = Field(default_factory=dict)
    trust_promotion: dict[str, Any] = Field(default_factory=dict)


class PolicyOut(BaseModel):
    version: int
    base_version: str
    document: dict[str, Any]
    summary: str
    effective: dict[str, Any]
    updated_by: str | None = None
    updated_at: dt.datetime | None = None


class PolicyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document: PolicyDocument
    summary: str = Field(min_length=1, max_length=500)
    expected_version: int | None = None


class CampaignCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    suite: str = Field(min_length=1, max_length=200)
    profiles: list[str] = Field(min_length=1, max_length=8)
    budget_cap_usd: float = Field(gt=0, le=10_000)


class CampaignOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    suite: str
    profiles: list[str]
    budget_cap_usd: float
    status: str
    run_id: str | None = None
    result: dict[str, Any] | None = None
    created_by: str
    created_at: dt.datetime


class CampaignRunOut(BaseModel):
    campaign: CampaignOut
    comparison: dict[str, Any]
    promotion_suggestions: list[dict[str, Any]] = Field(default_factory=list)
    note: str


class NotificationRuleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    event: str = Field(default="*", max_length=80)
    repo_id: str | None = None
    severity: str | None = Field(default=None, max_length=16)
    channel: Literal["browser", "slack", "linear", "email"]
    target: str = Field(default="", max_length=500)
    quiet_start: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    quiet_end: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    digest: bool = False
    enabled: bool = True


class NotificationRuleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    event: str | None = Field(default=None, max_length=80)
    repo_id: str | None = None
    severity: str | None = Field(default=None, max_length=16)
    target: str | None = Field(default=None, max_length=500)
    quiet_start: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    quiet_end: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    digest: bool | None = None
    enabled: bool | None = None


class NotificationRuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    owner: str
    name: str
    event: str
    repo_id: str | None
    severity: str | None
    channel: str
    target: str
    quiet_start: str | None
    quiet_end: str | None
    digest: bool
    enabled: bool
    created_at: dt.datetime


class NotificationTestOut(BaseModel):
    ok: bool
    channel: str
    status: str
    delivery_id: str
    message: str


class SavedViewCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    scope: Literal["board", "audit"] = "board"
    filters: dict[str, Any] = Field(default_factory=dict)


class SavedViewOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    owner: str
    name: str
    scope: str
    filters: dict[str, Any]
    created_at: dt.datetime


class BulkActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket_ids: list[str] = Field(min_length=1, max_length=100)
    to: TicketState
    reason: str = Field(min_length=1, max_length=2000)


class BulkResultItem(BaseModel):
    ticket_id: str
    ok: bool
    status: str | None = None
    reason: str | None = None


class BulkActionOut(BaseModel):
    applied: int
    skipped: int
    results: list[BulkResultItem]


class AssistantQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=3, max_length=1000)


class AssistantCitation(BaseModel):
    kind: str
    ref: str
    quote: str


class AssistantAnswer(BaseModel):
    answer: str
    citations: list[AssistantCitation]
    provenance: str
    cost_usd: float
    interaction_id: str


class EvidenceExportOut(BaseModel):
    ticket_id: str
    exported_at: dt.datetime
    redactions: int
    packet: dict[str, Any]


class RetentionOut(BaseModel):
    audit_days: int
    blob_days: int
    eval_days: int
    deleted_blobs: int
    deleted_eval_cases: int
    audit_rows_preserved: bool = True
