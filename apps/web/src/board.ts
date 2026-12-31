/** Screen 1 — Studio Flow Board (D-3.4): seven lanes, WIP review load, live cost. */

import { apiFetch, apiFetchWithMeta } from "./lib/api";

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

export interface TicketFilters {
  readonly repoId?: string | null | undefined;
  readonly state?: string | undefined;
  readonly lane?: string | undefined;
  readonly risk?: string | undefined;
  readonly q?: string | undefined;
  readonly sort?: string | undefined;
  readonly needsHuman?: boolean | undefined;
  readonly limit?: number | undefined;
  readonly offset?: number | undefined;
}

export function ticketQuery(filters: TicketFilters = {}): string {
  const params = new URLSearchParams();
  if (filters.repoId) params.set("repo_id", filters.repoId);
  if (filters.state) params.set("state", filters.state);
  if (filters.lane) params.set("lane", filters.lane);
  if (filters.risk) params.set("risk_tier", filters.risk);
  if (filters.q) params.set("q", filters.q);
  if (filters.needsHuman) params.set("needs_human", "true");
  if (filters.sort) params.set("sort", filters.sort);
  if (filters.limit) params.set("limit", String(filters.limit));
  if (filters.offset) params.set("offset", String(filters.offset));
  const query = params.toString();
  return query ? `?${query}` : "";
}

export async function fetchTickets(filters: TicketFilters = {}): Promise<TicketRow[]> {
  return apiFetch<TicketRow[]>("/api/v1/tickets" + ticketQuery(filters), { method: "GET" });
}

export interface TicketPage {
  readonly items: TicketRow[];
  readonly total: number | null;
}

export async function fetchTicketsPage(filters: TicketFilters = {}): Promise<TicketPage> {
  const { data, total } = await apiFetchWithMeta<TicketRow[]>(
    "/api/v1/tickets" + ticketQuery(filters),
    { method: "GET" },
  );
  return { items: data, total };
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
