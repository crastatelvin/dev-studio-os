import { useEffect, useMemo, useState } from "react";
import { motion } from "motion/react";
import {
  ArrowUpRight,
  LockKey,
  Plus,
  ShieldCheck,
  Sparkle,
  WarningCircle,
} from "@phosphor-icons/react";
import {
  fetchTickets,
  LANES,
  reviewLoad,
  ticketsByLane,
  WIP_REVIEW_CAP,
  type TicketRow,
} from "../board";

const LANDING_STAGES = ["intake", "spec", "tests", "build", "check", "review", "human"] as const;

const STATUS_LABEL: Record<string, string> = {
  INTAKE: "Intake",
  SPEC_DRAFTING: "Drafting spec",
  SPEC_REVIEW: "Spec review",
  SPEC_APPROVED: "Spec approved",
  TEST_AUTHORING: "Authoring tests",
  TESTS_SEALED: "Sealed",
  BUILDING: "Building",
  CHECKING: "Checking",
  REVIEWING: "Review",
  MERGING: "Merging",
  HUMAN_REVIEW: "Human judgment",
  BLOCKED_HUMAN: "Blocked",
  BLOCKED_TAMPER: "Tamper flagged",
  MERGED: "Merged",
  REJECTED: "Rejected",
  REVERTED: "Reverted",
};

function displayStatus(status: string): string {
  return STATUS_LABEL[status] ?? status.replaceAll("_", " ");
}

function TicketCard({
  ticket,
  onOpenCockpit,
  index,
}: {
  ticket: TicketRow;
  onOpenCockpit: (ticketId: string) => void;
  index: number;
}) {
  const caseNumber = ticket.id.slice(-4).toUpperCase();
  return (
    <motion.article
      className="card"
      layout
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: Math.min(index * 0.035, 0.18), duration: 0.22, ease: [0.16, 1, 0.3, 1] }}
      whileHover={{ y: -2 }}
    >
      <div className="card-topline">
        <span className="case-serial">CASE / {caseNumber}</span>
        <span className={`card-status status-${ticket.status.toLowerCase()}`}>
          <span className="status-dot" />
          {displayStatus(ticket.status)}
        </span>
      </div>
      <a
        href={`/t/${encodeURIComponent(ticket.id)}`}
        className="card-title"
        onClick={(event) => {
          event.preventDefault();
          onOpenCockpit(ticket.id);
        }}
      >
        {ticket.title}
        <ArrowUpRight size={14} aria-hidden="true" />
      </a>
      <div className="card-meta">
        <span className="cost">{`$${ticket.cost_spent_usd.toFixed(4)} / $${ticket.max_cost_usd.toFixed(2)}`}</span>
        <span className="lock">
          <LockKey size={12} aria-hidden="true" />
          {ticket.branch_name ? `branch ${ticket.branch_name}` : "unlocked"}
        </span>
      </div>
      <div className="card-progress" aria-hidden="true">
        <span
          style={{
            width: `${Math.min(100, (ticket.cost_spent_usd / Math.max(ticket.max_cost_usd, 0.01)) * 100)}%`,
          }}
        />
      </div>
    </motion.article>
  );
}

export function Board({
  onOpenCockpit,
  onNewTicket,
  repoId,
  refreshKey = 0,
}: {
  readonly onOpenCockpit: (ticketId: string) => void;
  readonly onNewTicket: () => void;
  readonly repoId: string | null;
  readonly refreshKey?: number;
}) {
  const [tickets, setTickets] = useState<TicketRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    fetchTickets(repoId ? { repoId } : {})
      .then((rows) => {
        if (active) setTickets(rows);
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : "Could not load the studio floor");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [repoId, refreshKey]);

  const load = useMemo(() => reviewLoad(tickets), [tickets]);
  const byLane = useMemo(() => ticketsByLane(tickets), [tickets]);
  const activeCount = tickets.filter((ticket) => !["MERGED", "REJECTED", "REVERTED"].includes(ticket.status)).length;
  const spend = tickets.reduce((total, ticket) => total + ticket.cost_spent_usd, 0);

  return (
    <div className="page-view">
      <header className="page-header">
        <div>
          <p className="eyebrow">Studio / live operations</p>
          <h1>Studio Floor</h1>
          <p className="lede">Every case, every proof, one human in command.</p>
        </div>
        <div className="header-actions">
          <div className="stat-chip">
            <span className="stat-chip-label">Active</span>
            <strong>{activeCount}</strong>
          </div>
          <div className="stat-chip">
            <span className="stat-chip-label">Spend</span>
            <strong>${spend.toFixed(2)}</strong>
          </div>
          <button type="button" className="btn btn-primary" onClick={onNewTicket}>
            <Plus size={15} weight="bold" />
            New ticket
          </button>
        </div>
      </header>

      <section className="board-toolbar" aria-label="Studio health">
        <div className="board-pressure">
          <div className="wip-meter" data-wip={String(load.count)}>
            WIP review load: {load.count} / {WIP_REVIEW_CAP}
          </div>
          <div className="wip-bar" aria-hidden="true">
            {Array.from({ length: WIP_REVIEW_CAP }, (_, index) => (
              <span key={index} className={index < load.count ? "is-filled" : undefined} />
            ))}
          </div>
        </div>
        <div className="board-legend">
          <span>
            <ShieldCheck size={14} weight="fill" /> Evidence-gated
          </span>
          <span>
            <Sparkle size={14} weight="fill" /> Cross-family review
          </span>
          <span className="legend-live">
            <span className="live-dot" /> Human-led
          </span>
        </div>
      </section>

      {error && (
        <div className="inline-banner inline-banner-danger" role="alert">
          <WarningCircle size={18} /> {error}
        </div>
      )}

      <section className="flow-board" aria-label="Studio flow board" aria-busy={loading}>
        {LANDING_STAGES.map((stageKey, stageIndex) => {
          const lane = LANES.find((entry) => entry.key === stageKey);
          const items = byLane[stageKey] ?? [];
          if (!lane) return null;
          return (
            <motion.div
              key={lane.key}
              className={`lane lane--${lane.key}`}
              data-lane={lane.key}
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: stageIndex * 0.025, duration: 0.24, ease: [0.16, 1, 0.3, 1] }}
            >
              <header className="lane-head">
                <span className="lane-index">{String(stageIndex + 1).padStart(2, "0")}</span>
                <h2>
                  {lane.label}
                  <span className="lane-count">({items.length})</span>
                </h2>
              </header>
              {loading && <div className="skeleton skeleton-card" />}
              {!loading && items.length === 0 && (
                <p className="lane-empty">{stageIndex === 0 ? "Quiet. New work lands here." : "No cases in this stage."}</p>
              )}
              {!loading &&
                items.map((ticket, index) => (
                  <TicketCard key={ticket.id} ticket={ticket} index={index} onOpenCockpit={onOpenCockpit} />
                ))}
            </motion.div>
          );
        })}
      </section>

    </div>
  );
}
