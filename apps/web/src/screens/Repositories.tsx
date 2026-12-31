import { useEffect, useState, type FormEvent } from "react";
import { ArrowRight, CheckCircle, CurrencyDollar, FolderSimple, GitBranch, PencilSimple, Plus } from "@phosphor-icons/react";
import { Dialog } from "../components/Dialog";
import { Drawer } from "../components/Drawer";
import { EmptyState, ErrorState, LoadingState } from "../components/States";
import { createRepository, fetchRepositories, fetchRepositoryTrust, updateRepository, type GlobTrust, type Repository, type TrustReport } from "../lib/repos";

function message(error: unknown): string {
  return error instanceof Error ? error.message : "The studio API could not complete that request.";
}

function AddRepositoryDialog({
  open,
  onClose,
  onCreated,
}: {
  readonly open: boolean;
  readonly onClose: () => void;
  readonly onCreated: (repo: Repository) => void;
}) {
  const [name, setName] = useState("");
  const [localPath, setLocalPath] = useState("");
  const [defaultBranch, setDefaultBranch] = useState("main");
  const [githubFullName, setGithubFullName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setName("");
    setLocalPath("");
    setDefaultBranch("main");
    setGithubFullName("");
    setError(null);
  }, [open]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!name.trim() || !localPath.trim()) {
      setError("Name and local path are required.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const repo = await createRepository({
        name: name.trim(),
        local_path: localPath.trim(),
        default_branch: defaultBranch.trim() || "main",
        github_full_name: githubFullName.trim() || null,
      });
      onCreated(repo);
      onClose();
    } catch (createError) {
      setError(message(createError));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onClose={onClose} title="Add repository" width={560}>
      <form className="form-stack" onSubmit={submit}>
        <p className="dialog-lede">A repository gives the crew a checkout, a default branch, and a cost ceiling.</p>
        <label className="form-field">
          <span>Display name</span>
          <input value={name} onChange={(event) => setName(event.target.value)} placeholder="e.g. Atlas web" disabled={busy} />
        </label>
        <label className="form-field">
          <span>Local path</span>
          <input value={localPath} onChange={(event) => setLocalPath(event.target.value)} placeholder="/srv/work/atlas-web" disabled={busy} />
        </label>
        <div className="form-row">
          <label className="form-field">
            <span>Default branch</span>
            <input value={defaultBranch} onChange={(event) => setDefaultBranch(event.target.value)} disabled={busy} />
          </label>
          <label className="form-field">
            <span>GitHub name <small className="form-optional">optional</small></span>
            <input value={githubFullName} onChange={(event) => setGithubFullName(event.target.value)} placeholder="owner/repo" disabled={busy} />
          </label>
        </div>
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="dialog-actions">
          <button type="button" className="btn" onClick={onClose} disabled={busy}>Cancel</button>
          <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Adding…" : "Add repository"}</button>
        </div>
      </form>
    </Dialog>
  );
}

function BudgetDialog({
  repo,
  onClose,
  onSaved,
}: {
  readonly repo: Repository | null;
  readonly onClose: () => void;
  readonly onSaved: (repo: Repository) => void;
}) {
  const [budget, setBudget] = useState("");
  const [reviewer, setReviewer] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!repo) return;
    setBudget(repo.budget_ceiling_usd === null ? "" : String(repo.budget_ceiling_usd));
    setReviewer(repo.reviewer_assignee ?? "");
    setError(null);
  }, [repo]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!repo) return;
    setBusy(true);
    setError(null);
    try {
      const saved = await updateRepository(repo.id, {
        budget_ceiling_usd: budget.trim() === "" ? null : Number(budget),
        reviewer_assignee: reviewer.trim() || null,
      });
      onSaved(saved);
      onClose();
    } catch (saveError) {
      setError(message(saveError));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={repo !== null} onClose={onClose} title={repo ? "Repository limits · " + repo.name : "Repository limits"} width={480}>
      <form className="form-stack" onSubmit={submit}>
        <p className="dialog-lede">A budget ceiling stops new spends once this repository reaches its cap. Leave it blank for no ceiling.</p>
        <label className="form-field">
          <span>Budget ceiling (USD)</span>
          <input type="number" min={0} step={0.01} value={budget} onChange={(event) => setBudget(event.target.value)} placeholder="No ceiling" disabled={busy} />
        </label>
        <label className="form-field">
          <span>Human reviewer</span>
          <input value={reviewer} onChange={(event) => setReviewer(event.target.value)} placeholder="e.g. Priya" disabled={busy} />
        </label>
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="dialog-actions">
          <button type="button" className="btn" onClick={onClose} disabled={busy}>Cancel</button>
          <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Saving…" : "Save limits"}</button>
        </div>
      </form>
    </Dialog>
  );
}


function TrustGlob({ glob, onFindTickets }: { readonly glob: GlobTrust; readonly onFindTickets: (glob: string) => void }) {
  const progress = Math.min(100, (glob.consecutive_clean_prs / Math.max(glob.required_clean_prs, 1)) * 100);
  return (
    <article className={"trust-glob" + (glob.locked ? " is-locked" : "")} data-locked={String(glob.locked)}>
      <div className="trust-glob-head">
        <code>{glob.path_glob}</code>
        <span className={"status-pill " + (glob.locked ? "idle" : "done")}>{glob.locked ? "Locked" : "Unlocked"} · {glob.lane}</span>
      </div>
      <div className="trust-progress" aria-label={glob.consecutive_clean_prs + " of " + glob.required_clean_prs + " clean PRs"}>
        <span style={{ width: progress + "%" }} />
      </div>
      <p className="trust-facts">
        {glob.consecutive_clean_prs} / {glob.required_clean_prs} consecutive clean PRs · {glob.clean_merged_prs} clean merged
      </p>
      <div className="trust-extra">
        <span>Reverts: {glob.reverts}</span>
        <span>Tampers: {glob.tampers}</span>
      </div>
      {glob.reason && <p className="trust-reason">{glob.reason}</p>}
      {glob.suggested_lane && (
        <p className="trust-suggestion">
          Suggestion only: {glob.suggested_lane} (non-binding; no lane is promoted automatically).
        </p>
      )}
      <button type="button" className="mini-copy" onClick={() => onFindTickets(glob.path_glob)}>
        Find tickets for this glob
      </button>
    </article>
  );
}

function RepositoryDetailDrawer({
  repo,
  onClose,
  onOpenBoard,
}: {
  readonly repo: Repository | null;
  readonly onClose: () => void;
  readonly onOpenBoard: (repoId: string, query?: string) => void;
}) {
  const [report, setReport] = useState<TrustReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (repo === null) return;
    let active = true;
    setLoading(true);
    setError(null);
    setReport(null);
    fetchRepositoryTrust(repo.id)
      .then((data) => { if (active) setReport(data); })
      .catch((err: unknown) => { if (active) setError(err instanceof Error ? err.message : "Could not load trust trajectory."); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [repo]);

  return (
    <Drawer open={repo !== null} onClose={onClose} title={repo ? "Repository detail · " + repo.name : "Repository detail"} width={560}>
      {repo && (
        <div className="inspector-stack">
          <dl className="detail-list">
            <div><dt>Default branch</dt><dd>{repo.default_branch}</dd></div>
            <div><dt>GitHub</dt><dd>{repo.github_full_name ?? "not linked"}</dd></div>
            <div><dt>Local path</dt><dd className="mono">{repo.local_path}</dd></div>
            <div><dt>Tickets</dt><dd>{repo.tickets_active} active · {repo.tickets_total} total</dd></div>
            <div><dt>Spend</dt><dd>${repo.cost_spent_usd.toFixed(2)} / {repo.budget_ceiling_usd === null ? "no ceiling" : "$" + repo.budget_ceiling_usd.toFixed(2)}</dd></div>
            <div><dt>Trust</dt><dd>{repo.success_rate === null ? "No decided tickets yet" : Math.round(repo.success_rate * 100) + "% merged"}</dd></div>
            <div><dt>Human reviewer</dt><dd>{repo.reviewer_assignee ?? "unassigned"}</dd></div>
          </dl>
          <div className="dialog-actions">
            <button type="button" className="btn btn-primary" onClick={() => onOpenBoard(repo.id)}>
              View tickets <ArrowRight size={14} />
            </button>
          </div>
          <section className="trust-section" aria-label="Trust trajectory">
            <div className="section-heading">
              <div>
                <p className="eyebrow">Trust trajectory</p>
                <h3>Lane evidence by glob</h3>
              </div>
              {report && <span className="status-pill idle">{(report.mode || "suggest").toUpperCase()} mode</span>}
            </div>
            {report && (
              <p className="settings-note">
                Suggestions are non-binding. No lane is promoted automatically from this view.
              </p>
            )}
            {loading && <LoadingState label="Loading trust trajectory…" />}
            {error && <ErrorState message={error} onRetry={() => { setError(null); setReport(null); void fetchRepositoryTrust(repo.id).then(setReport).catch((e: unknown) => setError(e instanceof Error ? e.message : "Could not load trust trajectory.")); }} />}
            {!loading && !error && report && report.globs.length === 0 && (
              <p className="loading-state">No trust globs recorded yet.</p>
            )}
            {!loading && !error && report && report.globs.map((glob) => (
              <TrustGlob key={glob.path_glob} glob={glob} onFindTickets={(query) => onOpenBoard(repo.id, query)} />
            ))}
          </section>
        </div>
      )}
    </Drawer>
  );
}

export function Repositories({
  activeRepoId,
  onOpenBoard,
  onChanged,
}: {
  readonly activeRepoId: string | null;
  readonly onOpenBoard: (repoId: string, query?: string) => void;
  readonly onChanged: () => void;
}) {
  const [repos, setRepos] = useState<Repository[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<Repository | null>(null);
  const [detail, setDetail] = useState<Repository | null>(null);

  function refresh() {
    fetchRepositories()
      .then((data) => { setRepos(data); setError(null); })
      .catch((loadError) => { setError(message(loadError)); setRepos((current) => current ?? []); });
  }

  useEffect(() => { refresh(); }, []);

  function replace(repo: Repository) {
    setRepos((current) => (current ?? []).map((item) => (item.id === repo.id ? repo : item)));
    onChanged();
  }

  return (
    <section className="screen repositories-screen">
      <header className="screen-head">
        <div>
          <p className="eyebrow">Workspaces</p>
          <h1>Repositories</h1>
          <p className="screen-lede">Each workspace carries its own checkout, lane rules, spend ceiling, and human reviewer.</p>
        </div>
        <button type="button" className="btn btn-primary" onClick={() => setAdding(true)}>
          <Plus size={16} weight="bold" /> Add repository
        </button>
      </header>

      {error && <ErrorState message={"Couldn’t load repositories. " + error} onRetry={refresh} />}

      {repos === null ? (
        <LoadingState label="Loading repositories…" />
      ) : repos.length === 0 ? (
        <EmptyState
          icon={<FolderSimple size={26} weight="duotone" />}
          title="No repositories registered"
          description="Add the first checkout so tickets have somewhere to land."
          action={{ label: "Add repository", onClick: () => setAdding(true) }}
        />
      ) : (
        <div className="repo-grid">
          {repos.map((repo) => (
            <article key={repo.id} className={"repo-card panel" + (repo.id === activeRepoId ? " active" : "")}>
              <div className="repo-card-head">
                <div>
                  <p className="eyebrow">Repository</p>
                  <h2>{repo.name}</h2>
                </div>
                {repo.id === activeRepoId && <span className="status-pill done"><CheckCircle size={13} weight="fill" /> Active</span>}
              </div>
              <p className="repo-path">{repo.local_path}</p>
              <div className="repo-meta">
                <span><GitBranch size={14} /> {repo.default_branch}</span>
                {repo.github_full_name && <span>{repo.github_full_name}</span>}
              </div>
              <dl className="repo-stats">
                <div><dt>Open tickets</dt><dd>{repo.tickets_active}</dd></div>
                <div><dt>Total tickets</dt><dd>{repo.tickets_total}</dd></div>
                <div><dt>Spent</dt><dd>${repo.cost_spent_usd.toFixed(2)}</dd></div>
                <div><dt>Budget ceiling</dt><dd>{repo.budget_ceiling_usd === null ? "No ceiling" : "$" + repo.budget_ceiling_usd.toFixed(2)}</dd></div>
                <div><dt>Merged</dt><dd>{repo.merged_tickets}</dd></div>
                <div><dt>Success</dt><dd>{repo.success_rate === null ? "—" : Math.round(repo.success_rate * 100) + "%"}</dd></div>
              </dl>
              <div className="repo-card-actions">
                <button type="button" className="btn btn-primary" onClick={() => onOpenBoard(repo.id)}>
                  View tickets <ArrowRight size={14} />
                </button>
                <button type="button" className="btn" onClick={() => setDetail(repo)}>
                  Details
                </button>
                <button type="button" className="btn" onClick={() => setEditing(repo)}>
                  <PencilSimple size={15} /> Limits
                </button>
              </div>
              {repo.reviewer_assignee && <p className="repo-reviewer"><CurrencyDollar size={13} /> Human reviewer: {repo.reviewer_assignee}</p>}
            </article>
          ))}
        </div>
      )}

      <AddRepositoryDialog
        open={adding}
        onClose={() => setAdding(false)}
        onCreated={(repo) => { setRepos((current) => [...(current ?? []), repo]); onChanged(); }}
      />
      <BudgetDialog
        repo={editing}
        onClose={() => setEditing(null)}
        onSaved={replace}
      />
      <RepositoryDetailDrawer
        repo={detail}
        onClose={() => setDetail(null)}
        onOpenBoard={onOpenBoard}
      />
    </section>
  );
}
