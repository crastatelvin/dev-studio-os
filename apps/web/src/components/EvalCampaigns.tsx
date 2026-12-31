import { useEffect, useState, type FormEvent } from "react";
import { ANONYMOUS_ME, can, fetchMe, type Me } from "../lib/me";
import {
  createCampaign,
  fetchCampaigns,
  runCampaign,
  type EvalCampaign,
} from "../lib/enterprise";

export function EvalCampaigns() {
  const [me, setMe] = useState<Me>(ANONYMOUS_ME);
  const [campaigns, setCampaigns] = useState<EvalCampaign[]>([]);
  const [name, setName] = useState("");
  const [suite, setSuite] = useState("golden");
  const [profiles, setProfiles] = useState("builder-a, builder-b");
  const [budget, setBudget] = useState("2.00");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchMe().then(setMe).catch(() => undefined);
    fetchCampaigns().then(setCampaigns).catch(() => undefined);
  }, []);

  const allowed = can(me, "manage_campaigns");

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setMessage(null);
    const list = profiles.split(",").map((item) => item.trim()).filter(Boolean);
    if (!name.trim() || list.length === 0) {
      setError("Campaign needs a name and at least one profile.");
      return;
    }
    setBusy(true);
    try {
      const created = await createCampaign({
        name: name.trim(),
        suite: suite.trim(),
        profiles: list,
        budget_cap_usd: Number(budget),
      });
      setCampaigns((rows) => [created, ...rows]);
      setName("");
      setMessage("Campaign saved as draft. Run it explicitly to compare profiles.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Campaign creation failed.");
    } finally {
      setBusy(false);
    }
  }

  async function run(id: string) {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const result = await runCampaign(id);
      setCampaigns((rows) => rows.map((row) => (row.id === id ? result.campaign : row)));
      setMessage(result.note);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Campaign run failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="team-section eval-campaigns" aria-label="Eval campaigns">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Bounded rehearsal / human promotion</p>
          <h2>Eval campaigns</h2>
        </div>
      </div>
      <form className="form-stack" onSubmit={submit}>
        <div className="settings-inline">
          <label className="form-field">
            <span>Campaign name</span>
            <input value={name} onChange={(event) => setName(event.target.value)} placeholder="Weekly frontier check" />
          </label>
          <label className="form-field">
            <span>Suite</span>
            <input value={suite} onChange={(event) => setSuite(event.target.value)} />
          </label>
          <label className="form-field">
            <span>Profiles (comma-separated)</span>
            <input value={profiles} onChange={(event) => setProfiles(event.target.value)} />
          </label>
          <label className="form-field">
            <span>Budget cap (USD)</span>
            <input type="number" min="0.5" step="0.25" value={budget} onChange={(event) => setBudget(event.target.value)} />
          </label>
        </div>
        <div className="settings-actions">
          <button type="submit" className="btn btn-primary" disabled={busy || !allowed} title={!allowed ? "Campaign capability required" : "Create campaign"}>
            {busy ? "Working…" : "Create campaign"}
          </button>
        </div>
      </form>
      {campaigns.length === 0 ? (
        <p className="settings-note">No eval campaigns yet.</p>
      ) : (
        <ul className="rule-list">
          {campaigns.map((campaign) => (
            <li key={campaign.id} className="rule-row">
              <div>
                <strong>{campaign.name}</strong>
                <p>
                  {campaign.suite} · {campaign.profiles.join(", ")} · cap {"$" + campaign.budget_cap_usd.toFixed(2)} · {campaign.status}
                </p>
              </div>
              <div className="rule-actions">
                <button
                  type="button"
                  className="btn"
                  onClick={() => void run(campaign.id)}
                  disabled={busy || !allowed || campaign.status === "completed"}
                >
                  {campaign.status === "completed" ? "Completed" : "Run campaign"}
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
      {message && <p className="form-hint" role="status">{message}</p>}
      {error && <p className="form-error" role="alert">{error}</p>}
    </section>
  );
}
