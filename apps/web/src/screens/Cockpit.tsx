import { useEffect, useMemo, useState, type CSSProperties } from "react";
import { motion } from "motion/react";
import {
  ArrowLeft,
  ArrowSquareOut,
  Check,
  CheckCircle,
  CircleNotch,
  Copy,
  CurrencyDollar,
  FileText,
  GitBranch,
  LockKey,
  MagnifyingGlass,
  ShieldCheck,
  Sparkle,
  WarningCircle,
  XCircle,
} from "@phosphor-icons/react";
import { toast } from "sonner";
import { ApiError } from "../lib/api";
import { actionForMove, type CockpitAction } from "../lib/cockpitActions";
import { fetchLegalMoves, transitionTicket } from "../lib/tickets";
import type { AuditRow } from "../lib/audit";
import { fileFromDiffLine, parseDiffSummary, slugForPath, tamperPaths, tamperSealPair } from "../lib/diff";
import { DecisionDialog } from "../components/DecisionDialog";
import { Drawer } from "../components/Drawer";
import { ErrorState } from "../components/States";
import {
  fetchCockpit,
  fetchStageChecks,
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

async function copyText(text: string, label: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(text);
    toast.success(label + " copied.");
  } catch {
    toast.error("Could not copy to the clipboard.");
  }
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
  const lines = tamperEvidence(row);
  const paths = tamperPaths(lines);
  const seals = tamperSealPair(row.context);
  return (
    <div className="tamper-banner" role="alert" data-tamper="true">
      <strong>Tamper detected — sealed test integrity breach</strong>
      <p>{row.question}</p>
      {paths.length > 0 && (
        <div className="tamper-paths">
          <span className="field-label">Affected paths</span>
          <ul>
            {paths.map((path) => <li key={path}><code>{path}</code></li>)}
          </ul>
        </div>
      )}
      {(seals.expected !== null || seals.actual !== null) && (
        <dl className="tamper-seals">
          <div><dt>Expected seal</dt><dd className="mono">{seals.expected ?? "not recorded"}</dd></div>
          <div><dt>Actual seal</dt><dd className="mono">{seals.actual ?? "not recorded"}</dd></div>
        </dl>
      )}
      {lines.map((line) => (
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
          <div className="spec-tools">
            <button type="button" className="mini-copy" onClick={() => void copyText(JSON.stringify(spec, null, 2), "Specification")}>
              <Copy size={12} /> Copy spec
            </button>
          </div>
          <p className="spec-goal">{spec.goal}</p>
          <ul className="spec-requirements">
            {spec.requirements.map((requirement) => (
              <li key={requirement.id}>
                <span className="req-id">{requirement.id}</span>
                <span>
                  {requirement.text} — <span className="mono">{requirement.observable_check}</span>
                </span>
                <button
                  type="button"
                  className="mini-copy req-copy"
                  aria-label={"Copy requirement " + requirement.id}
                  onClick={() => void copyText(requirement.id + ": " + requirement.text + " — " + requirement.observable_check, "Requirement " + requirement.id)}
                >
                  <Copy size={11} />
                </button>
              </li>
            ))}
          </ul>
          {spec.allowed_paths && spec.allowed_paths.length > 0 && (
            <p className="spec-paths">
              <span className="field-label">Allowed paths</span>
              {spec.allowed_paths.join(", ")}
            </p>
          )}
          {spec.out_of_scope && spec.out_of_scope.length > 0 && (
            <div className="spec-block">
              <span className="field-label">Out of scope</span>
              <ul>
                {spec.out_of_scope.map((item) => <li key={item}>{item}</li>)}
              </ul>
            </div>
          )}
          {spec.assumptions && spec.assumptions.length > 0 && (
            <div className="spec-block">
              <span className="field-label">Assumptions</span>
              <ul>
                {spec.assumptions.map((item) => <li key={item}>{item}</li>)}
              </ul>
            </div>
          )}
          {spec.test_plan && spec.test_plan.length > 0 && (
            <div className="spec-block">
              <span className="field-label">Test plan</span>
              <ul>
                {spec.test_plan.map((item) => <li key={item}>{item}</li>)}
              </ul>
            </div>
          )}
          <dl className="spec-meta">
            <div><dt>Risk</dt><dd>{spec.risk_lane ?? ticket.lane} · {spec.risk_tier ?? ticket.risk_tier}</dd></div>
            {typeof spec.estimated_loc === "number" && spec.estimated_loc > 0 && (
              <div><dt>Est. size</dt><dd>{spec.estimated_loc} lines{spec.split_required ? " · split required" : ""}</dd></div>
            )}
            <div><dt>Spec approval</dt><dd>{ticket.spec_approved_by ? "Approved by " + ticket.spec_approved_by : "Not recorded"}</dd></div>
            {ticket.spec_approved_at && <div><dt>Approved at</dt><dd>{new Date(ticket.spec_approved_at).toLocaleString()}</dd></div>}
            {ticket.spec_sha && (
              <div>
                <dt>Spec SHA</dt>
                <dd className="mono">
                  {ticket.spec_sha.slice(0, 12)}…{" "}
                  <button type="button" className="mini-copy" aria-label="Copy spec SHA" onClick={() => void copyText(ticket.spec_sha ?? "", "Spec SHA")}>
                    <Copy size={11} />
                  </button>
                </dd>
              </div>
            )}
          </dl>
        </>
      )}
      {spec === null && <p className="loading-state">No approved spec recorded yet.</p>}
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
  const summary = useMemo(() => parseDiffSummary(diffText), [diffText]);
  const seen = new Set<string>();
  const renderedLines = (diffText || "(no diff recorded yet)").split("\n").map((line, index) => {
    const file = fileFromDiffLine(line);
    let anchorId: string | undefined;
    if (file !== null && !seen.has(file)) {
      seen.add(file);
      anchorId = "diff-file-" + slugForPath(file);
    }
    const className = line.startsWith("+")
      ? "diff-line diff-line-add"
      : line.startsWith("-")
        ? "diff-line diff-line-del"
        : line.startsWith("@@")
          ? "diff-line diff-line-hunk"
          : "diff-line";
    return { line, index, className, anchorId };
  });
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
      {summary.files.length > 0 && (
        <>
          <div className="diff-summary" aria-label="Diff summary">
            <span><strong>{summary.files.length}</strong> {summary.files.length === 1 ? "file" : "files"}</span>
            <span className="diff-stat-add">+{summary.added}</span>
            <span className="diff-stat-del">-{summary.removed}</span>
            <span>{summary.totalLines} changed lines</span>
          </div>
          <nav className="diff-files" aria-label="Diff files">
            {summary.files.map((file) => (
              <a key={file.path} className="diff-file-link" href={"#diff-file-" + slugForPath(file.path)}>
                <span>{file.path}</span>
                <small>+{file.added} -{file.removed}</small>
              </a>
            ))}
          </nav>
        </>
      )}
      <div className="diff-text" role="region" aria-label="Patch diff">
        {renderedLines.map(({ line, index, className, anchorId }) => (
          <span key={`${index}-${line.slice(0, 8)}`} id={anchorId} className={className}>
            {line}
            {"\n"}
          </span>
        ))}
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
  actions,
  busy,
  onAction,
  onOpenEvidence,
}: {
  readonly ticketId: string;
  readonly ticket: TicketDetail;
  readonly stages: ReadonlyArray<StageRow>;
  readonly checks: ReadonlyArray<GateCheckRow>;
  readonly visual: VisualDiff | null;
  readonly actions: ReadonlyArray<CockpitAction>;
  readonly busy: boolean;
  readonly onAction: (action: CockpitAction) => void;
  readonly onOpenEvidence: () => void;
}) {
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
      <div className="evidence-actions">
        <button type="button" className="btn" onClick={onOpenEvidence}>
          <MagnifyingGlass size={14} /> Open evidence drawer
        </button>
      </div>
      {actions.length > 0 ? (
        <div className="decision-bar">
          {actions.map((action) => (
            <button
              key={action.key}
              type="button"
              className={action.className}
              data-decision={action.dataDecision}
              disabled={busy}
              onClick={() => onAction(action)}
            >
              {action.tone === "approve" ? <Check size={15} weight="bold" /> : action.tone === "reject" ? <XCircle size={15} /> : <Sparkle size={15} />}
              {action.label}
            </button>
          ))}
        </div>
      ) : (
        <p className="decision-empty">No legal human moves from this state.</p>
      )}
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

const EVIDENCE_TABS = ["Overview", "Stages", "Checks", "Cost", "Raw"] as const;
type EvidenceTab = (typeof EVIDENCE_TABS)[number];

function EvidenceDrawer({
  open,
  onClose,
  ticket,
  stages,
  checks,
  traceText,
}: {
  readonly open: boolean;
  readonly onClose: () => void;
  readonly ticket: TicketDetail;
  readonly stages: ReadonlyArray<StageRow>;
  readonly checks: ReadonlyArray<GateCheckRow>;
  readonly traceText: string;
}) {
  const [tab, setTab] = useState<EvidenceTab>("Overview");
  const [selectedStage, setSelectedStage] = useState<string | null>(stages[0]?.id ?? null);
  const [stageChecks, setStageChecks] = useState<GateCheckRow[] | null>(null);
  const [checksError, setChecksError] = useState<string | null>(null);
  const [checksLoading, setChecksLoading] = useState(false);

  useEffect(() => {
    if (!open) {
      setTab("Overview");
      setSelectedStage(stages[0]?.id ?? null);
    }
  }, [open, stages]);

  useEffect(() => {
    if (selectedStage === null) {
      setStageChecks(null);
      return;
    }
    let active = true;
    setChecksLoading(true);
    setChecksError(null);
    fetchStageChecks(ticket.id, selectedStage)
      .then((rows) => { if (active) setStageChecks(rows); })
      .catch((err: unknown) => {
        if (active) {
          setStageChecks([]);
          setChecksError(err instanceof Error ? err.message : "Could not load stage checks.");
        }
      })
      .finally(() => { if (active) setChecksLoading(false); });
    return () => { active = false; };
  }, [ticket.id, selectedStage]);

  const totalTokens = stages.reduce((sum, stage) => sum + stage.input_tokens + stage.output_tokens, 0);

  return (
    <Drawer open={open} onClose={onClose} title="Evidence" width={540}>
      <div className="evidence-drawer">
        <div className="tablist" role="tablist" aria-label="Evidence sections">
          {EVIDENCE_TABS.map((item) => (
            <button
              key={item}
              type="button"
              role="tab"
              aria-selected={tab === item}
              className={tab === item ? "is-active" : undefined}
              onClick={() => setTab(item)}
            >
              {item}
            </button>
          ))}
        </div>
        <div role="tabpanel" className="tab-panel">
          {tab === "Overview" && (
            <div className="evidence-overview">
              <dl className="detail-list">
                <div><dt>Spend</dt><dd>${ticket.cost_spent_usd.toFixed(4)} / ${ticket.max_cost_usd.toFixed(2)}</dd></div>
                <div><dt>Stages</dt><dd>{stages.length}</dd></div>
                <div><dt>Checks</dt><dd>{checks.length}</dd></div>
                <div><dt>Tokens</dt><dd>{totalTokens.toLocaleString()}</dd></div>
              </dl>
              <div className="evidence-note">
                <FileText size={16} /> Every stage, gate result, and cost line is listed in the tabs above.
              </div>
            </div>
          )}
          {tab === "Stages" && (
            <div className="stage-detail-list">
              {stages.length === 0 ? (
                <p className="loading-state">No stage runs recorded yet.</p>
              ) : stages.map((stage) => (
                <button
                  key={stage.id}
                  type="button"
                  className={"stage-detail" + (selectedStage === stage.id ? " is-selected" : "")}
                  aria-pressed={selectedStage === stage.id}
                  onClick={() => setSelectedStage(stage.id)}
                >
                  <span className="stage-detail-top">
                    <strong>{stage.role}</strong>
                    <span className={`stage-outcome stage-outcome-${stage.outcome}`}>{stage.outcome}</span>
                  </span>
                  <span className="stage-detail-grid">
                    <span>Attempt {stage.attempt}</span>
                    <span>{stage.model_id ?? "model not recorded"}</span>
                    <span>{stage.input_tokens.toLocaleString()} in / {stage.output_tokens.toLocaleString()} out tok</span>
                    <span>${Number(stage.usd_cost).toFixed(4)} · {stage.latency_ms} ms</span>
                    {stage.started_at && <span>Started {new Date(stage.started_at).toLocaleString()}</span>}
                    {stage.finished_at && <span>Finished {new Date(stage.finished_at).toLocaleString()}</span>}
                  </span>
                  {stage.error_text && <span className="stage-error">{stage.error_text}</span>}
                </button>
              ))}
              {selectedStage !== null && (
                <div className="stage-checks">
                  <h3>Stage checks</h3>
                  {checksLoading ? (
                    <p className="loading-state">Loading checks…</p>
                  ) : checksError ? (
                    <p className="form-error" role="alert">{checksError}</p>
                  ) : (stageChecks ?? []).length === 0 ? (
                    <p className="loading-state">No checks recorded for this stage.</p>
                  ) : (
                    <ul className="gate-checks">
                      {(stageChecks ?? []).map((check) => (
                        <li key={check.id} className={`gate-check-${check.status}`}>
                          <span className="gate-check-icon">{statusIcon(check.status)}</span>
                          <span>
                            {check.name}: {check.status} (exit {check.exit_code ?? "n/a"})
                            {check.output_tail && <pre className="output-tail">{check.output_tail}</pre>}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </div>
          )}
          {tab === "Checks" && (
            <div>
              {checks.length === 0 ? (
                <p className="loading-state">No checks recorded yet.</p>
              ) : (
                <ul className="gate-checks">
                  {checks.map((check) => (
                    <li key={check.id} className={`gate-check-${check.status}`}>
                      <span className="gate-check-icon">{statusIcon(check.status)}</span>
                      <span>
                        {check.name}: {check.status} (exit {check.exit_code ?? "n/a"})
                        {check.output_tail && <pre className="output-tail">{check.output_tail}</pre>}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
          {tab === "Cost" && (
            <div className="cost-list">
              <dl className="detail-list">
                <div><dt>Total spend</dt><dd>${ticket.cost_spent_usd.toFixed(4)}</dd></div>
                <div><dt>Budget</dt><dd>${ticket.max_cost_usd.toFixed(2)}</dd></div>
                <div><dt>Total tokens</dt><dd>{totalTokens.toLocaleString()}</dd></div>
              </dl>
              <ul>
                {stages.map((stage) => (
                  <li key={stage.id}>
                    <span>{stage.role} · attempt {stage.attempt}</span>
                    <strong>${Number(stage.usd_cost).toFixed(4)}</strong>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {tab === "Raw" && (
            <div>
              <pre className="raw-trace">{traceText}</pre>
              <button type="button" className="btn" onClick={() => void copyText(traceText, "Trace")}>
                <Copy size={14} /> Copy trace
              </button>
            </div>
          )}
        </div>
      </div>
    </Drawer>
  );
}

function AuditTimeline({ rows }: { readonly rows: ReadonlyArray<AuditRow> }) {
  const [expanded, setExpanded] = useState<number | null>(null);
  if (rows.length === 0) {
    return <p className="loading-state">No audit rows recorded yet.</p>;
  }
  return (
    <ol className="audit-timeline">
      {rows.map((row) => (
        <li key={row.seq} className="audit-row">
          <button
            type="button"
            className="audit-row-toggle"
            aria-expanded={expanded === row.seq}
            onClick={() => setExpanded(expanded === row.seq ? null : row.seq)}
          >
            <span className="audit-seq">#{row.seq}</span>
            <span className="audit-event">{row.event}</span>
            <span className="audit-actor">{row.actor}</span>
            <span className="audit-ts">{new Date(row.ts).toLocaleString()}</span>
          </button>
          {expanded === row.seq && (
            <div className="audit-detail">
              <span className="field-label">Row hash</span>
              <code>{row.row_hash}</code>
              <button type="button" className="mini-copy" onClick={() => void copyText(row.row_hash, "Row hash")}>
                <Copy size={11} /> Copy hash
              </button>
            </div>
          )}
        </li>
      ))}
    </ol>
  );
}

export function Cockpit({ ticketId }: { readonly ticketId: string }) {
  const [data, setData] = useState<Awaited<ReturnType<typeof fetchCockpit>> | null>(null);
  const [moves, setMoves] = useState<ReadonlyArray<string>>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [action, setAction] = useState<CockpitAction | null>(null);
  const [decisionError, setDecisionError] = useState<string | null>(null);
  const [conflict, setConflict] = useState<string | null>(null);
  const [lastAuditSeq, setLastAuditSeq] = useState<number | null>(null);
  const [evidenceOpen, setEvidenceOpen] = useState(false);
  const [view, setView] = useState<"review" | "audit">(() =>
    new URLSearchParams(window.location.search).get("tab") === "audit" ? "audit" : "review",
  );

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    Promise.all([
      fetchCockpit(ticketId),
      fetchLegalMoves(ticketId, "human").catch(() => null),
    ])
      .then(([payload, legal]) => {
        if (!active) return;
        setData(payload);
        setMoves(legal?.moves ?? []);
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : "Could not load this case");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, [ticketId, refresh]);

  const ticket = data?.ticket ?? null;
  const checks = data?.checks ?? [];
  const audit = data?.audit ?? [];
  const actions = useMemo(
    () => moves.map((move) => actionForMove(move, ticket?.status ?? "")),
    [moves, ticket?.status],
  );

  const proofSummary = useMemo(() => {
    const passing = checks.filter((check) => check.status === "pass").length;
    return { passing, total: checks.length };
  }, [checks]);

  async function transition(to: string, reason: string) {
    setBusy(true);
    setDecisionError(null);
    let active = true;
    try {
      const result = await transitionTicket(ticketId, to, "human", reason);
      if (!active) return;
      setAction(null);
      setConflict(null);
      setLastAuditSeq(result.audit_seq);
      toast.success("Decision recorded", { description: "Audit seq " + result.audit_seq + " now holds this action." });
      setRefresh((value) => value + 1);
    } catch (err) {
      const message = err instanceof ApiError ? err.message : err instanceof Error ? err.message : "Network error";
      if (err instanceof ApiError && err.status === 409) {
        setAction(null);
        setConflict(message);
        setRefresh((value) => value + 1);
        toast.error("Ticket changed while you decided", { description: "Fresh state is loaded. Review it before trying again." });
      } else {
        setDecisionError(message);
        toast.error("Decision failed", { description: message });
      }
    } finally {
      setBusy(false);
    }
  }

  if (loading && data === null) {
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
        <ErrorState message={error ?? "Ticket not found."} onRetry={() => setRefresh((value) => value + 1)} />
        <a className="back-link" href="/">
          <ArrowLeft size={15} /> Back to Studio Floor
        </a>
      </div>
    );
  }

  const traceText = (data?.stages ?? [])
    .map((stage) => `${stage.role} · attempt ${stage.attempt} · in ${stage.input_tokens} / out ${stage.output_tokens} tok · $${Number(stage.usd_cost).toFixed(4)} · ${stage.latency_ms} ms`)
    .join("\n");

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
            {lastAuditSeq !== null && <span className="chip chip-mono">Audit seq {lastAuditSeq}</span>}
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

      <div className="cockpit-tabbar" role="tablist" aria-label="Cockpit views">
        <button
          type="button"
          role="tab"
          aria-selected={view === "review"}
          className={view === "review" ? "is-active" : undefined}
          onClick={() => setView("review")}
        >
          Review
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={view === "audit"}
          className={view === "audit" ? "is-active" : undefined}
          onClick={() => setView("audit")}
        >
          Audit <span className="tab-count">{audit.length}</span>
        </button>
      </div>

      {conflict && (
        <div className="inline-banner inline-banner-danger conflict-banner" role="alert">
          <WarningCircle size={18} /> <span>The ticket changed while you were deciding: {conflict}. Fresh state is loaded; review it before trying again.</span>
          <button type="button" className="banner-action" onClick={() => setConflict(null)}>Dismiss</button>
        </div>
      )}

      {view === "review" ? (
        <section className="cockpit" aria-label="Spec to PR review">
          <SpecColumn ticket={ticket} spec={data?.spec ?? null} />
          <DiffColumn diffText={data?.diff ?? ""} tamper={data?.tamper ?? []} />
          <EvidenceColumn
            ticketId={ticketId}
            ticket={ticket}
            stages={data?.stages ?? []}
            checks={checks}
            visual={data?.visual ?? null}
            actions={actions}
            busy={busy}
            onAction={(next) => { setDecisionError(null); setAction(next); }}
            onOpenEvidence={() => setEvidenceOpen(true)}
          />
        </section>
      ) : (
        <section className="cockpit-audit panel" aria-label="Ticket audit timeline">
          <div className="section-heading">
            <div>
              <span className="column-kicker">Ledger / immutable history</span>
              <h2>Audit timeline</h2>
            </div>
            {lastAuditSeq !== null && <span className="status-pill done">Latest seq {lastAuditSeq}</span>}
          </div>
          <AuditTimeline rows={audit} />
        </section>
      )}

      <DecisionDialog
        action={action}
        nodeTitle={ticket.title}
        spend={ticket.cost_spent_usd}
        maxCost={ticket.max_cost_usd}
        checks={checks}
        tamperLines={(data?.tamper ?? []).flatMap((row) => tamperEvidence(row))}
        busy={busy}
        error={decisionError}
        onClose={() => { if (!busy) { setAction(null); setDecisionError(null); } }}
        onConfirm={(reason) => { if (action) void transition(action.to, reason); }}
      />
      <EvidenceDrawer
        open={evidenceOpen}
        onClose={() => setEvidenceOpen(false)}
        ticket={ticket}
        stages={data?.stages ?? []}
        checks={checks}
        traceText={traceText}
      />
    </div>
  );
}
