/** Screen 5 — DORA, Cost & Audit Telemetry at /metrics (D-3.8). */

export interface MetricsPayload {
  readonly tickets_total: number;
  readonly tickets_by_status: Record<string, number>;
  readonly total_cost_usd: number;
}

export async function fetchMetrics(): Promise<MetricsPayload | null> {
  const response = await fetch("/api/v1/metrics");
  return response.ok ? ((await response.json()) as MetricsPayload) : null;
}

export async function verifyChain(): Promise<{ ok: boolean; detail: string }> {
  const response = await fetch("/api/v1/audit/verify");
  if (!response.ok) return { ok: false, detail: `HTTP ${response.status}` };
  const body = (await response.json()) as { ok?: boolean; detail?: string };
  return { ok: body.ok === true, detail: body.detail ?? "" };
}

export function renderMetrics(
  root: HTMLElement,
  metrics: MetricsPayload | null,
  chain: { ok: boolean; detail: string },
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
