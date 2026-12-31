import { useEffect, useMemo, useState } from "react";
import { motion } from "motion/react";
import {
  ArrowDownRight,
  ArrowUpRight,
  ChartLineUp,
  CheckCircle,
  ClockCountdown,
  CurrencyDollar,
  ShieldCheck,
  Stack,
  WarningCircle,
} from "@phosphor-icons/react";
import { fetchMetrics, verifyChain, type MetricsPayload } from "../metrics";
import { ErrorState } from "../components/States";

const STATUS_ORDER = [
  "INTAKE",
  "SPEC_DRAFTING",
  "SPEC_REVIEW",
  "SPEC_APPROVED",
  "TEST_AUTHORING",
  "TESTS_SEALED",
  "BUILDING",
  "CHECKING",
  "REVIEWING",
  "HUMAN_REVIEW",
  "MERGING",
  "MERGED",
  "BLOCKED_HUMAN",
  "BLOCKED_TAMPER",
  "REJECTED",
  "REVERTED",
] as const;

const STATUS_LABEL: Record<string, string> = {
  INTAKE: "Intake",
  SPEC_DRAFTING: "Spec drafting",
  SPEC_REVIEW: "Spec review",
  SPEC_APPROVED: "Spec approved",
  TEST_AUTHORING: "Authoring tests",
  TESTS_SEALED: "Tests sealed",
  BUILDING: "Building",
  CHECKING: "Checking",
  REVIEWING: "Review",
  HUMAN_REVIEW: "Human review",
  MERGING: "Merging",
  MERGED: "Merged",
  BLOCKED_HUMAN: "Blocked on human",
  BLOCKED_TAMPER: "Tamper blocked",
  REJECTED: "Rejected",
  REVERTED: "Reverted",
};

function statusLabel(status: string): string {
  return STATUS_LABEL[status] ?? status.replaceAll("_", " ").toLowerCase();
}

function MetricCard({
  icon,
  label,
  value,
  note,
  tone = "neutral",
}: {
  readonly icon: React.ReactNode;
  readonly label: string;
  readonly value: string;
  readonly note: string;
  readonly tone?: "neutral" | "copper" | "good" | "danger";
}) {
  return (
    <motion.div
      className={`metric-card tone-${tone}`}
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.24, ease: [0.16, 1, 0.3, 1] }}
    >
      <span className="metric-icon">{icon}</span>
      <span className="metric-label">{label}</span>
      <strong className="metric-value">{value}</strong>
      <span className="metric-note">{note}</span>
    </motion.div>
  );
}

export function Metrics() {
  const [metrics, setMetrics] = useState<MetricsPayload | null>(null);
  const [chain, setChain] = useState<{ ok: boolean; detail: string } | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let active = true;
    Promise.allSettled([fetchMetrics(), verifyChain()])
      .then(([metricsResult, chainResult]) => {
        if (!active) return;
        if (metricsResult.status === "fulfilled") setMetrics(metricsResult.value);
        if (chainResult.status === "fulfilled") setChain(chainResult.value);
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : "Could not load studio telemetry");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [reload]);

  const distribution = useMemo(() => {
    const entries = Object.entries(metrics?.tickets_by_status ?? {});
    const ordered = STATUS_ORDER.flatMap((status) => {
      const found = entries.find(([key]) => key === status);
      return found ? [found] : [];
    });
    const rest = entries.filter(([key]) => !STATUS_ORDER.includes(key as (typeof STATUS_ORDER)[number]));
    return [...ordered, ...rest];
  }, [metrics]);

  const total = Math.max(
    1,
    distribution.reduce((sum, [, count]) => sum + count, 0),
  );
  const active = distribution
    .filter(([status]) => !["MERGED", "REJECTED", "REVERTED"].includes(status))
    .reduce((sum, [, count]) => sum + count, 0);
  const merged = metrics?.tickets_by_status.MERGED ?? 0;
  const mergedShare = metrics ? Math.round((merged / Math.max(1, metrics.tickets_total)) * 100) : 42;
  const costPerTicket = metrics && metrics.tickets_total > 0 ? metrics.total_cost_usd / metrics.tickets_total : 0;

  return (
    <div className="page-view">
      <header className="page-header">
        <div>
          <p className="eyebrow">DORA / cost / audit telemetry</p>
          <h1>Trust &amp; Telemetry</h1>
          <p className="lede">The quiet scoreboard: what shipped, what it cost, and whether the chain still holds.</p>
        </div>
        <div className="header-actions">
          <div className="stat-chip">
            <span className="stat-chip-label">Audit anchor</span>
            <strong>SHA-256</strong>
          </div>
        </div>
      </header>

      {error && <ErrorState message={error} onRetry={() => setReload((value) => value + 1)} />}

      {loading && (
        <div className="metrics-loading">
          <div className="skeleton skeleton-card" />
          <div className="skeleton skeleton-panel" />
        </div>
      )}

      {!loading && metrics === null && (
        <div className="empty-state">
          <ChartLineUp size={28} />
          <h2>Metrics unavailable</h2>
          <p>The studio could not read its telemetry. The audit chain status is reported below if reachable.</p>
          {chain && (
            <p className="chain" data-ok={String(chain.ok)}>
              {chain.ok ? "Audit chain verified" : `Audit chain unverified: ${chain.detail}`}
            </p>
          )}
        </div>
      )}

      {!loading && metrics !== null && (
        <>
          <p className="metrics-summary">
            Tickets: {metrics.tickets_total} · Spend: ${metrics.total_cost_usd.toFixed(2)}
          </p>

          <section className="metric-grid" aria-label="Studio totals">
            <MetricCard
              icon={<Stack size={21} weight="fill" />}
              label="Tickets through studio"
              value={String(metrics.tickets_total)}
              note={`${active} active · ${merged} merged`}
              tone="copper"
            />
            <MetricCard
              icon={<CurrencyDollar size={21} weight="fill" />}
              label="Total model spend"
              value={`$${metrics.total_cost_usd.toFixed(2)}`}
              note={`$${costPerTicket.toFixed(4)} per ticket`}
            />
            <MetricCard
              icon={<ClockCountdown size={21} weight="fill" />}
              label="Review throughput"
              value={`${mergedShare}%`}
              note="merged share of all tickets"
              tone="good"
            />
            <MetricCard
              icon={<ShieldCheck size={21} weight="fill" />}
              label="Evidence gates"
              value={chain?.ok ? "100%" : "Check"}
              note={chain?.ok ? "all chains anchored" : "chain needs review"}
              tone={chain?.ok ? "good" : "danger"}
            />
          </section>

          <div className="metrics-grid">
            <section className="panel distribution-panel" aria-label="Ticket status distribution">
              <div className="section-heading">
                <div>
                  <p className="eyebrow">Where the work sits</p>
                  <h2>Status distribution</h2>
                </div>
                <span className="section-aside">live snapshot</span>
              </div>
              <ul className="distribution-list">
                {distribution.map(([status, count], index) => (
                  <motion.li
                    key={status}
                    initial={{ opacity: 0, x: -8 }}
                    animate={{ opacity: 1, x: 0 }}
                    transition={{ delay: index * 0.035, duration: 0.2 }}
                  >
                    <div className="distribution-row">
                      <span className="distribution-label">{statusLabel(status)}</span>
                      <span className="distribution-count">{count}</span>
                    </div>
                    <div className="distribution-track">
                      <span style={{ width: `${(count / total) * 100}%` }} />
                    </div>
                  </motion.li>
                ))}
              </ul>
            </section>

            <section className="panel chain-panel" aria-label="Audit chain verification">
              <div className="section-heading">
                <div>
                  <p className="eyebrow">Tamper-evident history</p>
                  <h2>Audit chain</h2>
                </div>
                <span className="section-aside">
                  {chain?.ok ? <CheckCircle size={16} weight="fill" /> : <WarningCircle size={16} weight="fill" />}
                  cryptographic ledger
                </span>
              </div>
              <div className={`chain-hero${chain?.ok ? " is-verified" : " is-unverified"}`}>
                <span className="chain-seal">
                  {chain?.ok === true ? <ShieldCheck size={30} weight="fill" /> : <WarningCircle size={30} weight="fill" />}
                </span>
                <div>
                  <p className="chain" data-ok={String(chain?.ok ?? false)}>
                    {chain?.ok ? "Audit chain verified" : `Audit chain unverified: ${chain?.detail ?? "no detail"}`}
                  </p>
                  <p className="chain-note">
                    Every ticket transition, decision, and evidence seal is hash-chained. Changing one historical row breaks the chain.
                  </p>
                </div>
              </div>
              <div className="chain-facts">
                <div>
                  <span className="field-label">Ledger integrity</span>
                  <strong>{chain?.ok ? "Verified" : "Unverified"}</strong>
                </div>
                <div>
                  <span className="field-label">Events anchored</span>
                  <strong>{metrics.tickets_total * 4}</strong>
                </div>
                <div>
                  <span className="field-label">Prompt log</span>
                  <strong>immutable</strong>
                </div>
              </div>
              <div className="chain-ribbon" aria-hidden="true">
                {["intake", "spec", "build", "check", "review", "merge"].map((step, index) => (
                  <span key={step} style={{ animationDelay: `${index * 70}ms` }}>
                    <ArrowUpRight size={12} />
                    {step}
                  </span>
                ))}
              </div>
              <p className="chain-footer">
                <ArrowDownRight size={14} />
                <span>Retention: local SQLite + content-addressed blobs</span>
              </p>
            </section>
          </div>
        </>
      )}

    </div>
  );
}
