/** Screen 2 — Spec-to-PR Review Cockpit at /t/:id (D-3.5): spec, locked tests, evidence. */

export interface TicketDetail {
  readonly id: string;
  readonly title: string;
  readonly status: string;
  readonly lane: string;
  readonly risk_tier: string;
  readonly cost_spent_usd: number;
  readonly max_cost_usd: number;
  readonly pr_url?: string | null;
}

export interface StageRow {
  readonly id: string;
  readonly role: string;
  readonly attempt: number;
  readonly outcome: string;
  readonly usd_cost: number | string;
  readonly input_tokens: number;
  readonly output_tokens: number;
  readonly latency_ms: number;
}

const SEALED_PREFIXES = ["tests/acceptance/", "tests/golden/"];

export function isSealedPath(path: string): boolean {
  return SEALED_PREFIXES.some((p) => path.startsWith(p));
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
}> {
  const [t, s, e] = await Promise.all([
    fetch(`/api/v1/tickets/${encodeURIComponent(ticketId)}`),
    fetch(`/api/v1/tickets/${encodeURIComponent(ticketId)}/stages`),
    fetch(`/api/v1/escalations?status=open&ticket_id=${encodeURIComponent(ticketId)}`),
  ]);
  const escalations = e.ok ? ((await e.json()) as TamperRow[]) : [];
  return {
    ticket: t.ok ? ((await t.json()) as TicketDetail) : null,
    stages: s.ok ? ((await s.json()) as StageRow[]) : [],
    tamper: escalations.filter((row) => row.kind === "TAMPER"),
  };
}

export function tamperEvidence(row: TamperRow): string[] {
  const detail = row.context["detail"] ?? row.context["findings"] ?? row.context["files"];
  if (typeof detail === "string") return [detail];
  if (Array.isArray(detail)) return detail.map((item) => String(item));
  return [];
}

export function renderCockpit(
  root: HTMLElement,
  ticket: TicketDetail | null,
  stages: ReadonlyArray<StageRow>,
  tamper: ReadonlyArray<TamperRow> = [],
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

  const spec = document.createElement("article");
  spec.className = "column spec";
  const specHeading = document.createElement("h2");
  specHeading.textContent = "Specification";
  const specBody = document.createElement("p");
  specBody.textContent = ticket.title;
  spec.append(specHeading, specBody);
  if (ticket.pr_url && /^https?:\/\//.test(ticket.pr_url)) {
    const pr = document.createElement("a");
    pr.className = "pr-link";
    pr.href = ticket.pr_url;
    pr.target = "_blank";
    pr.rel = "noopener noreferrer";
    pr.textContent = "Draft pull request";
    spec.append(pr);
  }

  const diff = document.createElement("article");
  diff.className = "column diff";
  const diffHeading = document.createElement("h2");
  diffHeading.textContent = "Sealed tests (locked)";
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
  evidence.append(evidenceHeading, cost, list);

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

  grid.append(spec, diff, evidence);
  root.append(grid);
}
