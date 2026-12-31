import { useEffect, useState, type FormEvent } from "react";
import { PaperPlaneTilt } from "@phosphor-icons/react";
import { Dialog } from "./Dialog";
import { createTicket, transitionTicket } from "../lib/tickets";
import type { Repository } from "../lib/repos";

function message(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong. Try again.";
}

export function NewTicketDialog({
  open,
  onClose,
  repos,
  defaultRepoId,
  onCreated,
}: {
  readonly open: boolean;
  readonly onClose: () => void;
  readonly repos: ReadonlyArray<Repository>;
  readonly defaultRepoId: string | null;
  readonly onCreated: () => void;
}) {
  const [repoId, setRepoId] = useState("");
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [lane, setLane] = useState("L1");
  const [risk, setRisk] = useState("medium");
  const [priority, setPriority] = useState("100");
  const [maxCost, setMaxCost] = useState("2.5");
  const [maxAttempts, setMaxAttempts] = useState("3");
  const [maxDiff, setMaxDiff] = useState("500");
  const [maxWall, setMaxWall] = useState("60");
  const [startAfter, setStartAfter] = useState(true);
  const [createdId, setCreatedId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setRepoId(defaultRepoId ?? repos[0]?.id ?? "");
    setTitle("");
    setBody("");
    setLane("L1");
    setRisk("medium");
    setPriority("100");
    setMaxCost("2.5");
    setMaxAttempts("3");
    setMaxDiff("500");
    setMaxWall("60");
    setStartAfter(true);
    setCreatedId(null);
    setError(null);
  }, [open, defaultRepoId, repos]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    if (!createdId && !title.trim()) {
      setError("Give the ticket a title so the team knows what to build.");
      return;
    }
    if (!createdId && !repoId) {
      setError("Choose a repository first.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      let ticketId = createdId;
      if (ticketId === null) {
        const ticket = await createTicket({
          repo_id: repoId,
          title: title.trim(),
          body: body.trim() || undefined,
          lane,
          risk_tier: risk,
          priority: Number(priority) || 100,
          max_cost_usd: Math.max(0.01, Number(maxCost) || 2.5),
          max_attempts: Math.max(1, Number(maxAttempts) || 3),
          max_diff_lines: Math.max(1, Number(maxDiff) || 500),
          max_wall_minutes: Math.max(1, Number(maxWall) || 60),
        });
        ticketId = ticket.id;
        setCreatedId(ticketId);
        onCreated();
      }
      if (startAfter) {
        try {
          await transitionTicket(ticketId, "SPEC_DRAFTING", "human", "Start from studio floor");
        } catch (startError) {
          setError("Ticket " + ticketId + " was created, but could not start yet: " + message(startError));
          return;
        }
      }
      onCreated();
      onClose();
    } catch (submitError) {
      setError(message(submitError));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onClose={onClose} title="New ticket" width={620}>
      {repos.length === 0 ? (
        <div className="empty-dialog">
          <p>No repositories are registered yet. Add one before opening a ticket.</p>
          <p className="form-hint">The ticket needs a repository, lane, and budget before the crew can start.</p>
        </div>
      ) : (
        <form className="form-stack" onSubmit={submit}>
          <div className="form-row">
            <label className="form-field">
              <span>Repository</span>
              <select value={repoId} onChange={(event) => setRepoId(event.target.value)} disabled={busy || createdId !== null}>
                {repos.map((repo) => <option key={repo.id} value={repo.id}>{repo.name}</option>)}
              </select>
            </label>
            <label className="form-field">
              <span>Lane</span>
              <select value={lane} onChange={(event) => setLane(event.target.value)} disabled={busy || createdId !== null}>
                <option value="L1">L1 · quick</option>
                <option value="L2">L2 · standard</option>
                <option value="L3">L3 · deep</option>
              </select>
            </label>
          </div>
          <label className="form-field">
            <span>Title</span>
            <input
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              placeholder="e.g. Add a dark-mode toggle to the settings page"
              disabled={busy || createdId !== null}
              maxLength={160}
            />
          </label>
          <label className="form-field">
            <span>Brief <small className="form-optional">optional</small></span>
            <textarea
              rows={4}
              value={body}
              onChange={(event) => setBody(event.target.value)}
              placeholder="What does done look like? Include acceptance notes."
              disabled={busy || createdId !== null}
            />
          </label>
          <div className="form-row form-row-3">
            <label className="form-field">
              <span>Risk tier</span>
              <select value={risk} onChange={(event) => setRisk(event.target.value)} disabled={busy || createdId !== null}>
                <option value="low">Low</option>
                <option value="medium">Medium</option>
                <option value="high">High</option>
              </select>
            </label>
            <label className="form-field">
              <span>Priority</span>
              <input type="number" min={1} max={1000} value={priority} onChange={(event) => setPriority(event.target.value)} disabled={busy || createdId !== null} />
            </label>
            <label className="form-field">
              <span>Budget (USD)</span>
              <input type="number" min={0.01} step={0.01} value={maxCost} onChange={(event) => setMaxCost(event.target.value)} disabled={busy || createdId !== null} />
            </label>
          </div>
          <div className="form-row form-row-3">
            <label className="form-field">
              <span>Attempt budget</span>
              <input type="number" min={1} max={20} value={maxAttempts} onChange={(event) => setMaxAttempts(event.target.value)} disabled={busy || createdId !== null} />
            </label>
            <label className="form-field">
              <span>Diff budget (lines)</span>
              <input type="number" min={1} max={5000} value={maxDiff} onChange={(event) => setMaxDiff(event.target.value)} disabled={busy || createdId !== null} />
            </label>
            <label className="form-field">
              <span>Wall clock (min)</span>
              <input type="number" min={1} max={480} value={maxWall} onChange={(event) => setMaxWall(event.target.value)} disabled={busy || createdId !== null} />
            </label>
          </div>
          <label className="check-row">
            <input type="checkbox" checked={startAfter} onChange={(event) => setStartAfter(event.target.checked)} disabled={busy} />
            <span>Send to the spec desk after creating it</span>
          </label>
          {error && <p className="form-error" role="alert">{error}</p>}
          <div className="dialog-actions">
            <button type="button" className="btn" onClick={onClose} disabled={busy}>Cancel</button>
            <button type="submit" className="btn btn-primary" disabled={busy}>
              <PaperPlaneTilt size={15} />
              {busy ? "Creating…" : createdId ? "Retry start" : "Create ticket"}
            </button>
          </div>
        </form>
      )}
    </Dialog>
  );
}
