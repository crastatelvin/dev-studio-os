/** Screen 2 — Spec-to-PR Review Cockpit at /t/:id (D-3.5): spec, locked tests, evidence. */

export interface TicketDetail {
  readonly id: string;
  readonly title: string;
  readonly status: string;
  readonly lane: string;
  readonly risk_tier: string;
  readonly cost_spent_usd: number;
  readonly max_cost_usd: number;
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

export async function fetchCockpit(ticketId: string): Promise<{ ticket: TicketDetail | null; stages: StageRow[] }> {
  const [t, s] = await Promise.all([
    fetch(`/api/v1/tickets/${encodeURIComponent(ticketId)}`),
    fetch(`/api/v1/tickets/${encodeURIComponent(ticketId)}/stages`),
  ]);
  return {
    ticket: t.ok ? ((await t.json()) as TicketDetail) : null,
    stages: s.ok ? ((await s.json()) as StageRow[]) : [],
  };
}

export function renderCockpit(root: HTMLElement, ticket: TicketDetail | null, stages: ReadonlyArray<StageRow>): void {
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

  const diff = document.createElement("article");
  diff.className = "column diff";
  const diffHeading = document.createElement("h2");
  diffHeading.textContent = "Sealed tests (locked)";
  const sealedNote = document.createElement("p");
  sealedNote.textContent = SEALED_PREFIXES.map((p) => `${p} is read-only`).join(" · ");
  diff.append(diffHeading, sealedNote);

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
