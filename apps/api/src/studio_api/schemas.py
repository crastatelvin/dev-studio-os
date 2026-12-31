"""Request/response models for the control plane.

These are deliberately separate from the ORM models. Serialising ORM rows directly
would make the API contract an accidental projection of the database schema, so any
column added -- including internal fields like ``last_error_text`` that may contain
model output -- would silently become public.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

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


class MetricsOut(BaseModel):
    """Cheap, real cockpit metrics: tickets by status and total recorded spend."""

    tickets_total: int
    tickets_by_status: dict[str, int]
    total_cost_usd: float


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
