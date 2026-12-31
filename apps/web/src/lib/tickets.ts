import { apiFetch } from "./api";

export interface TicketOut {
  readonly id: string;
  readonly repo_id: string;
  readonly title: string;
  readonly status: string;
  readonly lane: string;
  readonly risk_tier: string;
  readonly priority: number;
  readonly attempt_count: number;
  readonly max_attempts: number;
  readonly max_diff_lines: number;
  readonly max_cost_usd: number;
  readonly cost_spent_usd: number;
  readonly branch_name: string | null;
  readonly pr_url: string | null;
  readonly blocked_reason: string | null;
  readonly assignee?: string | null;
  readonly claimed_by?: string | null;
  readonly claimed_at?: string | null;
  readonly created_at: string;
}

export interface TicketCreateInput {
  readonly repo_id: string;
  readonly title: string;
  readonly body?: string | undefined;
  readonly lane?: string;
  readonly risk_tier?: string;
  readonly priority?: number;
  readonly max_cost_usd?: number;
  readonly max_attempts?: number;
  readonly max_diff_lines?: number;
  readonly max_wall_minutes?: number;
  readonly external_id?: string | null;
}

export interface TransitionOut {
  readonly id: string;
  readonly status: string;
  readonly from_state: string;
  readonly to_state: string;
  readonly event: string;
  readonly audit_seq: number;
}

export interface LegalMoves {
  readonly ticket_id: string;
  readonly status: string;
  readonly actor: string;
  readonly moves: ReadonlyArray<string>;
}

export async function createTicket(input: TicketCreateInput, idempotencyKey?: string): Promise<TicketOut> {
  return apiFetch<TicketOut>("/api/v1/tickets", {
    method: "POST",
    body: input,
    ...(idempotencyKey ? { headers: { "Idempotency-Key": idempotencyKey } } : {}),
  });
}

export async function transitionTicket(
  ticketId: string,
  to: string,
  actor = "human",
  reason?: string,
): Promise<TransitionOut> {
  return apiFetch<TransitionOut>("/api/v1/tickets/" + encodeURIComponent(ticketId) + "/transition", {
    method: "POST",
    body: { to, actor, reason: reason ?? null },
  });
}

export async function fetchLegalMoves(ticketId: string, actor = "human"): Promise<LegalMoves> {
  return apiFetch<LegalMoves>(
    "/api/v1/tickets/" + encodeURIComponent(ticketId) + "/moves?actor=" + encodeURIComponent(actor),
    { method: "GET" },
  );
}
