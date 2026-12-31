import { apiFetch, apiFetchWithMeta } from "./api";

export interface AuditRow {
  readonly seq: number;
  readonly event: string;
  readonly actor: string;
  readonly ticket_id: string | null;
  readonly row_hash: string;
  readonly ts: string;
  readonly payload?: Record<string, unknown>;
}

export interface AuditExplorerRow extends AuditRow {
  readonly payload: Record<string, unknown>;
}

export interface AuditQuery {
  readonly ticketId?: string;
  readonly actor?: string;
  readonly event?: string;
  readonly limit?: number;
  readonly offset?: number;
}

export async function fetchTicketAudit(ticketId: string): Promise<AuditRow[]> {
  return apiFetch<AuditRow[]>("/api/v1/audit/" + encodeURIComponent(ticketId), { method: "GET" });
}

export async function fetchAuditExplorer(
  query: AuditQuery,
): Promise<{ readonly rows: AuditExplorerRow[]; readonly total: number | null }> {
  const params = new URLSearchParams();
  if (query.ticketId) params.set("ticket_id", query.ticketId);
  if (query.actor) params.set("actor", query.actor);
  if (query.event) params.set("event", query.event);
  params.set("limit", String(query.limit ?? 50));
  params.set("offset", String(query.offset ?? 0));
  const result = await apiFetchWithMeta<AuditExplorerRow[]>("/api/v1/audit?" + params.toString());
  return { rows: result.data, total: result.total };
}
