import { apiFetch } from "./api";

export interface AuditRow {
  readonly seq: number;
  readonly event: string;
  readonly actor: string;
  readonly ticket_id: string | null;
  readonly row_hash: string;
  readonly ts: string;
}

export async function fetchTicketAudit(ticketId: string): Promise<AuditRow[]> {
  return apiFetch<AuditRow[]>("/api/v1/audit/" + encodeURIComponent(ticketId), { method: "GET" });
}
