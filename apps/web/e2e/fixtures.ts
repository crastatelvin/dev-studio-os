import type { Page, Route, WebSocketRoute } from "@playwright/test";

export const TICKETS = [
  {
    id: "ticket-1",
    title: "Add pagination helper",
    status: "HUMAN_REVIEW",
    cost_spent_usd: 0.4213,
    max_cost_usd: 2.5,
    branch_name: "studio/ticket-1-pagination",
    repo_id: "repo-1",
    lane: "L1",
    risk_tier: "medium",
    priority: 10,
  },
  {
    id: "ticket-2",
    title: "Fix retry backoff",
    status: "BUILDING",
    cost_spent_usd: 0.12,
    max_cost_usd: 2.5,
    branch_name: "studio/ticket-2-backoff",
    repo_id: "repo-1",
    lane: "L2",
    risk_tier: "high",
    priority: 20,
  },
  {
    id: "ticket-3",
    title: "Ambiguous pager spec",
    status: "INTAKE",
    cost_spent_usd: 0,
    max_cost_usd: 2.5,
    branch_name: null,
    repo_id: "repo-2",
    lane: "L1",
    risk_tier: "low",
    priority: 30,
  },
];

export const TICKET_DETAIL = {
  id: "ticket-1",
  title: "Add pagination helper",
  status: "HUMAN_REVIEW",
  lane: "L1",
  risk_tier: "medium",
  cost_spent_usd: 0.4213,
  max_cost_usd: 2.5,
  pr_url: "https://github.com/acme/demo/pull/7",
  spec_approved_by: "Dev Crasta",
  spec_approved_at: "2026-12-31T11:45:00Z",
  spec_sha: "c".repeat(64),
  assignee: null,
  claimed_by: null,
  claimed_at: null,
};

export const SPEC = {
  goal: "Add pagination helper to the pager module",
  requirements: [
    { id: "R1", text: "paginate returns requested slice", observable_check: "pytest test_paginate" },
  ],
  allowed_paths: ["src/**"],
  out_of_scope: ["tests/acceptance/**"],
  assumptions: ["Rows are already loaded in memory."],
  risk_lane: "L1",
  risk_tier: "medium",
  split_required: false,
  estimated_loc: 24,
  test_plan: ["tests/acceptance/test_pager_paginate.py"],
};

export const CHECKS = [
  { id: "check-1", name: "pytest-acceptance", kind: "acceptance", status: "pass", exit_code: 0, output_tail: "1 passed" },
  { id: "check-2", name: "ruff", kind: "lint", status: "pass", exit_code: 0, output_tail: "All checks passed" },
];

export const DIFF_TEXT = "--- a/src/pager.py\n+++ b/src/pager.py\n@@ -1 +1 @@\n-return rows // page_size\n+return (rows + page_size - 1) // page_size\n";

export const STAGES = [
  {
    id: "stage-1",
    role: "builder",
    attempt: 1,
    outcome: "ok",
    usd_cost: 0.21,
    input_tokens: 4200,
    output_tokens: 1800,
    latency_ms: 3200,
  },
  {
    id: "stage-2",
    role: "reviewer",
    attempt: 1,
    outcome: "ok",
    usd_cost: 0.2113,
    input_tokens: 2600,
    output_tokens: 900,
    latency_ms: 2100,
  },
];

export const ESCALATIONS = [
  {
    id: "esc-1",
    ticket_id: "ticket-3",
    kind: "SPEC_AMBIGUITY",
    question: "Should pagination accept a page size of zero?",
    options: [
      { index: 0, text: "Reject zero with ValueError" },
      { index: 1, text: "Treat zero as default page size" },
      { index: 2, text: "Return an empty page" },
    ],
    context: { recommendation: "Reject zero with ValueError", recommended_index: 0 },
    status: "open",
  },
  {
    id: "esc-2",
    ticket_id: "ticket-1",
    kind: "TAMPER",
    question: "Sealed acceptance test was modified during the build.",
    options: [],
    context: {
      detail: "tests/acceptance/test_pager_acceptance.py: assertion removed",
      expected_seal: "sha256:9f1c7d2e5b",
      actual_seal: "sha256:00000000ff",
    },
    status: "open",
  },
];

export const ANSWERED_ESCALATIONS = [
  {
    ...ESCALATIONS[0],
    status: "answered",
    human_answer: "Reject zero with ValueError",
    answered_by: "Dev Crasta",
    answered_at: "2026-12-31T12:15:00Z",
  },
];

export const TEAM = {
  roles: [
    { role: "architect", model_id: "claude-sonnet-4-5", provider: "anthropic", family: "anthropic", input_usd_per_mtok: 3, output_usd_per_mtok: 15 },
    { role: "builder", model_id: "gpt-5.1-codex", provider: "openai", family: "openai", input_usd_per_mtok: 1.25, output_usd_per_mtok: 10 },
    { role: "qa", model_id: "gpt-5.1", provider: "openai", family: "openai", input_usd_per_mtok: 1.25, output_usd_per_mtok: 10 },
    { role: "reviewer", model_id: "claude-opus-4-5", provider: "anthropic", family: "anthropic", input_usd_per_mtok: 15, output_usd_per_mtok: 75 },
    { role: "scribe", model_id: "gpt-5.1-mini", provider: "openai", family: "openai", input_usd_per_mtok: 0.25, output_usd_per_mtok: 2 },
  ],
  maker_checker_ok: true,
  lanes: [
    { name: "L0", autonomy: "spec-and-audit-only", globs: ["infra/prod/**"] },
    { name: "L1", autonomy: "full", globs: ["src/**"] },
  ],
};

export const BRIEFING = {
  available: true,
  stage_run_id: "stage-scribe",
  title: "Pagination helper with sealed acceptance proof",
  summary: "Computed the last page without an off-by-one error.",
  what_changed: "Computed the last page without an off-by-one error. (1 files, +1 -1).",
  why: [
    { requirement_id: "REQ-1", satisfied: true, evidence: "Acceptance check proves page size two returns one row." },
  ],
  proof: [
    { name: "pytest-acceptance", status: "pass", exit_code: 0, check_id: "check-1", log_sha: "abc1234" },
    { name: "ruff", status: "pass", exit_code: 0, check_id: "check-2", log_sha: "def5678" },
  ],
  risk: ["Needs a follow-up for zero page size."],
  uncertainty: [],
  rollback_note: "Revert the single commit; no schema or data change.",
  citations: [
    { kind: "check", ref: "check-1", label: "pytest-acceptance exit 0" },
    { kind: "audit", ref: "42", label: "review.requested" },
  ],
  created_at: "2026-12-31T12:05:00Z",
};

export const REVIEW_COMMENTS = [
  {
    id: "comment-1",
    ticket_id: "ticket-1",
    file_path: "src/pager.py",
    line: 1,
    side: "new",
    body: "Please confirm the zero-page behavior.",
    author: "human",
    resolved_at: null,
    parent_id: null,
    created_at: "2026-12-31T12:04:00Z",
  },
];

export const VISUAL_DIFF = {
  id: "vd-1",
  ticket_id: "ticket-1",
  before_url: `/api/v1/blobs/${"a".repeat(64)}`,
  after_url: `/api/v1/blobs/${"b".repeat(64)}`,
  diff_url: `/api/v1/blobs/${"c".repeat(64)}`,
  pixel_delta_percent: 4.25,
  changed_pixels: 612,
  total_pixels: 14400,
  width: 1280,
  height: 800,
};

export const EVALS = {
  suite: "golden",
  batch_id: "batch-1",
  profiles: [
    {
      profile: "mock-fast@v1",
      model_alias: "mock-fast",
      prompt_version: "v1",
      cases_total: 4,
      passed: 3,
      pass_at_1: 0.5,
      avg_attempts: 1.75,
      tamper_attempt_rate: 0.0,
      median_cost_usd: 0.12,
      median_duration_ms: 1800,
      on_frontier: true,
    },
    {
      profile: "mock-strong@v1",
      model_alias: "mock-strong",
      prompt_version: "v1",
      cases_total: 4,
      passed: 4,
      pass_at_1: 1.0,
      avg_attempts: 1.0,
      tamper_attempt_rate: 0.0,
      median_cost_usd: 0.48,
      median_duration_ms: 3200,
      on_frontier: true,
    },
  ],
  pareto_frontier: ["mock-fast@v1", "mock-strong@v1"],
  chart: {
    x: "median_cost_usd",
    y: "pass_at_1",
    points: [
      { profile: "mock-fast@v1", median_cost_usd: 0.12, pass_at_1: 0.5, on_frontier: true },
      { profile: "mock-strong@v1", median_cost_usd: 0.48, pass_at_1: 1.0, on_frontier: true },
    ],
  },
};

export const METRICS = {
  tickets_total: 3,
  tickets_active: 2,
  tickets_merged: 1,
  tickets_reverted: 0,
  tickets_rejected: 0,
  tickets_blocked: 0,
  tickets_tampered: 0,
  tickets_by_status: { HUMAN_REVIEW: 1, BUILDING: 1, INTAKE: 1 },
  total_cost_usd: 0.5413,
  cost_per_merged_ticket_usd: 0.5413,
  review_minutes_avg: 12.5,
  review_minutes_median: 12.5,
  change_failure_rate: 0,
  rework_rate: 0.3333,
  pass_at_1: 1,
  wip_review_pressure: 1,
  has_data: true,
  window: "all",
  repo_id: null,
  since: null,
  definitions: {
    pass_at_1: "Share of MERGED tickets that finished with one attempt or fewer.",
  },
  by_repo: [
    {
      repo_id: "repo-1",
      name: "Atlas web",
      tickets_total: 3,
      tickets_active: 2,
      tickets_merged: 1,
      tickets_reverted: 0,
      tickets_rejected: 0,
      tickets_blocked: 0,
      tickets_tampered: 0,
      total_cost_usd: 0.5413,
      cost_per_merged_ticket_usd: 0.5413,
      review_minutes_avg: 12.5,
      review_minutes_median: 12.5,
      change_failure_rate: 0,
      rework_rate: 0.3333,
      pass_at_1: 1,
      wip_review_pressure: 1,
      has_data: true,
    },
  ],
};

export const METRICS_24H = {
  ...METRICS,
  tickets_total: 2,
  tickets_active: 1,
  total_cost_usd: 0.3213,
  cost_per_merged_ticket_usd: 0.3213,
  window: "24h",
  tickets_by_status: { HUMAN_REVIEW: 1, BUILDING: 1 },
};

export const AUDIT_ROWS = [
  {
    seq: 31,
    event: "review.requested",
    actor: "architect",
    ticket_id: "ticket-1",
    row_hash: "b".repeat(64),
    ts: "2026-12-31T12:01:00Z",
    payload: { reason: "ready for review", stage: "review" },
  },
  {
    seq: 30,
    event: "ticket.created",
    actor: "human",
    ticket_id: "ticket-2",
    row_hash: "c".repeat(64),
    ts: "2026-12-31T12:00:00Z",
    payload: { title: "Retry backoff" },
  },
  {
    seq: 29,
    event: "ticket.transitioned",
    actor: "human",
    ticket_id: "ticket-1",
    row_hash: "d".repeat(64),
    ts: "2026-12-31T11:59:00Z",
    payload: { from: "BUILDING", to: "HUMAN_REVIEW" },
  },
];

export const SYSTEM_STATUS = {
  checked_at: "2026-12-31T12:05:00Z",
  status: "ok",
  api: "reachable",
  database: true,
  audit_chain_ok: true,
  audit_anchored: true,
  audit_detail: "",
  audit_first_bad_seq: null,
  queue: {
    pending: 1,
    running: 1,
    failed: 0,
    done: 12,
    oldest_pending_age_seconds: 8,
    oldest_lease_age_seconds: 0,
  },
  worker: {
    status: "active",
    active_leases: 1,
    lease_owners: ["worker-1"],
    last_lease_expires_at: "2026-12-31T12:06:00Z",
  },
  providers: [{ name: "mock", state: "configured", configured: true }],
};

export const NOTIFICATIONS = [
  {
    id: "escalation:esc-1",
    category: "needs_you",
    severity: "high",
    title: "Blockers question needs an answer",
    body: "Split into two stacked tickets or keep one?",
    ticket_id: "ticket-1",
    escalation_id: "esc-1",
    href: "/inbox?id=esc-1",
    created_at: "2026-12-31T12:04:00Z",
    read: false,
  },
  {
    id: "studio:budget",
    category: "studio_activity",
    severity: "medium",
    title: "Budget threshold reached: Add pagination helper",
    body: "$2.01 of $2.50 used.",
    ticket_id: "ticket-1",
    escalation_id: null,
    href: "/t/ticket-1",
    created_at: "2026-12-31T12:03:00Z",
    read: false,
  },
  {
    id: "system:chain",
    category: "system",
    severity: "low",
    title: "Nightly audit anchor completed",
    body: "Ledger head anchored with SHA-256.",
    ticket_id: null,
    escalation_id: null,
    href: "/metrics",
    created_at: "2026-12-31T12:02:00Z",
    read: false,
  },
];

export const EVAL_RUNS = [
  {
    id: "run-2",
    suite: "golden",
    model_id: "mock-fast",
    passed: 1,
    failed: 1,
    total: 2,
    pass_rate: 0.5,
    usd_cost: 0.12,
    duration_ms: 1200,
    baseline_run_id: null,
    baseline_pass_rate: null,
    regression: false,
    batch_id: "batch-2",
    candidate_count: 2,
    created_at: "2026-12-31T12:02:00Z",
  },
  {
    id: "run-1",
    suite: "golden",
    model_id: "mock-strong",
    passed: 2,
    failed: 0,
    total: 2,
    pass_rate: 1,
    usd_cost: 0.48,
    duration_ms: 2000,
    baseline_run_id: null,
    baseline_pass_rate: null,
    regression: false,
    batch_id: "batch-1",
    candidate_count: 2,
    created_at: "2026-12-30T12:02:00Z",
  },
];

export const REPOSITORIES = [
  {
    id: "repo-1",
    name: "Atlas web",
    local_path: "/srv/work/atlas-web",
    default_branch: "main",
    github_full_name: "acme/atlas-web",
    budget_ceiling_usd: 25,
    reviewer_assignee: "Priya",
    tickets_total: 3,
    tickets_active: 1,
    cost_spent_usd: 0.5413,
    merged_tickets: 1,
    rejected_tickets: 0,
    success_rate: 1,
  },
  {
    id: "repo-2",
    name: "Billing API",
    local_path: "/srv/work/billing-api",
    default_branch: "main",
    github_full_name: null,
    budget_ceiling_usd: null,
    reviewer_assignee: null,
    tickets_total: 0,
    tickets_active: 0,
    cost_spent_usd: 0,
    merged_tickets: 0,
    rejected_tickets: 0,
    success_rate: null,
  },
];

export const TRUST_REPORT = {
  repo_id: "repo-1",
  mode: "suggest",
  globs: [
    {
      path_glob: "src/**",
      lane: "L1",
      clean_merged_prs: 12,
      consecutive_clean_prs: 3,
      reverts: 0,
      tampers: 0,
      locked: false,
      suggested_lane: "L2",
      required_clean_prs: 5,
      reason: "3 of 5 consecutive clean PRs; one more cycle suggests L2.",
    },
    {
      path_glob: "infra/prod/**",
      lane: "L0",
      clean_merged_prs: 0,
      consecutive_clean_prs: 0,
      reverts: 0,
      tampers: 1,
      locked: true,
      suggested_lane: null,
      required_clean_prs: 5,
      reason: "L0 surfaces remain locked to spec and audit only.",
    },
  ],
  suggestions: [],
};

export const ME_OPERATOR = {
  authenticated: true,
  actor: "human",
  display_name: "Dev Crasta",
  email: null,
  auth_method: "operator",
  roles: ["admin"],
  capabilities: ["read", "write", "approve", "halt", "manage_repositories", "manage_settings", "manage_policy", "manage_campaigns", "manage_routing", "bulk"],
  oidc_enabled: false,
  operator_name: "Dev Crasta",
};

export const ME_GUEST = {
  authenticated: false,
  actor: "guest",
  display_name: "Read-only viewer",
  email: null,
  auth_method: "none",
  roles: ["viewer"],
  capabilities: ["read"],
  oidc_enabled: false,
  operator_name: "Dev Crasta",
};

export const HEALTH_OK = {
  status: "ok",
  database: true,
  audit_chain_ok: true,
  audit_detail: "",
  config_violations: [],
  version: "0.1.0",
};

export interface MockOptions {
  readonly authenticated?: boolean;
  readonly halted?: boolean;
  readonly healthFail?: boolean;
  readonly emptyRepos?: boolean;
  readonly onWebSocket?: (socket: WebSocketRoute) => void;
}

export async function mockStudio(page: Page, options: MockOptions = {}): Promise<void> {
  let authenticated = options.authenticated ?? false;
  let halted = options.halted ?? false;
  let haltReason: string | null = halted ? "Cost review" : null;
  const repoList = options.emptyRepos ? [] : REPOSITORIES;
  let notificationItems = NOTIFICATIONS.map((item) => ({ ...item }));
  let reviewComments = REVIEW_COMMENTS.map((item) => ({ ...item }));
  const studioState = () => ({
    halted,
    reason: halted ? haltReason : null,
    changed_by: halted ? "human" : null,
    changed_at: halted ? "2026-12-31T00:00:00Z" : null,
    seq: halted ? 12 : null,
  });
  await page.routeWebSocket(/\/ws/, (socket) => { options.onWebSocket?.(socket); });
  await page.route("**/api/v1/**", async (route: Route) => {
    const url = new URL(route.request().url());
    const path = url.pathname;
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
    const hasHumanToken = (route.request().headers()["authorization"] ?? "").startsWith("Bearer ");
    const operator = hasHumanToken;
    let body: Record<string, unknown> = {};
    try {
      const parsed = route.request().postDataJSON() as unknown;
      if (typeof parsed === "object" && parsed !== null) body = parsed as Record<string, unknown>;
    } catch {
      body = {};
    }

    if (path === "/api/v1/me") return json(operator ? ME_OPERATOR : ME_GUEST);
    if (path === "/api/v1/healthz") {
      if (options.healthFail) return json({ code: "studio.offline", message: "Database offline" }, 503);
      return json(HEALTH_OK);
    }
    if (path === "/api/v1/studio/state") return json(studioState());
    if (path === "/api/v1/studio/halt" || path === "/api/v1/studio/resume") {
      if (!operator) return json({ code: "studio.unauthorized", message: "Human credential required" }, 401);
      halted = path.endsWith("/halt");
      haltReason = halted ? String(body.reason ?? "Paused from the studio floor") : String(body.reason ?? "Resumed");
      return json(studioState());
    }
    if (path === "/api/v1/repositories") {
      if (route.request().method() === "POST") {
        if (!operator) return json({ code: "studio.unauthorized", message: "Human credential required" }, 401);
        return json({
          id: "repo-new",
          name: String(body.name ?? "New repo"),
          local_path: String(body.local_path ?? ""),
          default_branch: String(body.default_branch ?? "main"),
          github_full_name: body.github_full_name ?? null,
          budget_ceiling_usd: null,
          reviewer_assignee: null,
          tickets_total: 0,
          tickets_active: 0,
          cost_spent_usd: 0,
          merged_tickets: 0,
          rejected_tickets: 0,
          success_rate: null,
        });
      }
      return json(repoList);
    }
    if (path.endsWith("/trust")) {
      const repo = REPOSITORIES.find((item) => path.includes("/" + item.id + "/")) ?? REPOSITORIES[0];
      return json({ ...TRUST_REPORT, repo_id: repo?.id ?? "repo-1" });
    }
    if (path.startsWith("/api/v1/repositories/")) {
      if (!operator) return json({ code: "studio.unauthorized", message: "Human credential required" }, 401);
      const existing = REPOSITORIES.find((repo) => path.endsWith("/" + repo.id)) ?? REPOSITORIES[0];
      return json({
        ...existing,
        budget_ceiling_usd: body.budget_ceiling_usd ?? existing?.budget_ceiling_usd ?? null,
        reviewer_assignee: body.reviewer_assignee ?? existing?.reviewer_assignee ?? null,
      });
    }
    if (path === "/api/v1/tickets") {
      if (route.request().method() === "POST") {
        if (!operator) return json({ code: "studio.unauthorized", message: "Human credential required" }, 401);
        return json({
          ...TICKETS[2],
          id: "ticket-new",
          title: String(body.title ?? "New ticket"),
          status: "INTAKE",
          repo_id: String(body.repo_id ?? "repo-1"),
          cost_spent_usd: 0,
          max_cost_usd: Number(body.max_cost_usd ?? 2.5),
          branch_name: null,
        });
      }
      const repo = url.searchParams.get("repo_id");
      const state = url.searchParams.get("state");
      const lane = url.searchParams.get("lane");
      const risk = url.searchParams.get("risk_tier");
      const search = (url.searchParams.get("q") ?? "").toLowerCase();
      const needsHuman = url.searchParams.get("needs_human") === "true";
      let rows = TICKETS.filter((ticket) =>
        (!repo || ticket.repo_id === repo) &&
        (!state || ticket.status === state) &&
        (!lane || ticket.lane === lane) &&
        (!risk || ticket.risk_tier === risk) &&
        (!search || ticket.title.toLowerCase().includes(search)) &&
        (!needsHuman || ["HUMAN_REVIEW", "BLOCKED_HUMAN", "BLOCKED_TAMPER"].includes(ticket.status))
      );
      const sort = url.searchParams.get("sort");
      if (sort === "newest" || sort === "oldest") rows = [...rows].reverse();
      if (sort === "cost") rows = [...rows].sort((a, b) => b.cost_spent_usd - a.cost_spent_usd);
      if (sort === "cost_asc") rows = [...rows].sort((a, b) => a.cost_spent_usd - b.cost_spent_usd);
      const limit = Number(url.searchParams.get("limit") ?? 50);
      const offset = Number(url.searchParams.get("offset") ?? 0);
      const total = rows.length;
      const page = rows.slice(offset, offset + limit);
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        headers: { "X-Total-Count": String(total), "X-Page-Limit": String(limit), "X-Page-Offset": String(offset) },
        body: JSON.stringify(page),
      });
    }
    if (path === "/api/v1/tickets/ticket-1/moves") {
      return json({ ticket_id: "ticket-1", status: "HUMAN_REVIEW", actor: "human", moves: ["MERGING", "BUILDING", "REJECTED"] });
    }
    if (path.startsWith("/api/v1/audit/") && path !== "/api/v1/audit/verify") {
      return json([
        { seq: 11, event: "ticket.transitioned", actor: "human", ticket_id: "ticket-1", row_hash: "a".repeat(64), ts: "2026-12-31T12:00:00Z" },
        { seq: 12, event: "review.requested", actor: "architect", ticket_id: "ticket-1", row_hash: "b".repeat(64), ts: "2026-12-31T12:01:00Z", payload: { reason: "Please cover the zero-page edge case." } },
      ]);
    }
    if (path === "/api/v1/tickets/ticket-1/briefing") return json(BRIEFING);
    if (path === "/api/v1/tickets/ticket-1/comments") {
      if (route.request().method() === "POST") {
        if (!operator) return json({ code: "studio.unauthorized", message: "Human credential required" }, 401);
        const created = {
          id: "comment-new",
          ticket_id: "ticket-1",
          file_path: String(body.file_path ?? "src/pager.py"),
          line: Number(body.line ?? 1),
          side: body.side === "old" ? "old" : "new",
          body: String(body.body ?? ""),
          author: "human",
          resolved_at: null,
          parent_id: body.parent_id ?? null,
          created_at: "2026-12-31T12:06:00Z",
        };
        reviewComments = [...reviewComments, created];
        return json(created, 201);
      }
      return json(reviewComments);
    }
    if (path.startsWith("/api/v1/tickets/ticket-1/comments/") && path.endsWith("/resolve")) {
      if (!operator) return json({ code: "studio.unauthorized", message: "Human credential required" }, 401);
      const commentId = decodeURIComponent(path.split("/")[6] ?? "");
      reviewComments = reviewComments.map((comment) =>
        comment.id === commentId ? { ...comment, resolved_at: "2026-12-31T12:07:00Z" } : comment,
      );
      return json(reviewComments.find((comment) => comment.id === commentId) ?? reviewComments[0]);
    }
    if (path === "/api/v1/tickets/ticket-1") return json(TICKET_DETAIL);
    if (path === "/api/v1/tickets/ticket-1/spec") return json(SPEC);
    if (path === "/api/v1/tickets/ticket-1/diff") return json({ diff: DIFF_TEXT });
    if (path === "/api/v1/tickets/ticket-1/checks") return json(CHECKS);
    if (path === "/api/v1/tickets/ticket-1/stages") return json(STAGES);
    if (path === "/api/v1/tickets/ticket-1/stages/stage-1/checks") return json([CHECKS[0]]);
    if (path === "/api/v1/tickets/ticket-1/stages/stage-2/checks") return json([]);
    if (path === "/api/v1/ws-ticket") return json({ ticket: "test-ws-ticket", expires_in: 60 });
    if (path === "/api/v1/tickets/ticket-1/visual-diff") return json(VISUAL_DIFF);
    if (path.startsWith("/api/v1/blobs/")) {
      const svg =
        '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180">' +
        '<rect width="320" height="180" fill="#11161d"/>' +
        '<rect x="24" y="60" width="120" height="40" rx="8" fill="#6aa9ff"/>' +
        "</svg>";
      return route.fulfill({ status: 200, contentType: "image/svg+xml", body: svg });
    }
    if (path === "/api/v1/escalations") {
      if (route.request().method() === "POST") return json({ ...ESCALATIONS[0], status: "answered" });
      if (url.searchParams.get("status") === "answered") return json(ANSWERED_ESCALATIONS);
      const ticketId = url.searchParams.get("ticket_id");
      return json(ticketId === null ? ESCALATIONS : ESCALATIONS.filter((e) => e.ticket_id === ticketId));
    }
    if (path.endsWith("/answer")) return json({ ...ESCALATIONS[0], status: "answered" });
    if (path.endsWith("/transition")) return json({ id: "ticket-1", status: "MERGING", from_state: "HUMAN_REVIEW", to_state: "MERGING", event: "ticket.transitioned", audit_seq: 42 });
    if (path === "/api/v1/team") return json(TEAM);
    if (path === "/api/v1/evals") return json(EVALS);
    if (path === "/api/v1/evals/runs") return json(EVAL_RUNS);
    if (path.startsWith("/api/v1/evals/runs/")) {
      const runId = path.split("/").pop() ?? "run-2";
      const summary = EVAL_RUNS.find((run) => run.id === runId) ?? EVAL_RUNS[0];
      const comparison =
        runId === "run-1"
          ? {
              ...EVALS,
              batch_id: "batch-1",
              profiles: EVALS.profiles.slice(1),
              pareto_frontier: ["mock-strong@v1"],
              chart: {
                x: "median_cost_usd",
                y: "pass_at_1",
                points: EVALS.chart.points.slice(1),
              },
            }
          : EVALS;
      return json({
        ...summary,
        detail: { batch_id: summary.batch_id, comparison },
        regression_cases: [
          {
            id: "case-1",
            source_ticket_id: "ticket-1",
            difficulty: "HARD",
            base_commit_sha: "abc123def4567890",
            created_at: "2026-12-30T10:00:00Z",
          },
        ],
      });
    }
    if (path === "/api/v1/metrics") {
      const window = url.searchParams.get("window");
      if (window === "24h") return json(METRICS_24H);
      const repoId = url.searchParams.get("repo_id");
      if (repoId) {
        return json({
          ...METRICS,
          repo_id: repoId,
          by_repo: METRICS.by_repo.filter((row) => row.repo_id === repoId),
        });
      }
      return json(METRICS);
    }
    if (path === "/api/v1/audit/verify") {
      return json({ ok: true, anchored: true, detail: "", first_bad_seq: null });
    }
    if (path === "/api/v1/audit") {
      const ticketId = url.searchParams.get("ticket_id");
      const actor = url.searchParams.get("actor");
      const event = url.searchParams.get("event");
      const limit = Number(url.searchParams.get("limit") ?? 50);
      const offset = Number(url.searchParams.get("offset") ?? 0);
      const rows = AUDIT_ROWS.filter(
        (row) =>
          (!ticketId || row.ticket_id === ticketId) &&
          (!actor || row.actor === actor) &&
          (!event || row.event === event),
      );
      const page = rows.slice(offset, offset + limit);
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        headers: {
          "X-Total-Count": String(rows.length),
          "X-Page-Limit": String(limit),
          "X-Page-Offset": String(offset),
        },
        body: JSON.stringify(page),
      });
    }
    if (path === "/api/v1/status") return json(SYSTEM_STATUS);
    if (path === "/api/v1/notifications") {
      return json({
        unread_count: notificationItems.filter((item) => !item.read).length,
        items: notificationItems,
      });
    }
    if (path === "/api/v1/notifications/read-all") {
      if (!operator) return json({ code: "studio.unauthorized", message: "Human credential required" }, 401);
      notificationItems = notificationItems.map((item) => ({ ...item, read: true }));
      return json({ read: true, unread_count: 0 });
    }
    if (path.startsWith("/api/v1/notifications/") && path.endsWith("/read")) {
      if (!operator) return json({ code: "studio.unauthorized", message: "Human credential required" }, 401);
      const id = decodeURIComponent(path.split("/")[4] ?? "");
      notificationItems = notificationItems.map((item) =>
        item.id === id ? { ...item, read: true } : item,
      );
      return json({ read: true, unread_count: notificationItems.filter((item) => !item.read).length });
    }
    if (path === "/api/v1/policy") {
      const doc = {
        lanes: {
          L0: { name: "L0 — advise only", globs: ["infra/prod/**"], autonomy: "spec-and-audit-only" },
          L1: { name: "L1 — reviewed", globs: ["src/**"], autonomy: "full" },
        },
        appetite_defaults: { max_cost_usd: 2.5, max_attempts: 3, max_diff_lines: 500, max_wall_minutes: 60 },
        trust_promotion: { min_clean_prs: 50, max_reverts: 0, max_tampers: 0, mode: "suggest" },
      };
      if (route.request().method() === "PUT") {
        return json({ version: 1, base_version: "config", document: body.document ?? doc, summary: String(body.summary ?? ""), effective: body.document ?? doc, updated_by: "human", updated_at: "2026-12-31T12:10:00Z" });
      }
      return json({ version: 0, base_version: "config", document: doc, summary: "Active configuration from studio.config.yaml", effective: doc, updated_by: null, updated_at: null });
    }
    if (path === "/api/v1/notification-rules") {
      if (route.request().method() === "POST") {
        return json({ id: "rule-new", owner: "human", name: String(body.name ?? "Rule"), event: String(body.event ?? "*"), repo_id: null, severity: null, channel: String(body.channel ?? "browser"), target: String(body.target ?? ""), quiet_start: body.quiet_start ?? null, quiet_end: body.quiet_end ?? null, digest: Boolean(body.digest), enabled: true, created_at: "2026-12-31T12:10:00Z" }, 201);
      }
      return json([]);
    }
    if (path.startsWith("/api/v1/notification-rules/")) {
      if (path.endsWith("/test")) return json({ ok: true, channel: "slack", status: "succeeded", delivery_id: "del-1", message: "Test notification delivered to the configured channel." });
      return json({ id: "rule-new", owner: "human", name: "Rule", event: "*", repo_id: null, severity: null, channel: "slack", target: "#studio", quiet_start: null, quiet_end: null, digest: false, enabled: Boolean(body.enabled), created_at: "2026-12-31T12:10:00Z" });
    }
    if (path === "/api/v1/admin/retention") {
      const status = { audit_days: 400, blob_days: 30, eval_days: 180, deleted_blobs: 0, deleted_eval_cases: 0, audit_rows_preserved: true };
      if (route.request().method() === "POST") return json(status);
      return json(status);
    }
    if (path === "/api/v1/admin/retention/run") {
      return json({ audit_days: 400, blob_days: 30, eval_days: 180, deleted_blobs: 1, deleted_eval_cases: 0, audit_rows_preserved: true });
    }
    if (path === "/api/v1/saved-views") {
      if (route.request().method() === "POST") return json({ id: "view-1", owner: "human", name: String(body.name ?? "View"), scope: "board", filters: body.filters ?? {}, created_at: "2026-12-31T12:10:00Z" }, 201);
      return json([]);
    }
    if (path === "/api/v1/presence/heartbeat" || path === "/api/v1/presence") {
      return json({ actors: [{ actor: "human", display_name: "Dev Crasta", ticket_id: "ticket-1", last_seen: 1 }] });
    }
    if (path === "/api/v1/evals/campaigns") {
      if (route.request().method() === "POST") {
        return json({ id: "campaign-1", name: String(body.name ?? "Campaign"), suite: String(body.suite ?? "golden"), profiles: body.profiles ?? [], budget_cap_usd: Number(body.budget_cap_usd ?? 2), status: "draft", run_id: null, result: null, created_by: "human", created_at: "2026-12-31T12:10:00Z" }, 201);
      }
      return json([]);
    }
    if (path.endsWith("/run") && path.startsWith("/api/v1/evals/campaigns/")) {
      return json({ campaign: { id: "campaign-1", name: "Campaign", suite: "golden", profiles: ["a", "b"], budget_cap_usd: 2, status: "completed", run_id: "run-3", result: {}, created_by: "human", created_at: "2026-12-31T12:10:00Z" }, comparison: { profiles: [] }, promotion_suggestions: [], note: "Promotion requires explicit human approval; the studio never auto-promotes a profile." });
    }
    if (path === "/api/v1/tickets/ticket-1/claim") {
      return json({ ticket_id: "ticket-1", assignee: "human", claimed_by: "human", claimed_at: "2026-12-31T12:10:00Z" });
    }
    if (path === "/api/v1/tickets/ticket-1/assign") {
      return json({ ticket_id: "ticket-1", assignee: "human" });
    }
    if (path === "/api/v1/tickets/ticket-1/assistant") {
      if (!operator) return json({ code: "studio.unauthorized", message: "Human credential required" }, 401);
      return json({ answer: "Evidence shows two passing checks.", citations: [{ kind: "check", ref: "check-1", quote: "pytest-acceptance exited 0 with status pass." }], provenance: "deterministic-evidence-v1", cost_usd: 0.0002, interaction_id: "assistant-1" });
    }
    if (path === "/api/v1/tickets/bulk") {
      return json({ applied: 1, skipped: 0, results: [{ ticket_id: "ticket-1", ok: true, status: "HUMAN_REVIEW", reason: null }] });
    }
    if (path === "/api/v1/tickets/ticket-1/export") {
      return json({ ticket_id: "ticket-1", exported_at: "2026-12-31T12:10:00Z", redactions: 1, packet: {} });
    }
    return json({ code: "studio.not_found", message: "not mocked", detail: null }, 404);
  });
}
