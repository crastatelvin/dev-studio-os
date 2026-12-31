import { apiFetch } from "./api";

export interface PolicyDocument {
  readonly lanes: Record<string, { readonly name: string; readonly globs: string[]; readonly autonomy: string }>;
  readonly appetite_defaults: Record<string, number>;
  readonly trust_promotion: Record<string, number | string>;
}

export interface Policy {
  readonly version: number;
  readonly base_version: string;
  readonly document: PolicyDocument;
  readonly summary: string;
  readonly effective: PolicyDocument;
  readonly updated_by: string | null;
  readonly updated_at: string | null;
}

export interface EvalCampaign {
  readonly id: string;
  readonly name: string;
  readonly suite: string;
  readonly profiles: readonly string[];
  readonly budget_cap_usd: number;
  readonly status: string;
  readonly run_id: string | null;
  readonly result: Record<string, unknown> | null;
  readonly created_by: string;
  readonly created_at: string;
}

export interface CampaignRun {
  readonly campaign: EvalCampaign;
  readonly comparison: Record<string, unknown>;
  readonly promotion_suggestions: ReadonlyArray<{ profile: string; suggestion: string }>;
  readonly note: string;
}

export interface NotificationRule {
  readonly id: string;
  readonly owner: string;
  readonly name: string;
  readonly event: string;
  readonly repo_id: string | null;
  readonly severity: string | null;
  readonly channel: string;
  readonly target: string;
  readonly quiet_start: string | null;
  readonly quiet_end: string | null;
  readonly digest: boolean;
  readonly enabled: boolean;
  readonly created_at: string;
}

export interface NotificationTest {
  readonly ok: boolean;
  readonly channel: string;
  readonly status: string;
  readonly delivery_id: string;
  readonly message: string;
}

export interface SavedView {
  readonly id: string;
  readonly owner: string;
  readonly name: string;
  readonly scope: string;
  readonly filters: Record<string, unknown>;
  readonly created_at: string;
}

export interface AssistantCitation {
  readonly kind: string;
  readonly ref: string;
  readonly quote: string;
}

export interface AssistantAnswer {
  readonly answer: string;
  readonly citations: readonly AssistantCitation[];
  readonly provenance: string;
  readonly cost_usd: number;
  readonly interaction_id: string;
}

export interface BulkResult {
  readonly applied: number;
  readonly skipped: number;
  readonly results: ReadonlyArray<{
    ticket_id: string;
    ok: boolean;
    status: string | null;
    reason: string | null;
  }>;
}

export interface RetentionStatus {
  readonly audit_days: number;
  readonly blob_days: number;
  readonly eval_days: number;
  readonly deleted_blobs: number;
  readonly deleted_eval_cases: number;
  readonly audit_rows_preserved: boolean;
}

export async function fetchPolicy(): Promise<Policy> {
  return apiFetch<Policy>("/api/v1/policy");
}

export async function savePolicy(body: {
  document: PolicyDocument;
  summary: string;
  expected_version: number;
}): Promise<Policy> {
  return apiFetch<Policy>("/api/v1/policy", { method: "PUT", body });
}

export async function fetchCampaigns(): Promise<EvalCampaign[]> {
  return apiFetch<EvalCampaign[]>("/api/v1/evals/campaigns");
}

export async function createCampaign(body: {
  name: string;
  suite: string;
  profiles: string[];
  budget_cap_usd: number;
}): Promise<EvalCampaign> {
  return apiFetch<EvalCampaign>("/api/v1/evals/campaigns", { method: "POST", body });
}

export async function runCampaign(id: string): Promise<CampaignRun> {
  return apiFetch<CampaignRun>(`/api/v1/evals/campaigns/${id}/run`, { method: "POST" });
}

export async function fetchNotificationRules(): Promise<NotificationRule[]> {
  return apiFetch<NotificationRule[]>("/api/v1/notification-rules");
}

export async function createNotificationRule(body: {
  name: string;
  event: string;
  channel: string;
  target: string;
  severity?: string | null;
  quiet_start?: string | null;
  quiet_end?: string | null;
  digest?: boolean;
  enabled?: boolean;
}): Promise<NotificationRule> {
  return apiFetch<NotificationRule>("/api/v1/notification-rules", { method: "POST", body });
}

export async function updateNotificationRule(
  id: string,
  body: Partial<Pick<NotificationRule, "enabled" | "digest" | "target" | "name">>,
): Promise<NotificationRule> {
  return apiFetch<NotificationRule>(`/api/v1/notification-rules/${id}`, {
    method: "PATCH",
    body,
  });
}

export async function testNotificationRule(id: string): Promise<NotificationTest> {
  return apiFetch<NotificationTest>(`/api/v1/notification-rules/${id}/test`, {
    method: "POST",
  });
}

export async function fetchSavedViews(): Promise<SavedView[]> {
  return apiFetch<SavedView[]>("/api/v1/saved-views");
}

export async function createSavedView(body: {
  name: string;
  scope: "board" | "audit";
  filters: Record<string, unknown>;
}): Promise<SavedView> {
  return apiFetch<SavedView>("/api/v1/saved-views", { method: "POST", body });
}

export async function deleteSavedView(id: string): Promise<{ ok: boolean }> {
  return apiFetch<{ ok: boolean }>(`/api/v1/saved-views/${id}`, { method: "DELETE" });
}

export async function bulkTransition(body: {
  ticket_ids: string[];
  to: string;
  reason: string;
}): Promise<BulkResult> {
  return apiFetch<BulkResult>("/api/v1/tickets/bulk", { method: "POST", body });
}

export async function askAssistant(ticketId: string, question: string): Promise<AssistantAnswer> {
  return apiFetch<AssistantAnswer>(`/api/v1/tickets/${ticketId}/assistant`, {
    method: "POST",
    body: { question },
  });
}

export async function fetchExportPacket(
  ticketId: string,
): Promise<{ ticket_id: string; redactions: number; packet: Record<string, unknown> }> {
  return apiFetch(`/api/v1/tickets/${ticketId}/export`);
}

export async function fetchRetention(): Promise<RetentionStatus> {
  return apiFetch<RetentionStatus>("/api/v1/admin/retention");
}

export async function runRetention(): Promise<RetentionStatus> {
  return apiFetch<RetentionStatus>("/api/v1/admin/retention/run", { method: "POST" });
}

export async function claimTicket(ticketId: string): Promise<{ claimed_by: string | null }> {
  return apiFetch(`/api/v1/tickets/${ticketId}/claim`, { method: "POST", body: {} });
}

export async function assignTicket(
  ticketId: string,
  assignee: string | null,
): Promise<{ assignee: string | null }> {
  return apiFetch(`/api/v1/tickets/${ticketId}/assign`, {
    method: "POST",
    body: { assignee },
  });
}

export interface Presence {
  readonly actors: ReadonlyArray<{
    actor: string;
    display_name: string;
    ticket_id: string | null;
    last_seen: number;
  }>;
}

export async function fetchPresence(): Promise<Presence> {
  return apiFetch<Presence>("/api/v1/presence");
}

export async function heartbeatPresence(ticketId: string | null): Promise<void> {
  await apiFetch("/api/v1/presence/heartbeat", { method: "POST", body: { ticket_id: ticketId } });
}

export async function logoutSession(): Promise<void> {
  await apiFetch("/api/v1/auth/logout", { method: "POST" });
}

export function ssoLoginUrl(next: string): string {
  return "/api/v1/auth/login?next=" + encodeURIComponent(next);
}
