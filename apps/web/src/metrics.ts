/** Screen 5 — DORA, Cost & Audit Telemetry at /metrics. */

import { apiFetch } from "./lib/api";

export type MetricWindow = "24h" | "7d" | "30d" | "all";

export interface OutcomeMetrics {
  readonly tickets_total: number;
  readonly tickets_active: number;
  readonly tickets_merged: number;
  readonly tickets_reverted: number;
  readonly tickets_rejected: number;
  readonly tickets_blocked: number;
  readonly tickets_tampered: number;
  readonly total_cost_usd: number;
  readonly cost_per_merged_ticket_usd: number | null;
  readonly review_minutes_avg: number | null;
  readonly review_minutes_median: number | null;
  readonly change_failure_rate: number | null;
  readonly rework_rate: number | null;
  readonly pass_at_1: number | null;
  readonly wip_review_pressure: number;
  readonly has_data: boolean;
}

export interface RepoMetrics extends OutcomeMetrics {
  readonly repo_id: string;
  readonly name: string;
}

export interface MetricsPayload extends OutcomeMetrics {
  readonly tickets_by_status: Record<string, number>;
  readonly window: MetricWindow;
  readonly repo_id: string | null;
  readonly since: string | null;
  readonly definitions: Record<string, string>;
  readonly by_repo: ReadonlyArray<RepoMetrics>;
}

export async function fetchMetrics(
  window: MetricWindow = "all",
  repoId?: string | null,
): Promise<MetricsPayload | null> {
  try {
    const params = new URLSearchParams();
    if (window !== "all") params.set("window", window);
    if (repoId) params.set("repo_id", repoId);
    const query = params.toString();
    return await apiFetch<MetricsPayload>("/api/v1/metrics" + (query ? "?" + query : ""));
  } catch {
    return null;
  }
}

export interface ChainVerification {
  readonly ok: boolean;
  readonly anchored: boolean;
  readonly detail: string;
  readonly first_bad_seq: number | null;
}

export async function verifyChain(): Promise<ChainVerification> {
  try {
    const body = await apiFetch<{
      ok?: boolean;
      anchored?: boolean;
      detail?: string;
      first_bad_seq?: number | null;
    }>("/api/v1/audit/verify");
    return {
      ok: body.ok === true,
      anchored: body.anchored === true,
      detail: body.detail ?? "",
      first_bad_seq: typeof body.first_bad_seq === "number" ? body.first_bad_seq : null,
    };
  } catch (error) {
    return {
      ok: false,
      anchored: false,
      detail: error instanceof Error ? error.message : "Audit chain unavailable",
      first_bad_seq: null,
    };
  }
}

export function renderMetrics(
  root: HTMLElement,
  metrics: MetricsPayload | null,
  chain: ChainVerification,
): void {
  root.replaceChildren();
  if (metrics === null) {
    const missing = document.createElement("p");
    missing.textContent = "Metrics unavailable.";
    root.append(missing);
    return;
  }
  const total = document.createElement("p");
  total.textContent = `Tickets: ${metrics.tickets_total} · Spend: $${metrics.total_cost_usd.toFixed(2)}`;
  root.append(total);

  const list = document.createElement("ul");
  for (const [status, count] of Object.entries(metrics.tickets_by_status)) {
    const item = document.createElement("li");
    item.textContent = `${status}: ${count}`;
    list.append(item);
  }
  root.append(list);

  const chainLine = document.createElement("p");
  chainLine.className = "chain";
  chainLine.dataset.ok = String(chain.ok);
  chainLine.textContent = chain.ok
    ? "Audit chain verified"
    : `Audit chain unverified: ${chain.detail}`;
  root.append(chainLine);
}
