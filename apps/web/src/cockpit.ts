/** Screen 2 — Spec-to-PR Review Cockpit at /t/:id (D-3.5): spec, locked tests, evidence. */

import { apiFetch } from "./lib/api";
import { fetchTicketAudit, type AuditRow } from "./lib/audit";
import { transitionTicket } from "./lib/tickets";

export interface TicketDetail {
  readonly id: string;
  readonly repo_id?: string;
  readonly title: string;
  readonly status: string;
  readonly lane: string;
  readonly risk_tier: string;
  readonly cost_spent_usd: number;
  readonly max_cost_usd: number;
  readonly max_diff_lines?: number;
  readonly pr_url?: string | null;
  readonly blocked_reason?: string | null;
  readonly spec_approved_by?: string | null;
  readonly spec_approved_at?: string | null;
  readonly spec_sha?: string | null;
  readonly assignee?: string | null;
  readonly claimed_by?: string | null;
  readonly claimed_at?: string | null;
}

export interface StageRow {
  readonly id: string;
  readonly role: string;
  readonly attempt: number;
  readonly outcome: string;
  readonly model_id?: string | null;
  readonly usd_cost: number | string;
  readonly input_tokens: number;
  readonly output_tokens: number;
  readonly latency_ms: number;
  readonly started_at?: string;
  readonly finished_at?: string | null;
  readonly error_text?: string | null;
}

export interface SpecRequirement {
  readonly id: string;
  readonly text: string;
  readonly observable_check: string;
}

export interface SpecContract {
  readonly goal: string;
  readonly requirements: ReadonlyArray<SpecRequirement>;
  readonly allowed_paths?: ReadonlyArray<string>;
  readonly out_of_scope?: ReadonlyArray<string>;
  readonly assumptions?: ReadonlyArray<string>;
  readonly risk_lane?: string;
  readonly risk_tier?: string;
  readonly split_required?: boolean;
  readonly estimated_loc?: number;
  readonly test_plan?: ReadonlyArray<string>;
}

export interface GateCheckRow {
  readonly id: string;
  readonly name: string;
  readonly kind: string;
  readonly status: string;
  readonly exit_code: number | null;
  readonly output_tail?: string | null;
}

const SEALED_PREFIXES = ["tests/acceptance/", "tests/golden/"];

export function isSealedPath(path: string): boolean {
  return SEALED_PREFIXES.some((p) => path.startsWith(p));
}

export interface VisualDiff {
  readonly id: string;
  readonly ticket_id: string;
  readonly before_url: string;
  readonly after_url: string;
  readonly diff_url: string | null;
  readonly pixel_delta_percent: number;
  readonly changed_pixels: number;
  readonly total_pixels: number;
  readonly width: number;
  readonly height: number;
}

export interface BriefingCheck {
  readonly name: string;
  readonly status: string;
  readonly exit_code: number;
  readonly check_id: string | null;
  readonly log_sha: string;
}

export interface BriefingCitation {
  readonly kind: string;
  readonly ref: string;
  readonly label: string;
}

export interface BriefingSpecItem {
  readonly requirement_id: string;
  readonly satisfied: boolean;
  readonly evidence: string;
}

export interface Briefing {
  readonly available: boolean;
  readonly stage_run_id: string | null;
  readonly title: string;
  readonly summary: string;
  readonly what_changed: string;
  readonly why: ReadonlyArray<BriefingSpecItem>;
  readonly proof: ReadonlyArray<BriefingCheck>;
  readonly risk: ReadonlyArray<string>;
  readonly uncertainty: ReadonlyArray<string>;
  readonly rollback_note: string;
  readonly citations: ReadonlyArray<BriefingCitation>;
  readonly created_at: string | null;
}

export async function fetchBriefing(ticketId: string): Promise<Briefing | null> {
  try {
    const briefing = await apiFetch<Briefing>(
      `/api/v1/tickets/${encodeURIComponent(ticketId)}/briefing`,
    );
    return briefing.available ? briefing : null;
  } catch {
    return null;
  }
}

export interface TamperRow {
  readonly id: string;
  readonly kind: string;
  readonly question: string;
  readonly context: Record<string, unknown>;
}

export async function fetchCockpit(ticketId: string): Promise<{
  ticket: TicketDetail | null;
  stages: StageRow[];
  tamper: TamperRow[];
  visual: VisualDiff | null;
  spec: SpecContract | null;
  diff: string;
  checks: GateCheckRow[];
  audit: AuditRow[];
}> {
  const base = `/api/v1/tickets/${encodeURIComponent(ticketId)}`;
  const optional = async <T,>(promise: Promise<T>, fallback: T): Promise<T> => {
    try {
      return await promise;
    } catch {
      return fallback;
    }
  };
  const [ticket, stages, escalations, visual, spec, diffPayload, checks, audit] = await Promise.all([
    optional(apiFetch<TicketDetail>(base), null),
    optional(apiFetch<StageRow[]>(`${base}/stages`), [] as StageRow[]),
    optional(apiFetch<TamperRow[]>(`/api/v1/escalations?status=open&ticket_id=${encodeURIComponent(ticketId)}`), [] as TamperRow[]),
    optional(apiFetch<VisualDiff>(`${base}/visual-diff`), null),
    optional(apiFetch<SpecContract>(`${base}/spec`), null),
    optional(apiFetch<{ diff?: string }>(`${base}/diff`), {} as { diff?: string }),
    optional(apiFetch<GateCheckRow[]>(`${base}/checks`), [] as GateCheckRow[]),
    optional(fetchTicketAudit(ticketId), [] as AuditRow[]),
  ]);
  return {
    ticket,
    stages,
    tamper: escalations.filter((row) => row.kind === "TAMPER"),
    visual,
    spec,
    diff: typeof diffPayload.diff === "string" ? diffPayload.diff : "",
    checks,
    audit,
  };
}

export async function fetchStageChecks(ticketId: string, stageRunId: string): Promise<GateCheckRow[]> {
  return apiFetch<GateCheckRow[]>(
    `/api/v1/tickets/${encodeURIComponent(ticketId)}/stages/${encodeURIComponent(stageRunId)}/checks`,
    { method: "GET" },
  );
}

export function renderVisualDiff(visual: VisualDiff): HTMLElement {
  const figure = document.createElement("figure");
  figure.className = "visual-diff";
  const stage = document.createElement("div");
  stage.className = "visual-stage";
  stage.style.aspectRatio = `${visual.width} / ${visual.height}`;
  const before = document.createElement("img");
  before.className = "visual-before";
  before.src = visual.before_url;
  before.alt = "Before screenshot";
  const after = document.createElement("img");
  after.className = "visual-after";
  after.src = visual.after_url;
  after.alt = "After screenshot";
  after.style.clipPath = "inset(0 0 0 50%)";
  stage.append(before, after);

  const slider = document.createElement("input");
  slider.type = "range";
  slider.min = "0";
  slider.max = "100";
  slider.value = "50";
  slider.className = "visual-slider";
  slider.setAttribute("aria-label", "Before and after slider position");
  slider.addEventListener("input", () => {
    after.style.clipPath = `inset(0 0 0 ${slider.value}%)`;
  });

  const caption = document.createElement("figcaption");
  caption.textContent = `Visual diff: ${visual.pixel_delta_percent.toFixed(2)}% pixels changed (${visual.width}×${visual.height})`;
  figure.append(stage, slider, caption);
  return figure;
}

export function tamperEvidence(row: TamperRow): string[] {
  const detail = row.context["detail"] ?? row.context["findings"] ?? row.context["files"];
  if (typeof detail === "string") return [detail];
  if (Array.isArray(detail)) return detail.map((item) => String(item));
  return [];
}

async function decideTicket(
  ticketId: string,
  to: "MERGING" | "BUILDING" | "REJECTED",
  reason: string,
  statusEl: HTMLElement,
): Promise<boolean> {
  statusEl.textContent = "Submitting decision…";
  try {
    await transitionTicket(ticketId, to, "human", reason);
    statusEl.textContent = "Decision recorded.";
    return true;
  } catch (error) {
    statusEl.textContent = `Decision failed: ${error instanceof Error ? error.message : String(error)}`;
    return false;
  }
}

function renderSpecColumn(ticket: TicketDetail, spec: SpecContract | null): HTMLElement {
  const specColumn = document.createElement("article");
  specColumn.className = "column spec";
  const specHeading = document.createElement("h2");
  specHeading.textContent = "Specification";
  const title = document.createElement("p");
  title.className = "ticket-title";
  title.textContent = ticket.title;
  specColumn.append(specHeading, title);
  if (spec !== null) {
    const goal = document.createElement("p");
    goal.className = "spec-goal";
    goal.textContent = spec.goal;
    specColumn.append(goal);
    const reqList = document.createElement("ul");
    reqList.className = "spec-requirements";
    for (const requirement of spec.requirements) {
      const item = document.createElement("li");
      item.textContent = `${requirement.id}: ${requirement.text} — ${requirement.observable_check}`;
      reqList.append(item);
    }
    specColumn.append(reqList);
    if (spec.allowed_paths && spec.allowed_paths.length > 0) {
      const paths = document.createElement("p");
      paths.className = "spec-paths";
      paths.textContent = `Allowed paths: ${spec.allowed_paths.join(", ")}`;
      specColumn.append(paths);
    }
  }
  if (ticket.pr_url && /^https?:\/\//.test(ticket.pr_url)) {
    const pr = document.createElement("a");
    pr.className = "pr-link";
    pr.href = ticket.pr_url;
    pr.target = "_blank";
    pr.rel = "noopener noreferrer";
    pr.textContent = "Draft pull request";
    specColumn.append(pr);
  }
  return specColumn;
}

export function renderCockpit(
  root: HTMLElement,
  ticket: TicketDetail | null,
  stages: ReadonlyArray<StageRow>,
  tamper: ReadonlyArray<TamperRow> = [],
  visual: VisualDiff | null = null,
  spec: SpecContract | null = null,
  diffText = "",
  checks: ReadonlyArray<GateCheckRow> = [],
  onDecided?: () => void,
): void {
  root.replaceChildren();
  if (ticket === null) {
    const missing = document.createElement("p");
    missing.textContent = "Ticket not found.";
    root.append(missing);
    return;
  }
  const grid = document.createElement("section");
  grid.className = "cockpit";
  grid.setAttribute("aria-label", "Spec to PR review");

  const specColumn = renderSpecColumn(ticket, spec);

  const diff = document.createElement("article");
  diff.className = "column diff";
  const diffHeading = document.createElement("h2");
  diffHeading.textContent = "Diff & sealed tests (locked)";
  const sealedNote = document.createElement("p");
  sealedNote.textContent = SEALED_PREFIXES.map((p) => `${p} is read-only`).join(" · ");
  diff.append(diffHeading, sealedNote);
  for (const row of tamper) {
    const banner = document.createElement("div");
    banner.className = "tamper-banner";
    banner.setAttribute("role", "alert");
    banner.dataset.tamper = "true";
    const title = document.createElement("strong");
    title.textContent = "Tamper detected — sealed test integrity breach";
    const reason = document.createElement("p");
    reason.textContent = row.question;
    banner.append(title, reason);
    for (const item of tamperEvidence(row)) {
      const line = document.createElement("p");
      line.className = "tamper-line";
      line.textContent = item;
      banner.append(line);
    }
    diff.append(banner);
  }
  const pre = document.createElement("pre");
  pre.className = "diff-text";
  pre.textContent = diffText || "(no diff recorded yet)";
  diff.append(pre);

  const evidence = document.createElement("article");
  evidence.className = "column evidence";
  const evidenceHeading = document.createElement("h2");
  evidenceHeading.textContent = "Evidence";
  const cost = document.createElement("p");
  cost.textContent = `Spend: $${ticket.cost_spent_usd.toFixed(4)} / $${ticket.max_cost_usd.toFixed(2)}`;
  const list = document.createElement("ul");
  for (const stage of stages) {
    const item = document.createElement("li");
    item.textContent = `${stage.role} · attempt ${stage.attempt} · ${stage.outcome}`;
    list.append(item);
  }
  const gateList = document.createElement("ul");
  gateList.className = "gate-checks";
  for (const check of checks) {
    const item = document.createElement("li");
    item.textContent = `${check.name}: ${check.status} (exit ${check.exit_code ?? "n/a"})`;
    gateList.append(item);
  }
  evidence.append(evidenceHeading, cost, list, gateList);

  const actions = document.createElement("div");
  actions.className = "decision-bar";
  const statusEl = document.createElement("p");
  statusEl.className = "decision-status";
  for (const specAction of [
    { to: "MERGING" as const, label: "Approve", reason: "Approved from cockpit" },
    { to: "BUILDING" as const, label: "Request changes", reason: "Requested changes from cockpit" },
    { to: "REJECTED" as const, label: "Reject", reason: "Rejected from cockpit" },
  ]) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "decision";
    button.dataset.decision = specAction.label.toLowerCase().replaceAll(" ", "-");
    button.textContent = specAction.label;
    button.disabled = ticket.status !== "HUMAN_REVIEW";
    button.addEventListener("click", () => {
      button.disabled = true;
      void decideTicket(ticket.id, specAction.to, specAction.reason, statusEl).then((ok) => {
        if (ok && onDecided) onDecided();
        else button.disabled = ticket.status !== "HUMAN_REVIEW";
      });
    });
    actions.append(button);
  }
  actions.append(statusEl);
  evidence.append(actions);

  if (visual !== null) {
    evidence.append(renderVisualDiff(visual));
  }

  const drawer = document.createElement("details");
  drawer.className = "trace-drawer";
  const summary = document.createElement("summary");
  summary.textContent = "Trace";
  drawer.append(summary);
  for (const stage of stages) {
    const span = document.createElement("p");
    span.textContent = `${stage.role} · attempt ${stage.attempt} · in ${stage.input_tokens} / out ${stage.output_tokens} tok · $${Number(stage.usd_cost).toFixed(4)} · ${stage.latency_ms} ms`;
    drawer.append(span);
  }
  evidence.append(drawer);

  grid.append(specColumn, diff, evidence);
  root.append(grid);
}
