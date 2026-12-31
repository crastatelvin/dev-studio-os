import { useEffect, useMemo, useState, type FormEvent } from "react";
import { motion } from "motion/react";
import {
  ArrowDownRight,
  ArrowUpRight,
  ArrowsClockwise,
  CaretDown,
  CaretRight,
  ChartLineUp,
  CheckCircle,
  ClockCountdown,
  Copy,
  CurrencyDollar,
  DownloadSimple,
  MagnifyingGlass,
  ShieldCheck,
  Stack,
  WarningCircle,
} from "@phosphor-icons/react";
import { toast } from "sonner";
import {
  fetchMetrics,
  verifyChain,
  type ChainVerification,
  type MetricWindow,
  type MetricsPayload,
} from "../metrics";
import { fetchSystemStatus, type SystemStatus } from "../lib/status";
import {
  fetchAuditExplorer,
  type AuditExplorerRow,
  type AuditQuery,
} from "../lib/audit";
import { fetchRepositories, type Repository } from "../lib/repos";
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

const WINDOWS: ReadonlyArray<{ readonly key: MetricWindow; readonly label: string }> = [
  { key: "24h", label: "24h" },
  { key: "7d", label: "7d" },
  { key: "30d", label: "30d" },
  { key: "all", label: "All" },
];

function statusLabel(status: string): string {
  return STATUS_LABEL[status] ?? status.replaceAll("_", " ").toLowerCase();
}

function percent(value: number | null): string {
  return value === null ? "No data" : Math.round(value * 100) + "%";
}

function money(value: number | null): string {
  return value === null ? "No data" : "$" + value.toFixed(4);
}

function minutes(value: number | null): string {
  return value === null ? "No data" : value.toFixed(1) + " min";
}

function formatTime(value: string | null | undefined): string {
  if (!value) return "not recorded";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "not recorded" : date.toLocaleString();
}

function MetricCard({
  icon,
  label,
  value,
  note,
  source,
  tone = "neutral",
}: {
  readonly icon: React.ReactNode;
  readonly label: string;
  readonly value: string;
  readonly note: string;
  readonly source?: { readonly href: string; readonly label: string };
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
      {source && (
        <a className="metric-source" href={source.href}>
          {source.label} <ArrowUpRight size={11} />
        </a>
      )}
    </motion.div>
  );
}

function HealthStrip({ status }: { readonly status: SystemStatus | null }) {
  if (!status) {
    return (
      <section className="health-strip" aria-label="Operational health">
        <div className="health-placeholder">Waiting for the status endpoint.</div>
      </section>
    );
  }
  const providerState =
    status.providers.length === 0
      ? "unknown"
      : status.providers.every((provider) => provider.configured)
        ? "configured"
        : "partial";
  return (
    <section className="health-strip" aria-label="Operational health" data-status={status.status}>
      <span className={"health-pill " + (status.database ? "is-ok" : "is-bad")}>
        {status.database ? <CheckCircle size={13} weight="fill" /> : <WarningCircle size={13} weight="fill" />}
        API {status.api} · DB {status.database ? "reachable" : "unavailable"}
      </span>
      <span className="health-pill">Queue {status.queue.pending} pending · {status.queue.running} running</span>
      <span className="health-pill">
        Worker {status.worker.status}
        {status.worker.active_leases > 0 ? " · " + status.worker.active_leases + " lease" : ""}
      </span>
      <span className="health-pill">
        Oldest lease{" "}
        {status.queue.oldest_lease_age_seconds === null
          ? "none"
          : Math.round(status.queue.oldest_lease_age_seconds) + "s"}
      </span>
      <span className={"health-pill " + (providerState === "configured" ? "is-ok" : "is-unknown")}>
        Providers {providerState}
      </span>
      <span className="health-meta">Checked {formatTime(status.checked_at)}</span>
    </section>
  );
}

function AuditExplorer() {
  const [ticketInput, setTicketInput] = useState("");
  const [actorInput, setActorInput] = useState("");
  const [eventInput, setEventInput] = useState("");
  const [query, setQuery] = useState<AuditQuery>({ limit: 50, offset: 0 });
  const [rows, setRows] = useState<AuditExplorerRow[]>([]);
  const [total, setTotal] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<number | null>(null);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    fetchAuditExplorer(query)
      .then((result) => {
        if (!active) return;
        setRows(result.rows);
        setTotal(result.total);
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : "Could not load the audit ledger");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [query, reload]);

  function applyFilters(event: FormEvent) {
    event.preventDefault();
    setExpanded(null);
    setQuery({
      ...(ticketInput.trim() ? { ticketId: ticketInput.trim() } : {}),
      ...(actorInput.trim() ? { actor: actorInput.trim() } : {}),
      ...(eventInput.trim() ? { event: eventInput.trim() } : {}),
      limit: 50,
      offset: 0,
    });
  }

  function clearFilters() {
    setTicketInput("");
    setActorInput("");
    setEventInput("");
    setExpanded(null);
    setQuery({ limit: 50, offset: 0 });
  }

  function exportRows() {
    const blob = new Blob([JSON.stringify(rows, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "audit-export.json";
    anchor.click();
    URL.revokeObjectURL(url);
  }

  function copyHash(hash: string) {
    if (navigator.clipboard) {
      void navigator.clipboard.writeText(hash).then(
        () => toast.success("Row hash copied."),
        () => toast.error("Could not copy the hash."),
      );
    }
  }

  return (
    <section id="audit-explorer" className="panel audit-explorer-panel" aria-label="Audit explorer">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Immutable ledger / source of truth</p>
          <h2>Audit explorer</h2>
          <p className="section-lede">Search every chain row by ticket, actor, or event; expand a row or export the visible page.</p>
        </div>
        <span className="section-aside">{total === null ? "loading" : total + " matching rows"}</span>
      </div>

      <form className="audit-filters" onSubmit={applyFilters}>
        <label className="form-field">
          <span>Ticket id</span>
          <input
            value={ticketInput}
            onChange={(event) => setTicketInput(event.target.value)}
            placeholder="ticket-1"
          />
        </label>
        <label className="form-field">
          <span>Actor</span>
          <input
            value={actorInput}
            onChange={(event) => setActorInput(event.target.value)}
            placeholder="human"
          />
        </label>
        <label className="form-field">
          <span>Event</span>
          <input
            value={eventInput}
            onChange={(event) => setEventInput(event.target.value)}
            placeholder="review.requested"
          />
        </label>
        <div className="audit-filter-actions">
          <button type="submit" className="btn btn-primary">
            <MagnifyingGlass size={14} /> Search
          </button>
          <button type="button" className="btn" onClick={clearFilters}>
            Clear
          </button>
          <button type="button" className="btn" onClick={() => setReload((value) => value + 1)}>
            <ArrowsClockwise size={14} /> Refresh
          </button>
          <button type="button" className="btn" onClick={exportRows} disabled={rows.length === 0}>
            <DownloadSimple size={14} /> Export JSON
          </button>
        </div>
      </form>

      {error && <ErrorState message={error} onRetry={() => setReload((value) => value + 1)} />}
      {loading && <p className="loading-state">Reading audit rows…</p>}
      {!loading && !error && rows.length === 0 && (
        <p className="loading-state">No audit rows match those filters.</p>
      )}
      {!loading && !error && rows.length > 0 && (
        <div className="audit-table-wrap">
          <table className="audit-table">
            <caption>Audit ledger rows, newest first</caption>
            <thead>
              <tr>
                <th scope="col">Seq</th>
                <th scope="col">Time</th>
                <th scope="col">Event</th>
                <th scope="col">Actor</th>
                <th scope="col">Ticket</th>
                <th scope="col">Evidence</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <AuditRowItem
                  key={row.seq}
                  row={row}
                  expanded={expanded === row.seq}
                  onToggle={() => setExpanded(expanded === row.seq ? null : row.seq)}
                  onCopy={() => copyHash(row.row_hash)}
                />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function AuditRowItem({
  row,
  expanded,
  onToggle,
  onCopy,
}: {
  readonly row: AuditExplorerRow;
  readonly expanded: boolean;
  readonly onToggle: () => void;
  readonly onCopy: () => void;
}) {
  return (
    <>
      <tr className="audit-explorer-row" data-seq={row.seq}>
        <td className="mono">{row.seq}</td>
        <td>{formatTime(row.ts)}</td>
        <td><code>{row.event}</code></td>
        <td>{row.actor}</td>
        <td>
          {row.ticket_id ? (
            <a className="ticket-deep-link" href={`/t/${encodeURIComponent(row.ticket_id)}?tab=audit`}>
              {row.ticket_id.slice(0, 8)}
            </a>
          ) : (
            "—"
          )}
        </td>
        <td className="audit-row-actions">
          <button type="button" className="icon-button" onClick={onToggle} aria-label={`Expand row ${row.seq}`} aria-expanded={expanded}>
            {expanded ? <CaretDown size={14} /> : <CaretRight size={14} />}
          </button>
          <button type="button" className="icon-button" onClick={onCopy} aria-label={`Copy row hash ${row.seq}`}>
            <Copy size={14} />
          </button>
        </td>
      </tr>
      {expanded && (
        <tr className="audit-explorer-detail">
          <td colSpan={6}>
            <div className="audit-detail-grid">
              <div>
                <span className="field-label">Row hash</span>
                <code className="hash-full">{row.row_hash}</code>
              </div>
              <div>
                <span className="field-label">Payload</span>
                <pre>{JSON.stringify(row.payload, null, 2)}</pre>
              </div>
              {row.ticket_id && (
                <a className="ticket-deep-link" href={`/t/${encodeURIComponent(row.ticket_id)}?tab=audit`}>
                  Open ticket audit tab <ArrowUpRight size={12} />
                </a>
              )}
            </div>
          </td>
        </tr>
      )}
    </>
  );
}

export function Metrics() {
  const [metrics, setMetrics] = useState<MetricsPayload | null>(null);
  const [chain, setChain] = useState<ChainVerification | null>(null);
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [repos, setRepos] = useState<Repository[]>([]);
  const [window, setWindow] = useState<MetricWindow>("all");
  const [repoFilter, setRepoFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    Promise.allSettled([
      fetchMetrics(window, repoFilter || null),
      verifyChain(),
      fetchSystemStatus(),
      fetchRepositories(),
    ])
      .then(([metricsResult, chainResult, statusResult, reposResult]) => {
        if (!active) return;
        if (metricsResult.status === "fulfilled") setMetrics(metricsResult.value);
        if (chainResult.status === "fulfilled") setChain(chainResult.value);
        if (statusResult.status === "fulfilled") setStatus(statusResult.value);
        if (reposResult.status === "fulfilled") setRepos(reposResult.value);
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
  }, [window, repoFilter, reload]);

  const distribution = useMemo(() => {
    const entries = Object.entries(metrics?.tickets_by_status ?? {});
    const ordered = STATUS_ORDER.flatMap((status) => {
      const found = entries.find(([key]) => key === status);
      return found ? [found] : [];
    });
    const rest = entries.filter(([key]) => !STATUS_ORDER.includes(key as (typeof STATUS_ORDER)[number]));
    return [...ordered, ...rest];
  }, [metrics]);

  const total = Math.max(1, distribution.reduce((sum, [, count]) => sum + count, 0));
  const merged = metrics?.tickets_merged ?? 0;
  const active = metrics?.tickets_active ?? 0;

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
            <strong>{chain?.anchored ? "Anchored" : "SHA-256"}</strong>
          </div>
        </div>
      </header>

      <div className="metrics-controls">
        <div className="window-selector" role="group" aria-label="Time window">
          {WINDOWS.map((item) => (
            <button
              key={item.key}
              type="button"
              className={window === item.key ? "is-active" : undefined}
              aria-pressed={window === item.key}
              onClick={() => setWindow(item.key)}
            >
              {item.label}
            </button>
          ))}
        </div>
        <label className="repo-scope">
          <span>Repository scope</span>
          <select value={repoFilter} onChange={(event) => setRepoFilter(event.target.value)}>
            <option value="">All repositories</option>
            {repos.map((repo) => (
              <option key={repo.id} value={repo.id}>
                {repo.name}
              </option>
            ))}
          </select>
        </label>
      </div>

      <HealthStrip status={status} />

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
            {metrics.window !== "all" ? " · " + metrics.window + " window" : " · all time"}
          </p>
          {!metrics.has_data && (
            <p className="metrics-empty-note">No data yet in this window. Rates stay empty rather than inventing a number.</p>
          )}

          <section className="metric-grid" aria-label="Outcome scorecard">
            <MetricCard
              icon={<Stack size={21} weight="fill" />}
              label="Tickets through studio"
              value={String(metrics.tickets_total)}
              note={`${active} active · ${merged} merged`}
              tone="copper"
              source={{ href: "/", label: "Open studio floor" }}
            />
            <MetricCard
              icon={<CurrencyDollar size={21} weight="fill" />}
              label="Cost per merged ticket"
              value={money(metrics.cost_per_merged_ticket_usd)}
              note={`${money(metrics.total_cost_usd)} total ledger spend`}
              source={{ href: "/repositories", label: "Repository budgets" }}
            />
            <MetricCard
              icon={<ClockCountdown size={21} weight="fill" />}
              label="Review minutes"
              value={minutes(metrics.review_minutes_median)}
              note={`${minutes(metrics.review_minutes_avg)} average · median shown`}
              tone="good"
            />
            <MetricCard
              icon={<ShieldCheck size={21} weight="fill" />}
              label="Change failure rate"
              value={percent(metrics.change_failure_rate)}
              note={`${metrics.tickets_reverted} reverted · ${metrics.tickets_merged} merged`}
              tone={(metrics.change_failure_rate ?? 0) > 0.2 ? "danger" : "good"}
            />
            <MetricCard
              icon={<ChartLineUp size={21} weight="fill" />}
              label="Pass@1"
              value={percent(metrics.pass_at_1)}
              note="merged tickets on the first attempt"
            />
            <MetricCard
              icon={<ClockCountdown size={21} weight="fill" />}
              label="WIP review pressure"
              value={String(metrics.wip_review_pressure)}
              note="tickets in review or human review"
              tone={metrics.wip_review_pressure > 5 ? "danger" : "neutral"}
            />
            <MetricCard
              icon={<WarningCircle size={21} weight="fill" />}
              label="Blocked / tampered"
              value={`${metrics.tickets_blocked} / ${metrics.tickets_tampered}`}
              note="requires a human gate"
              tone={metrics.tickets_tampered > 0 ? "danger" : "neutral"}
            />
            <MetricCard
              icon={<ArrowsClockwise size={21} weight="fill" />}
              label="Rework rate"
              value={percent(metrics.rework_rate)}
              note="tickets requiring a second attempt"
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
              {distribution.length === 0 ? (
                <p className="loading-state">No tickets yet.</p>
              ) : (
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
              )}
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
                  <p className="chain" data-ok={String(chain?.ok ?? false)} data-anchored={String(chain?.anchored ?? false)}>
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
                  <span className="field-label">Anchored</span>
                  <strong>{chain?.anchored ? "Yes" : "No"}</strong>
                </div>
                <div>
                  <span className="field-label">First bad seq</span>
                  <strong>{chain?.first_bad_seq === null || chain?.first_bad_seq === undefined ? "None" : chain.first_bad_seq}</strong>
                </div>
                <div>
                  <span className="field-label">Last checked</span>
                  <strong>{formatTime(status?.checked_at)}</strong>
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

          {metrics.by_repo.length > 0 && (
            <section id="repo-scorecard" className="panel repo-scorecard" aria-label="Per-repository outcome metrics">
              <div className="section-heading">
                <div>
                  <p className="eyebrow">Grouped by repository</p>
                  <h2>Repository scorecard</h2>
                </div>
                <span className="section-aside">{metrics.window === "all" ? "all time" : metrics.window}</span>
              </div>
              <div className="repo-metric-table-wrap">
                <table className="repo-metric-table">
                  <caption>Outcome metrics per repository</caption>
                  <thead>
                    <tr>
                      <th scope="col">Repository</th>
                      <th scope="col">Tickets</th>
                      <th scope="col">Spend</th>
                      <th scope="col">$/merged</th>
                      <th scope="col">Review median</th>
                      <th scope="col">Change failure</th>
                      <th scope="col">Pass@1</th>
                      <th scope="col">WIP</th>
                    </tr>
                  </thead>
                  <tbody>
                    {metrics.by_repo.map((row) => (
                      <tr key={row.repo_id}>
                        <td>{row.name}</td>
                        <td>{row.tickets_total}</td>
                        <td>${row.total_cost_usd.toFixed(2)}</td>
                        <td>{money(row.cost_per_merged_ticket_usd)}</td>
                        <td>{minutes(row.review_minutes_median)}</td>
                        <td>{percent(row.change_failure_rate)}</td>
                        <td>{percent(row.pass_at_1)}</td>
                        <td>{row.wip_review_pressure}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          <AuditExplorer />
        </>
      )}

    </div>
  );
}
