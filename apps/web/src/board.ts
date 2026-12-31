/** Screen 1 — Studio Flow Board (D-3.4): seven lanes, WIP review load, live cost. */

export interface TicketRow {
  readonly id: string;
  readonly title: string;
  readonly status: string;
  readonly cost_spent_usd: number;
  readonly max_cost_usd: number;
  readonly branch_name: string | null;
}

export const WIP_REVIEW_CAP = 5;

export interface Lane {
  readonly key: string;
  readonly label: string;
  readonly states: ReadonlyArray<string>;
}

export const LANES: ReadonlyArray<Lane> = [
  { key: "intake", label: "Intake", states: ["INTAKE"] },
  { key: "spec", label: "Spec", states: ["SPEC_DRAFTING", "SPEC_REVIEW", "SPEC_APPROVED"] },
  { key: "tests", label: "Sealed Tests", states: ["TEST_AUTHORING", "TESTS_SEALED"] },
  { key: "build", label: "Building", states: ["BUILDING"] },
  { key: "check", label: "Checking", states: ["CHECKING"] },
  { key: "review", label: "Review", states: ["REVIEWING", "MERGING"] },
  { key: "human", label: "Human Review", states: ["HUMAN_REVIEW"] },
];

export function ticketsByLane(tickets: ReadonlyArray<TicketRow>): Record<string, TicketRow[]> {
  const out: Record<string, TicketRow[]> = {};
  for (const lane of LANES) out[lane.key] = [];
  for (const ticket of tickets) {
    const lane = LANES.find((l) => l.states.includes(ticket.status));
    (out[lane?.key ?? "human"] as TicketRow[]).push(ticket);
  }
  return out;
}

export function reviewLoad(tickets: ReadonlyArray<TicketRow>): { count: number; fraction: number } {
  const count = tickets.filter((t) => t.status === "HUMAN_REVIEW").length;
  return { count, fraction: Math.min(1, count / WIP_REVIEW_CAP) };
}

export function dollars(ticket: TicketRow): string {
  return `$${ticket.cost_spent_usd.toFixed(4)} / $${ticket.max_cost_usd.toFixed(2)}`;
}

export async function fetchTickets(base = ""): Promise<TicketRow[]> {
  const response = await fetch(`${base}/api/v1/tickets`);
  if (!response.ok) return [];
  return (await response.json()) as TicketRow[];
}

export function renderBoard(root: HTMLElement, tickets: ReadonlyArray<TicketRow>): void {
  root.replaceChildren();
  const load = reviewLoad(tickets);
  const meter = document.createElement("div");
  meter.className = "wip-meter";
  meter.setAttribute("data-wip", String(load.count));
  meter.textContent = `WIP review load: ${load.count} / ${WIP_REVIEW_CAP}`;
  root.append(meter);

  const grid = document.createElement("section");
  grid.className = "flow-board";
  grid.setAttribute("aria-label", "Studio flow board");
  const byLane = ticketsByLane(tickets);
  for (const lane of LANES) {
    const column = document.createElement("div");
    column.className = "lane";
    column.dataset.lane = lane.key;
    const heading = document.createElement("h2");
    heading.textContent = `${lane.label} (${(byLane[lane.key] ?? []).length})`;
    column.append(heading);
    for (const ticket of byLane[lane.key] ?? []) {
      const card = document.createElement("article");
      card.className = "card";
      const link = document.createElement("a");
      link.href = `/t/${encodeURIComponent(ticket.id)}`;
      link.textContent = ticket.title;
      const cost = document.createElement("span");
      cost.className = "cost";
      cost.textContent = dollars(ticket);
      const lock = document.createElement("span");
      lock.className = "lock";
      lock.textContent = ticket.branch_name ? `branch ${ticket.branch_name}` : "unlocked";
      card.append(link, cost, lock);
      column.append(card);
    }
    grid.append(column);
  }
  root.append(grid);
}
