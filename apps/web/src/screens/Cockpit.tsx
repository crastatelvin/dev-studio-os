import { useEffect, useMemo, useState, type CSSProperties } from "react";
import {
  ArrowLeft,
  ArrowSquareOut,
  CaretDown,
  CaretRight,
  ChatCircle,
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
import {
  createReviewComment,
  fetchReviewComments,
  resolveReviewComment,
  type ReviewComment,
  type ReviewCommentInput,
} from "../lib/comments";
import type { AuditRow } from "../lib/audit";
import { fileFromDiffLine, parseDiff, parseDiffSummary, slugForPath, tamperPaths, tamperSealPair, type DiffLine } from "../lib/diff";
import { ANONYMOUS_ME, can, fetchMe, type Me } from "../lib/me";
import {
  askAssistant,
  assignTicket,
  claimTicket,
  fetchPresence,
  heartbeatPresence,
  type AssistantAnswer,
  type Presence,
} from "../lib/enterprise";
import { DecisionDialog } from "../components/DecisionDialog";
import { Drawer } from "../components/Drawer";
import { ErrorState } from "../components/States";
import {
  fetchBriefing,
  fetchCockpit,
  fetchStageChecks,
  tamperEvidence,
  type Briefing,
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

function redactEvidence(text: string): string {
  return text
    .replace(/sk-[A-Za-z0-9_-]{8,}/g, "[REDACTED]")
    .replace(/gh[pousr]_[A-Za-z0-9]{10,}/g, "[REDACTED]")
    .replace(/Bearer\s+[A-Za-z0-9._-]+/gi, "Bearer [REDACTED]")
    .replace(/\/home\/[^\s"\\]+/g, "[private-path]")
    .replace(/\/Users\/[^\s"\\]+/g, "[private-path]")
    .replace(/[A-Za-z]:\\\\Users\\\\[^\s"\\]+/g, "[private-path]");
}

function buildEvidencePacket(input: {
  readonly ticket: TicketDetail;
  readonly spec: SpecContract | null;
  readonly diffSummary: ReturnType<typeof parseDiffSummary>;
  readonly checks: ReadonlyArray<GateCheckRow>;
  readonly audit: ReadonlyArray<AuditRow>;
  readonly stages: ReadonlyArray<StageRow>;
}) {
  const { ticket, spec, diffSummary, checks, audit, stages } = input;
  return {
    packet_version: 1,
    exported_at: new Date().toISOString(),
    ticket: {
      id: ticket.id,
      title: ticket.title,
      status: ticket.status,
      lane: ticket.lane,
      risk_tier: ticket.risk_tier,
      cost_spent_usd: ticket.cost_spent_usd,
      max_cost_usd: ticket.max_cost_usd,
      spec_approved_by: ticket.spec_approved_by ?? null,
      spec_approved_at: ticket.spec_approved_at ?? null,
      spec_sha: ticket.spec_sha ?? null,
    },
    spec,
    diff_summary: diffSummary,
    checks: checks.map((check) => ({
      id: check.id,
      name: check.name,
      kind: check.kind,
      status: check.status,
      exit_code: check.exit_code,
    })),
    stages: stages.map((stage) => ({
      id: stage.id,
      role: stage.role,
      attempt: stage.attempt,
      outcome: stage.outcome,
      model_id: stage.model_id ?? null,
      usd_cost: Number(stage.usd_cost),
      latency_ms: stage.latency_ms,
      input_tokens: stage.input_tokens,
      output_tokens: stage.output_tokens,
    })),
    audit: audit.map((row) => ({
      seq: row.seq,
      event: row.event,
      actor: row.actor,
      ticket_id: row.ticket_id,
      row_hash: row.row_hash,
      ts: row.ts,
      reason: typeof row.payload?.reason === "string" ? row.payload.reason : null,
    })),
    approvals: audit
      .filter((row) => row.actor === "human" && /approve|decision|merge/i.test(row.event))
      .map((row) => ({ seq: row.seq, event: row.event, actor: row.actor, ts: row.ts })),
  };
}

function VisualDiffView({ visual }: { readonly visual: VisualDiff }) {
  const [position, setPosition] = useState(50);
  const [mode, setMode] = useState<"slider" | "side-by-side" | "difference">("slider");
  const [zoomed, setZoomed] = useState(false);
  const style = { clipPath: `inset(0 0 0 ${position}%)` } satisfies CSSProperties;
  const stageStyle: CSSProperties = {
    aspectRatio: `${visual.width} / ${visual.height}`,
    transform: zoomed ? "scale(1.5)" : undefined,
    transformOrigin: "top left",
  };
  return (
    <figure className="visual-diff">
      <div className="visual-mode-bar" role="group" aria-label="Visual diff mode">
        {(["slider", "side-by-side", "difference"] as const).map((item) => (
          <button
            key={item}
            type="button"
            className={mode === item ? "is-active" : undefined}
            aria-pressed={mode === item}
            onClick={() => setMode(item)}
          >
            {item === "slider" ? "Slider" : item === "side-by-side" ? "Side by side" : "Difference"}
          </button>
        ))}
        <span className="visual-mode-spacer" />
        <button type="button" className={zoomed ? "is-active" : undefined} aria-pressed={zoomed} onClick={() => setZoomed((value) => !value)}>
          {zoomed ? "Fit" : "Zoom 1.5×"}
        </button>
      </div>
      <div className="visual-viewport">
        {mode === "slider" && (
          <div className="visual-stage" style={stageStyle}>
            <img className="visual-before" src={visual.before_url} alt="Before screenshot" />
            <img className="visual-after" src={visual.after_url} alt="After screenshot" style={style} />
            <span className="visual-label visual-label-before">Before</span>
            <span className="visual-label visual-label-after">After</span>
          </div>
        )}
        {mode === "side-by-side" && (
          <div className="visual-side-by-side" style={zoomed ? { transform: "scale(1.5)", transformOrigin: "top left" } : undefined}>
            <div className="visual-side">
              <span className="visual-label">Before</span>
              <img className="visual-before" src={visual.before_url} alt="Before screenshot" />
            </div>
            <div className="visual-side">
              <span className="visual-label">After</span>
              <img className="visual-after" src={visual.after_url} alt="After screenshot" />
            </div>
          </div>
        )}
        {mode === "difference" && (
          <div className="visual-stage visual-difference-stage" style={stageStyle}>
            {visual.diff_url ? (
              <img className="visual-difference" src={visual.diff_url} alt="Difference overlay" />
            ) : (
              <>
                <img className="visual-before" src={visual.before_url} alt="Before screenshot" />
                <img className="visual-after visual-mix-difference" src={visual.after_url} alt="After screenshot" />
              </>
            )}
            <span className="visual-label">Changed pixels</span>
          </div>
        )}
      </div>
      <input
        type="range"
        min="0"
        max="100"
        value={position}
        className="visual-slider"
        aria-label="Before and after slider position"
        aria-valuetext={position + "% after"}
        onInput={(event) => setPosition(Number(event.currentTarget.value))}
        onChange={(event) => setPosition(Number(event.target.value))}
      />
      <figcaption>
        Visual diff: {visual.pixel_delta_percent.toFixed(2)}% pixels changed ({visual.width}×{visual.height})
      </figcaption>
      <div className="visual-legend">
        <span><strong>{visual.changed_pixels.toLocaleString()}</strong> changed pixels</span>
        <span><strong>{visual.total_pixels.toLocaleString()}</strong> total pixels</span>
        <span>{visual.pixel_delta_percent.toFixed(2)}% delta</span>
      </div>
    </figure>
  );
}

function ScribeBriefingCard({ briefing }: { readonly briefing: Briefing }) {
  return (
    <section className="scribe-briefing" aria-label="Scribe review briefing">
      <div className="scribe-briefing-head">
        <div>
          <p className="eyebrow">Scribe / structured summary</p>
          <h2>{briefing.title}</h2>
        </div>
        <span className="status-pill done">Evidence cited</span>
      </div>
      <div className="scribe-briefing-grid">
        <div>
          <span className="field-label">What changed</span>
          <p>{briefing.what_changed}</p>
        </div>
        <div>
          <span className="field-label">Why / spec match</span>
          <ul>
            {briefing.why.map((item) => (
              <li key={item.requirement_id}>
                <code>{item.requirement_id}</code> {item.evidence}
              </li>
            ))}
          </ul>
        </div>
        <div>
          <span className="field-label">Proof</span>
          <ul>
            {briefing.proof.map((check) => (
              <li key={check.name}>
                <span className={"status-dot " + (check.status === "pass" ? "online" : "offline")} />{" "}
                {check.name} · exit {check.exit_code}
                {check.check_id && (
                  <>
                    {" "}
                    <a className="citation-link" href={"#check-" + check.check_id}>
                      {check.check_id.slice(0, 8)}
                    </a>
                  </>
                )}
              </li>
            ))}
          </ul>
        </div>
        <div>
          <span className="field-label">Risk &amp; uncertainty</span>
          {briefing.risk.length === 0 && briefing.uncertainty.length === 0 ? (
            <p>No caveats recorded by the Scribe.</p>
          ) : (
            <ul>
              {briefing.risk.map((item) => <li key={item}>{item}</li>)}
              {briefing.uncertainty.map((item) => <li key={item}>{item}</li>)}
            </ul>
          )}
          <p className="scribe-rollback"><strong>Rollback:</strong> {briefing.rollback_note}</p>
        </div>
      </div>
      {briefing.citations.length > 0 && (
        <div className="scribe-citations" aria-label="Briefing citations">
          {briefing.citations.map((citation) => (
            <span key={citation.kind + ":" + citation.ref} className="citation-chip">
              <span>{citation.kind}</span>
              {citation.kind === "check" ? (
                <a href={"#check-" + citation.ref}>{citation.ref.slice(0, 12)}</a>
              ) : (
                <a href={citation.kind === "audit" ? "#audit-timeline" : "#cockpit-top"}>
                  {citation.kind === "audit" ? "#" + citation.ref : citation.ref.slice(0, 8)}
                </a>
              )}
              <em>{citation.label}</em>
            </span>
          ))}
        </div>
      )}
      <p className="scribe-disclaimer">
        Summary only. The raw diff, gate checks, and audit rows below remain the source of truth.
      </p>
    </section>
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

function tokenizeLine(text: string) {
  const regex =
    /(\/\/.*$|#.*$|"[^"]*"|'[^']*'|`[^`]*`|\b(?:const|let|var|function|return|class|def|import|from|if|else|for|while|async|await|export|interface|type|True|False|None)\b|\b\d+(?:\.\d+)?\b)/g;
  const parts: React.ReactNode[] = [];
  let last = 0;
  let match: RegExpExecArray | null;
  let key = 0;
  while ((match = regex.exec(text)) !== null) {
    if (match.index > last) parts.push(text.slice(last, match.index));
    const token = match[0];
    const className = token.startsWith("//") || token.startsWith("#")
      ? "tok-comment"
      : token.startsWith('"') || token.startsWith("'") || token.startsWith("`")
        ? "tok-string"
        : /^\d/.test(token)
          ? "tok-number"
          : "tok-keyword";
    parts.push(<span key={key++} className={className}>{token}</span>);
    last = match.index + token.length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

function CommentThread({
  comments,
  onResolve,
  onReply,
}: {
  readonly comments: ReadonlyArray<ReviewComment>;
  readonly onResolve: (commentId: string) => void;
  readonly onReply: (comment: ReviewComment) => void;
}) {
  const roots = comments.filter((comment) => comment.parent_id === null);
  if (roots.length === 0) return null;
  return (
    <div className="comment-thread" aria-label="Review comments">
      {roots.map((root) => {
        const replies = comments.filter((comment) => comment.parent_id === root.id);
        return (
          <div key={root.id} className={"comment-card" + (root.resolved_at ? " is-resolved" : "")}>
            <div className="comment-head">
              <strong>{root.author}</strong>
              <span>{new Date(root.created_at).toLocaleString()}</span>
              {root.resolved_at && <span className="status-pill done">Resolved</span>}
            </div>
            <p>{root.body}</p>
            {replies.map((reply) => (
              <div key={reply.id} className="comment-reply">
                <strong>{reply.author}</strong>
                <p>{reply.body}</p>
              </div>
            ))}
            <div className="comment-actions">
              {!root.resolved_at && (
                <>
                  <button type="button" className="mini-copy" onClick={() => onReply(root)}>
                    Reply
                  </button>
                  <button type="button" className="mini-copy" onClick={() => onResolve(root.id)}>
                    Resolve
                  </button>
                </>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function DiffLineRow({
  line,
  filePath,
  ticketId,
  comments,
  onCommentsChange,
}: {
  readonly line: DiffLine;
  readonly filePath: string;
  readonly ticketId: string;
  readonly comments: ReadonlyArray<ReviewComment>;
  readonly onCommentsChange: (update: (current: ReviewComment[]) => ReviewComment[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState("");
  const [replyTo, setReplyTo] = useState<ReviewComment | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const lineNumber = line.kind === "del" ? line.oldLine : line.newLine ?? line.oldLine;
  const side: "old" | "new" = line.kind === "del" ? "old" : "new";
  const relevant = comments.filter(
    (comment) => comment.file_path === filePath && comment.line === lineNumber && comment.side === side,
  );
  if (lineNumber === null) return null;

  async function submit() {
    const body = draft.trim();
    if (!body) {
      setError("Write a comment before sending.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const input: ReviewCommentInput = {
        file_path: filePath,
        line: lineNumber ?? 1,
        side,
        body,
        ...(replyTo ? { parent_id: replyTo.id } : {}),
      };
      const created = await createReviewComment(ticketId, input);
      onCommentsChange((current) => [...current, created]);
      setDraft("");
      setReplyTo(null);
      setOpen(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save the comment.");
    } finally {
      setBusy(false);
    }
  }

  async function resolve(commentId: string) {
    try {
      const updated = await resolveReviewComment(ticketId, commentId);
      onCommentsChange((current) =>
        current.map((comment) => (comment.id === updated.id ? updated : comment)),
      );
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not resolve the comment.");
    }
  }

  function startReply(comment: ReviewComment) {
    setReplyTo(comment);
    setOpen(true);
  }

  const sign = line.kind === "add" ? "+" : line.kind === "del" ? "−" : line.kind === "meta" ? "\\" : " ";
  return (
    <>
      <div className={`diff-row diff-row-${line.kind}`}>
        <span className="diff-gutter" aria-hidden="true">{line.oldLine ?? ""}</span>
        <span className="diff-gutter" aria-hidden="true">{line.newLine ?? ""}</span>
        <span className="diff-sign" aria-hidden="true">{sign}</span>
        <code className="diff-code">{tokenizeLine(line.text)}</code>
        <button
          type="button"
          className="diff-line-copy"
          aria-label={`Copy ${filePath} line ${lineNumber}`}
          title="Copy line"
          onClick={() => void copyText(line.text, "Line")}
        >
          <Copy size={11} />
        </button>
        <button
          type="button"
          className="diff-line-comment"
          aria-label={`Comment on ${filePath} line ${lineNumber}`}
          title="Comment on this line"
          aria-expanded={open}
          onClick={() => setOpen((value) => !value)}
        >
          <ChatCircle size={12} />
          {relevant.length > 0 && <span>{relevant.length}</span>}
        </button>
      </div>
      {relevant.length > 0 && (
        <div className="diff-comments">
          <CommentThread comments={relevant} onResolve={(id) => void resolve(id)} onReply={startReply} />
        </div>
      )}
      {open && (
        <div className="diff-comment-composer">
          {replyTo && <p className="settings-note">Replying to {replyTo.author}: {replyTo.body}</p>}
          <label className="form-field">
            <span>{replyTo ? "Reply" : "Comment"}</span>
            <textarea
              rows={2}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              placeholder="Leave a focused review comment…"
              disabled={busy}
            />
          </label>
          {error && <p className="form-error" role="alert">{error}</p>}
          <div className="comment-composer-actions">
            <button type="button" className="btn" onClick={() => { setOpen(false); setReplyTo(null); setError(null); }} disabled={busy}>
              Cancel
            </button>
            <button type="button" className="btn btn-primary" onClick={() => void submit()} disabled={busy}>
              {busy ? "Saving…" : "Post comment"}
            </button>
          </div>
        </div>
      )}
    </>
  );
}

function DiffColumn({
  ticketId,
  diffText,
  tamper,
}: {
  readonly ticketId: string;
  readonly diffText: string;
  readonly tamper: ReadonlyArray<TamperRow>;
}) {
  const summary = useMemo(() => parseDiffSummary(diffText), [diffText]);
  const files = useMemo(() => parseDiff(diffText), [diffText]);
  const [collapsed, setCollapsed] = useState<ReadonlyArray<string>>([]);
  const [wrap, setWrap] = useState(true);
  const [comments, setComments] = useState<ReviewComment[]>([]);

  useEffect(() => {
    let active = true;
    fetchReviewComments(ticketId)
      .then((rows) => { if (active) setComments(rows); })
      .catch(() => { if (active) setComments([]); });
    return () => { active = false; };
  }, [ticketId]);

  const openComments = comments.filter((comment) => comment.parent_id === null && comment.resolved_at === null).length;

  function toggleFile(path: string) {
    setCollapsed((current) =>
      current.includes(path) ? current.filter((item) => item !== path) : [...current, path],
    );
  }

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
          <div className="diff-toolbar">
            <button
              type="button"
              className="mini-copy"
              aria-pressed={wrap}
              onClick={() => setWrap((value) => !value)}
            >
              {wrap ? "Wrap lines" : "No wrap"}
            </button>
            <span className="diff-toolbar-note">{files.length} files parsed from the unified diff</span>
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
      <div
        className={"diff-text rich-diff" + (wrap ? " is-wrapped" : "")}
        role="region"
        aria-label="Patch diff"
      >
        <div className="review-comments-summary" aria-label="Review comments summary">
          <strong>Review comments</strong>
          <span>{comments.length} total · {openComments} open</span>
        </div>
        {files.length === 0 && (
          <p className="loading-state">(no diff recorded yet)</p>
        )}
        {files.map((file) => {
          const isCollapsed = collapsed.includes(file.path);
          return (
            <section
              key={file.path}
              id={"diff-file-" + slugForPath(file.path)}
              className="diff-file-section"
            >
              <header className="diff-file-head">
                <button
                  type="button"
                  className="diff-collapse"
                  aria-expanded={!isCollapsed}
                  aria-label={(isCollapsed ? "Expand " : "Collapse ") + file.path}
                  onClick={() => toggleFile(file.path)}
                >
                  {isCollapsed ? <CaretRight size={14} /> : <CaretDown size={14} />}
                </button>
                <code>{file.path}</code>
                <span className="diff-file-stats">
                  <span className="diff-stat-add">+{file.added}</span>{" "}
                  <span className="diff-stat-del">-{file.removed}</span>
                </span>
                <button
                  type="button"
                  className="mini-copy"
                  aria-label={"Copy path " + file.path}
                  onClick={() => void copyText(file.path, "File path")}
                >
                  <Copy size={11} /> Path
                </button>
              </header>
              {!isCollapsed && file.hunks.map((hunk) => (
                <div key={hunk.header} className="diff-hunk">
                  <div className="diff-hunk-head">{hunk.header}</div>
                  {hunk.lines.map((line, index) => (
                    <DiffLineRow
                      key={`${file.path}-${hunk.header}-${index}`}
                      line={line}
                      filePath={file.path}
                      ticketId={ticketId}
                      comments={comments}
                      onCommentsChange={setComments}
                    />
                  ))}
                </div>
              ))}
              {!isCollapsed && file.hunks.length === 0 && (
                <p className="diff-binary-note">No hunks recorded for this file.</p>
              )}
            </section>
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
  actions,
  busy,
  onAction,
  onOpenEvidence,
  onDownloadEvidence,
  onCopyLink,
  exportAvailable,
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
  readonly onDownloadEvidence: () => void;
  readonly onCopyLink: () => void;
  readonly exportAvailable: boolean;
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
          <li key={check.id} id={`check-${check.id}`} className={`gate-check-${check.status}`}>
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
        <button type="button" className="btn" onClick={onCopyLink}>
          <Copy size={14} /> Copy link
        </button>
        <button
          type="button"
          className="btn btn-primary"
          onClick={onDownloadEvidence}
          disabled={!exportAvailable}
          title={exportAvailable ? "Download a redacted evidence packet" : "No gate checks recorded yet"}
        >
          <ArrowSquareOut size={14} /> Download evidence
        </button>
      </div>
      {!exportAvailable && (
        <p className="settings-note">Evidence export is available once at least one gate check is recorded.</p>
      )}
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
              {typeof row.payload?.reason === "string" && row.payload.reason.trim() && (
                <>
                  <span className="field-label">Reason / note</span>
                  <p className="audit-reason">{row.payload.reason}</p>
                </>
              )}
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
  const [briefing, setBriefing] = useState<Briefing | null>(null);
  const [mobilePanel, setMobilePanel] = useState<"spec" | "diff" | "evidence">("spec");
  const [me, setMe] = useState<Me>(ANONYMOUS_ME);
  const [presence, setPresence] = useState<Presence | null>(null);
  const [assignmentBusy, setAssignmentBusy] = useState(false);
  const [assistantQuestion, setAssistantQuestion] = useState("");
  const [assistantBusy, setAssistantBusy] = useState(false);
  const [assistant, setAssistant] = useState<AssistantAnswer | null>(null);
  const [assistantError, setAssistantError] = useState<string | null>(null);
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
      fetchBriefing(ticketId).catch(() => null),
    ])
      .then(([payload, legal, briefingPayload]) => {
        if (!active) return;
        setData(payload);
        setMoves(legal?.moves ?? []);
        setBriefing(briefingPayload);
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : "Could not load this case");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, [ticketId, refresh]);

  useEffect(() => {
    let active = true;
    fetchMe().then((next) => { if (active) setMe(next); }).catch(() => undefined);
    const beat = () => {
      heartbeatPresence(ticketId).catch(() => undefined);
      fetchPresence().then((next) => { if (active) setPresence(next); }).catch(() => undefined);
    };
    beat();
    const timer = window.setInterval(beat, 30_000);
    return () => { active = false; window.clearInterval(timer); };
  }, [ticketId]);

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
  const diffSummary = useMemo(() => parseDiffSummary(data?.diff ?? ""), [data?.diff]);
  const signoff = useMemo(
    () => [
      { label: "Spec recorded and matches the ticket", ok: (data?.spec ?? null) !== null },
      { label: "Machine checks are recorded and green", ok: checks.length > 0 && checks.every((check) => check.status === "pass") },
      { label: "No tamper evidence is open", ok: (data?.tamper ?? []).length === 0 },
      {
        label: "Diff is inside the declared appetite",
        ok: ticket?.max_diff_lines ? diffSummary.totalLines <= ticket.max_diff_lines : true,
      },
      { label: "A human owns the merge decision", ok: true },
    ],
    [checks, data?.spec, data?.tamper, diffSummary.totalLines, ticket?.max_diff_lines],
  );

  function downloadEvidence() {
    if (!ticket) return;
    const packet = buildEvidencePacket({
      ticket,
      spec: data?.spec ?? null,
      diffSummary,
      checks,
      audit,
      stages: data?.stages ?? [],
    });
    const text = redactEvidence(JSON.stringify(packet, null, 2));
    const blob = new Blob([text], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `evidence-${ticket.id.slice(0, 8)}.json`;
    anchor.click();
    URL.revokeObjectURL(url);
    toast.success("Evidence packet downloaded.");
  }

  function copyLink() {
    void copyText(window.location.href, "Ticket link");
  }

  async function claim() {
    setAssignmentBusy(true);
    try {
      const result = await claimTicket(ticketId);
      toast.success(result.claimed_by ? "Review claimed by " + result.claimed_by + "." : "Review claimed.");
      setRefresh((value) => value + 1);
    } catch (err) {
      toast.error("Could not claim this review", { description: err instanceof Error ? err.message : "Try again." });
    } finally {
      setAssignmentBusy(false);
    }
  }

  async function assignToMe() {
    setAssignmentBusy(true);
    try {
      const result = await assignTicket(ticketId, me.actor);
      toast.success(result.assignee ? "Assigned to " + result.assignee + "." : "Assignment cleared.");
      setRefresh((value) => value + 1);
    } catch (err) {
      toast.error("Could not assign this review", { description: err instanceof Error ? err.message : "Try again." });
    } finally {
      setAssignmentBusy(false);
    }
  }

  async function askEvidence() {
    const question = assistantQuestion.trim();
    if (question.length < 3) {
      setAssistantError("Ask a question with at least three characters.");
      return;
    }
    setAssistantBusy(true);
    setAssistantError(null);
    try {
      setAssistant(await askAssistant(ticketId, question));
    } catch (err) {
      setAssistantError(err instanceof Error ? err.message : "The assistant could not answer.");
    } finally {
      setAssistantBusy(false);
    }
  }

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
      <header id="cockpit-top" className="cockpit-header">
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

      {briefing !== null && <ScribeBriefingCard briefing={briefing} />}

      <div className="collab-bar panel" aria-label="Review ownership and presence">
        <div>
          <span className="field-label">Assignee</span>
          <strong>{ticket.assignee ?? "Unassigned"}</strong>
        </div>
        <div>
          <span className="field-label">Claimed by</span>
          <strong>{ticket.claimed_by ?? "Unclaimed"}</strong>
        </div>
        <div>
          <span className="field-label">Active reviewers</span>
          <strong>
            {(presence?.actors ?? []).filter((actor) => actor.ticket_id === ticketId).map((actor) => actor.display_name).join(", ") || "Only you"}
          </strong>
        </div>
        <div className="collab-actions">
          <button
            type="button"
            className="btn"
            onClick={claim}
            disabled={assignmentBusy || !can(me, "write") || ticket.claimed_by === me.actor}
            title={!can(me, "write") ? "Sign in to claim reviews" : ticket.claimed_by === me.actor ? "You already claimed this review" : "Claim this review"}
          >
            {ticket.claimed_by === me.actor ? "Claimed by you" : "Claim review"}
          </button>
          <button
            type="button"
            className="btn"
            onClick={assignToMe}
            disabled={assignmentBusy || !can(me, "approve")}
            title={!can(me, "approve") ? "Reviewer capability required to assign" : "Assign this review to yourself"}
          >
            Assign to me
          </button>
        </div>
      </div>

      <div className="proof-rail">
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
      </div>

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
        <>
        <div className="mobile-cockpit-tabs" role="tablist" aria-label="Cockpit columns">
          {(["spec", "diff", "evidence"] as const).map((panel) => (
            <button
              key={panel}
              type="button"
              role="tab"
              aria-selected={mobilePanel === panel}
              className={mobilePanel === panel ? "is-active" : undefined}
              onClick={() => setMobilePanel(panel)}
            >
              {panel === "spec" ? "Spec" : panel === "diff" ? "Diff" : "Evidence"}
            </button>
          ))}
        </div>
        <section className={`cockpit mobile-panel-${mobilePanel}`} aria-label="Spec to PR review">
          <SpecColumn ticket={ticket} spec={data?.spec ?? null} />
          <DiffColumn ticketId={ticketId} diffText={data?.diff ?? ""} tamper={data?.tamper ?? []} />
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
            onDownloadEvidence={downloadEvidence}
            onCopyLink={copyLink}
            exportAvailable={checks.length > 0}
          />
        </section>
        <section className="panel evidence-assistant" aria-label="Evidence assistant">
          <div className="section-heading">
            <div>
              <span className="column-kicker">Evidence assistant</span>
              <h2>Ask this ticket's evidence</h2>
            </div>
          </div>
          <p className="settings-note">
            Answers are limited to this ticket's checks and audit rows. It cannot change state or browse files.
          </p>
          <form
            className="assistant-form"
            onSubmit={(event) => {
              event.preventDefault();
              void askEvidence();
            }}
          >
            <label className="form-field">
              <span>Question</span>
              <input
                value={assistantQuestion}
                onChange={(event) => setAssistantQuestion(event.target.value)}
                placeholder="What did the checks prove?"
                disabled={assistantBusy}
              />
            </label>
            <button
              type="submit"
              className="btn btn-primary"
              disabled={assistantBusy || !can(me, "write")}
              title={!can(me, "write") ? "Sign in to ask the evidence assistant" : "Ask the assistant"}
            >
              {assistantBusy ? "Thinking…" : "Ask"}
            </button>
          </form>
          {assistantError && <p className="form-error" role="alert">{assistantError}</p>}
          {assistant && (
            <div className="assistant-answer">
              <p>{assistant.answer}</p>
              <p className="settings-note">
                Provenance: {assistant.provenance} · cost ${assistant.cost_usd.toFixed(4)}
              </p>
              <ul>
                {assistant.citations.map((citation) => (
                  <li key={citation.kind + citation.ref}>
                    <strong>{citation.kind} {citation.ref}</strong> — {citation.quote}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
        </>
      ) : (
        <section id="audit-timeline" className="cockpit-audit panel" aria-label="Ticket audit timeline">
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
        signoff={signoff}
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
