import { useEffect, useMemo, useState, type CSSProperties } from "react";
import { motion } from "motion/react";
import {
  ArrowLeft,
  ArrowSquareOut,
  Check,
  CheckCircle,
  CircleNotch,
  CurrencyDollar,
  GitBranch,
  LockKey,
  ShieldCheck,
  Sparkle,
  WarningCircle,
  XCircle,
} from "@phosphor-icons/react";
import { toast } from "sonner";
import {
  fetchCockpit,
  tamperEvidence,
  type GateCheckRow,
  type SpecContract,
  type StageRow,
  type TamperRow,
  type TicketDetail,
  type VisualDiff,
} from "../cockpit";

function statusIcon(status: string) {
  if (status === "pass") return <CheckCircle size={16} weight="fill" />;
  if (status === "fail") return <XCircle size={16} weight="fill" />;
  return <CircleNotch size={16} />;
}

function VisualDiffView({ visual }: { readonly visual: VisualDiff }) {
  const [position, setPosition] = useState(50);
  const style = { clipPath: `inset(0 0 0 ${position}%)` } satisfies CSSProperties;
  return (
    <figure className="visual-diff">
      <div className="visual-stage" style={{ aspectRatio: `${visual.width} / ${visual.height}` }}>
        <img className="visual-before" src={visual.before_url} alt="Before screenshot" />
        <img className="visual-after" src={visual.after_url} alt="After screenshot" style={style} />
      </div>
      <input
        type="range"
        min="0"
        max="100"
        value={position}
        className="visual-slider"
        aria-label="Before and after slider position"
        onInput={(event) => setPosition(Number(event.currentTarget.value))}
        onChange={(event) => setPosition(Number(event.target.value))}
      />
      <figcaption>
        Visual diff: {visual.pixel_delta_percent.toFixed(2)}% pixels changed ({visual.width}×{visual.height})
      </figcaption>
    </figure>
  );
}

function TamperBanner({ row }: { readonly row: TamperRow }) {
  return (
    <div className="tamper-banner" role="alert" data-tamper="true">
      <strong>Tamper detected — sealed test integrity breach</strong>
      <p>{row.question}</p>
      {tamperEvidence(row).map((line) => (
        <p key={line} className="tamper-line">
          {line}
        </p>
      ))}
    </div>
  );
}

function SpecColumn({
  ticket,
  spec,
}: {
  readonly ticket: TicketDetail;
  readonly spec: SpecContract | null;
}) {
  return (
    <article className="column spec">
      <div className="column-heading">
        <span className="column-kicker">01 / Brief</span>
        <h2>Specification</h2>
      </div>
      <p className="ticket-title">{ticket.title}</p>
      {spec !== null && (
        <>
          <p className="spec-goal">{spec.goal}</p>
          <ul className="spec-requirements">
            {spec.requirements.map((requirement) => (
              <li key={requirement.id}>
                <span className="req-id">{requirement.id}</span>
                <span>
                  {requirement.text} — <span className="mono">{requirement.observable_check}</span>
                </span>
              </li>
            ))}
          </ul>
          {spec.allowed_paths && spec.allowed_paths.length > 0 && (
            <p className="spec-paths">
              <span className="field-label">Allowed paths</span>
              {spec.allowed_paths.join(", ")}
            </p>
          )}
        </>
      )}
      {ticket.pr_url && /^https?:\/\//.test(ticket.pr_url) && (
        <a className="pr-link" href={ticket.pr_url} target="_blank" rel="noopener noreferrer">
          <span>Draft pull request</span>
          <ArrowSquareOut size={14} />
        </a>
      )}
    </article>
  );
}

function DiffColumn({
  diffText,
  tamper,
}: {
  readonly diffText: string;
  readonly tamper: ReadonlyArray<TamperRow>;
}) {
  return (
    <article className="column diff">
      <div className="column-heading">
        <span className="column-kicker">02 / Patch</span>
        <h2>Diff &amp; sealed tests</h2>
      </div>
      <p className="sealed-note">
        tests/acceptance/ is read-only · tests/golden/ is read-only
      </p>
      {tamper.map((row) => (
        <TamperBanner key={row.id} row={row} />
      ))}
      <div className="diff-text" role="region" aria-label="Patch diff">
        {(diffText || "(no diff recorded yet)").split("\n").map((line, index) => {
          const className = line.startsWith("+")
            ? "diff-line diff-line-add"
            : line.startsWith("-")
              ? "diff-line diff-line-del"
              : line.startsWith("@@")
                ? "diff-line diff-line-hunk"
                : "diff-line";
          return (
            <span key={`${index}-${line.slice(0, 8)}`} className={className}>
              {line}
              {"\n"}
            </span>
          );
        })}
      </div>
    </article>
  );
}

function EvidenceColumn({
  ticketId,
  ticket,
  stages,
  checks,
  visual,
  onTransition,
  busy,
}: {
  readonly ticketId: string;
  readonly ticket: TicketDetail;
  readonly stages: ReadonlyArray<StageRow>;
  readonly checks: ReadonlyArray<GateCheckRow>;
  readonly visual: VisualDiff | null;
  readonly onTransition: (to: "MERGING" | "BUILDING" | "REJECTED", reason: string) => void;
  readonly busy: boolean;
}) {
  const canDecide = ticket.status === "HUMAN_REVIEW" && !busy;
  return (
    <article className="column evidence">
      <div className="column-heading">
        <span className="column-kicker">03 / Proof</span>
        <h2>Evidence</h2>
      </div>
      <p className="evidence-spend">Spend: ${ticket.cost_spent_usd.toFixed(4)} / ${ticket.max_cost_usd.toFixed(2)}</p>
      <ul className="stage-list">
        {stages.map((stage) => (
          <li key={stage.id}>
            <span className="stage-role">{stage.role}</span>
            <span>
              attempt {stage.attempt} · {stage.outcome}
            </span>
            <span className="stage-cost">${Number(stage.usd_cost).toFixed(4)}</span>
          </li>
        ))}
      </ul>
      <ul className="gate-checks">
        {checks.map((check) => (
          <li key={check.id} className={`gate-check-${check.status}`}>
            <span className="gate-check-icon">{statusIcon(check.status)}</span>
            <span>
              {check.name}: {check.status} (exit {check.exit_code ?? "n/a"})
            </span>
          </li>
        ))}
      </ul>
      {visual !== null && <VisualDiffView visual={visual} />}
      <div className="decision-bar">
        <button
          type="button"
          className="decision decision-approve"
          data-decision="approve"
          disabled={!canDecide}
          onClick={() => onTransition("MERGING", "Approved from cockpit")}
        >
          {busy ? <CircleNotch size={15} className="spin" /> : <Check size={15} weight="bold" />}
          Approve
        </button>
        <button
          type="button"
          className="decision decision-changes"
          data-decision="request-changes"
          disabled={!canDecide}
          onClick={() => onTransition("BUILDING", "Requested changes from cockpit")}
        >
          <Sparkle size={15} />
          Request changes
        </button>
        <button
          type="button"
          className="decision decision-reject"
          data-decision="reject"
          disabled={!canDecide}
          onClick={() => onTransition("REJECTED", "Rejected from cockpit")}
        >
          <XCircle size={15} />
          Reject
        </button>
      </div>
      <details className="trace-drawer">
        <summary>Trace</summary>
        {stages.map((stage) => (
          <p key={stage.id}>
            {stage.role} · attempt {stage.attempt} · in {stage.input_tokens} / out {stage.output_tokens} tok · $
            {Number(stage.usd_cost).toFixed(4)} · {stage.latency_ms} ms
          </p>
        ))}
      </details>
      <p className="evidence-footnote">
        Human action is required for state transition. The audit chain records every decision. ({ticketId.slice(0, 8)})
      </p>
    </article>
  );
}

export function Cockpit({ ticketId }: { readonly ticketId: string }) {
  const [data, setData] = useState<Awaited<ReturnType<typeof fetchCockpit>> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let active = true;
    setLoading(true);
    fetchCockpit(ticketId)
      .then((payload) => {
        if (active) setData(payload);
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : "Could not load this case");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [ticketId, refresh]);

  const ticket = data?.ticket ?? null;
  const checks = data?.checks ?? [];

  const proofSummary = useMemo(() => {
    const passing = checks.filter((check) => check.status === "pass").length;
    return { passing, total: checks.length };
  }, [checks]);

  async function transition(to: "MERGING" | "BUILDING" | "REJECTED", reason: string) {
    setBusy(true);
    const token = window.localStorage.getItem("studio.humanToken") ?? "";
    try {
      const response = await fetch(`/api/v1/tickets/${encodeURIComponent(ticketId)}/transition`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({ to, actor: "human", reason }),
      });
      if (response.ok) {
        toast.success("Decision recorded", { description: "The audit chain now holds this action." });
        setRefresh((value) => value + 1);
      } else {
        const payload = (await response.json().catch(() => ({}))) as { message?: string };
        toast.error("Decision failed", { description: payload.message ?? `HTTP ${response.status}` });
      }
    } catch (err) {
      toast.error("Decision failed", { description: err instanceof Error ? err.message : "Network error" });
    } finally {
      setBusy(false);
    }
  }

  if (loading) {
    return (
      <div className="page-view">
        <div className="skeleton skeleton-title" />
        <div className="skeleton skeleton-wide" />
      </div>
    );
  }
  if (error || ticket === null) {
    return (
      <div className="page-view">
        <div className="inline-banner inline-banner-danger" role="alert">
          <WarningCircle size={18} /> {error ?? "Ticket not found."}
        </div>
        <a className="back-link" href="/">
          <ArrowLeft size={15} /> Back to Studio Floor
        </a>
      </div>
    );
  }

  return (
    <div className="page-view">
      <header className="cockpit-header">
        <div>
          <a className="back-link" href="/">
            <ArrowLeft size={15} /> Studio Floor
          </a>
          <p className="eyebrow">Case dossier / human decision required</p>
          <h1>{ticket.title}</h1>
          <div className="ticket-meta">
            <span className={`status-chip status-${ticket.status.toLowerCase()}`}>
              <span className="status-dot" /> {ticket.status.replaceAll("_", " ")}
            </span>
            <span className="chip">{ticket.lane}</span>
            <span className="chip">Risk · {ticket.risk_tier}</span>
            <span className="chip chip-mono">
              <GitBranch size={13} /> {ticket.id.slice(0, 8)}
            </span>
          </div>
        </div>
        <div className="cockpit-right-meta">
          <div className="proof-readout">
            <ShieldCheck size={22} weight="fill" />
            <div>
              <span className="field-label">Machine proof</span>
              <strong>
                {proofSummary.passing} / {proofSummary.total} checks green
              </strong>
            </div>
          </div>
          <div className="proof-readout">
            <CurrencyDollar size={22} weight="fill" />
            <div>
              <span className="field-label">Spend</span>
              <strong>
                ${ticket.cost_spent_usd.toFixed(4)} <span>/ ${ticket.max_cost_usd.toFixed(2)}</span>
              </strong>
            </div>
          </div>
        </div>
      </header>

      <motion.div className="proof-rail" initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
        {checks.length === 0 ? (
          <div className="proof-node proof-node-pending">
            <span className="proof-line" />
            <span className="proof-label">Proof pending</span>
          </div>
        ) : (
          checks.map((check, index) => (
            <div
              key={check.id}
              className={`proof-node proof-${check.status}`}
              style={{ flex: 1 }}
              title={`${check.name}: ${check.status}`}
            >
              <span className="proof-line" style={{ animationDelay: `${index * 50}ms` }} />
              <span className="proof-dot" />
              <span className="proof-label">{check.name}</span>
            </div>
          ))
        )}
      </motion.div>

      <section className="cockpit" aria-label="Spec to PR review">
        <SpecColumn ticket={ticket} spec={data?.spec ?? null} />
        <DiffColumn diffText={data?.diff ?? ""} tamper={data?.tamper ?? []} />
        <EvidenceColumn
          ticketId={ticketId}
          ticket={ticket}
          stages={data?.stages ?? []}
          checks={checks}
          visual={data?.visual ?? null}
          onTransition={transition}
          busy={busy}
        />
      </section>
      {loading && <p className="sr-only">Loading case evidence</p>}
    </div>
  );
}
