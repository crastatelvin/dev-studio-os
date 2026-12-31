import { useEffect, useState, type FormEvent } from "react";
import { CheckCircle, CurrencyDollar, FolderSimple, GitBranch, PencilSimple, Plus } from "@phosphor-icons/react";
import { Dialog } from "../components/Dialog";
import { createRepository, fetchRepositories, updateRepository, type Repository } from "../lib/repos";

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

export function Repositories({
  activeRepoId,
  onChoose,
  onChanged,
}: {
  readonly activeRepoId: string | null;
  readonly onChoose: (repoId: string) => void;
  readonly onChanged: () => void;
}) {
  const [repos, setRepos] = useState<Repository[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<Repository | null>(null);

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

      {error && <div className="alert-banner" role="alert"><strong>Couldn’t load repositories.</strong> {error}</div>}

      {repos === null ? (
        <p className="loading-state">Loading repositories…</p>
      ) : repos.length === 0 ? (
        <div className="empty-state panel">
          <span className="empty-icon"><FolderSimple size={26} weight="duotone" /></span>
          <h2>No repositories registered</h2>
          <p>Add the first checkout so tickets have somewhere to land.</p>
          <button type="button" className="btn btn-primary" onClick={() => setAdding(true)}><Plus size={16} weight="bold" /> Add repository</button>
        </div>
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
                <button type="button" className="btn" onClick={() => onChoose(repo.id)} disabled={repo.id === activeRepoId}>
                  <CheckCircle size={15} /> {repo.id === activeRepoId ? "In view" : "Switch workspace"}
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
    </section>
  );
}
