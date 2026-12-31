import { useEffect, useState } from "react";
import { Bell, ShieldCheck, SlidersHorizontal, Trash } from "@phosphor-icons/react";
import { can, type Me } from "../lib/me";
import {
  createNotificationRule,
  fetchNotificationRules,
  fetchPolicy,
  fetchRetention,
  runRetention,
  savePolicy,
  testNotificationRule,
  updateNotificationRule,
  type NotificationRule,
  type Policy,
  type RetentionStatus,
} from "../lib/enterprise";

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : "Action failed.";
}

function PolicyPanel({ me }: { readonly me: Me }) {
  const allowed = can(me, "manage_policy");
  const [policy, setPolicy] = useState<Policy | null>(null);
  const [draft, setDraft] = useState("");
  const [summary, setSummary] = useState("");
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    fetchPolicy()
      .then((next) => {
        setPolicy(next);
        setDraft(JSON.stringify(next.document, null, 2));
      })
      .catch((err) => setError(errorText(err)));
  }, []);

  async function save() {
    if (!policy) return;
    setBusy(true);
    setError(null);
    setStatus(null);
    try {
      const parsed = JSON.parse(draft) as Policy["document"];
      const saved = await savePolicy({
        document: parsed,
        summary: summary.trim() || "Reviewed policy update",
        expected_version: policy.version,
      });
      setPolicy(saved);
      setDraft(JSON.stringify(saved.document, null, 2));
      setSummary("");
      setStatus("Policy revision " + saved.version + " saved and audited.");
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel settings-card settings-span">
      <div className="settings-card-head">
        <span className="settings-icon"><SlidersHorizontal size={20} weight="duotone" /></span>
        <div>
          <h2>Policy studio</h2>
          <p>Reviewed, validated policy. L0 is locked and trust promotion stays suggestion-only.</p>
        </div>
      </div>
      {policy === null ? (
        <p className="settings-note">{error ?? "Loading policy…"}</p>
      ) : (
        <>
          <dl className="detail-list">
            <div><dt>Revision</dt><dd>{policy.version}</dd></div>
            <div><dt>Summary</dt><dd>{policy.summary}</dd></div>
            <div><dt>Updated by</dt><dd>{policy.updated_by ?? "Configuration file"}</dd></div>
          </dl>
          {allowed ? (
            <>
              <label className="form-field">
                <span>Policy document (JSON)</span>
                <textarea
                  rows={10}
                  value={draft}
                  onChange={(event) => setDraft(event.target.value)}
                  spellCheck={false}
                />
              </label>
              <label className="form-field">
                <span>Change summary</span>
                <input
                  value={summary}
                  onChange={(event) => setSummary(event.target.value)}
                  placeholder="Why this policy changed"
                />
              </label>
              <div className="settings-actions">
                <button type="button" className="btn btn-primary" onClick={save} disabled={busy}>
                  {busy ? "Saving…" : "Save reviewed policy"}
                </button>
              </div>
            </>
          ) : (
            <p className="settings-note"><ShieldCheck size={14} /> Policy editing requires an admin credential.</p>
          )}
          {status && <p className="form-hint" role="status">{status}</p>}
          {error && <p className="form-error" role="alert">{error}</p>}
        </>
      )}
    </section>
  );
}

function RoutingPanel({ me }: { readonly me: Me }) {
  const allowed = can(me, "manage_routing") && me.authenticated;
  const [rules, setRules] = useState<NotificationRule[]>([]);
  const [name, setName] = useState("");
  const [channel, setChannel] = useState("browser");
  const [target, setTarget] = useState("");
  const [event, setEvent] = useState("*");
  const [quietStart, setQuietStart] = useState("");
  const [quietEnd, setQuietEnd] = useState("");
  const [digest, setDigest] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!allowed) return;
    fetchNotificationRules()
      .then(setRules)
      .catch((err) => setError(errorText(err)));
  }, [allowed]);

  async function add(event_: React.FormEvent) {
    event_.preventDefault();
    if (!name.trim()) {
      setError("Name the rule before saving.");
      return;
    }
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const created = await createNotificationRule({
        name: name.trim(),
        event: event.trim() || "*",
        channel,
        target: target.trim(),
        quiet_start: quietStart || null,
        quiet_end: quietEnd || null,
        digest,
      });
      setRules((rows) => [created, ...rows]);
      setName("");
      setTarget("");
      setMessage("Routing rule saved.");
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  async function toggle(rule: NotificationRule) {
    setError(null);
    try {
      const updated = await updateNotificationRule(rule.id, { enabled: !rule.enabled });
      setRules((rows) => rows.map((item) => (item.id === rule.id ? updated : item)));
    } catch (err) {
      setError(errorText(err));
    }
  }

  async function test(rule: NotificationRule) {
    setError(null);
    setMessage(null);
    try {
      const result = await testNotificationRule(rule.id);
      setMessage(result.message + " (" + result.channel + " · " + result.status + ")");
    } catch (err) {
      setError(errorText(err));
    }
  }

  return (
    <section className="panel settings-card settings-span">
      <div className="settings-card-head">
        <span className="settings-icon"><Bell size={20} weight="duotone" /></span>
        <div>
          <h2>Notification routing</h2>
          <p>Per-operator rules for browser, Slack, Linear, and email alerts with quiet hours.</p>
        </div>
      </div>
      {!allowed ? (
        <p className="settings-note">Sign in as an operator with routing capability to manage delivery rules.</p>
      ) : (
        <>
          <form className="form-stack" onSubmit={add}>
            <div className="settings-inline">
              <label className="form-field">
                <span>Rule name</span>
                <input value={name} onChange={(event) => setName(event.target.value)} placeholder="Review waits to Slack" />
              </label>
              <label className="form-field">
                <span>Channel</span>
                <select value={channel} onChange={(event) => setChannel(event.target.value)}>
                  <option value="browser">Browser</option>
                  <option value="slack">Slack</option>
                  <option value="linear">Linear</option>
                  <option value="email">Email</option>
                </select>
              </label>
              <label className="form-field">
                <span>Event</span>
                <input value={event} onChange={(event) => setEvent(event.target.value)} placeholder="*" />
              </label>
            </div>
            <div className="settings-inline">
              <label className="form-field">
                <span>Destination (no secrets)</span>
                <input value={target} onChange={(event) => setTarget(event.target.value)} placeholder="#studio-alerts" />
              </label>
              <label className="form-field">
                <span>Quiet start</span>
                <input value={quietStart} onChange={(event) => setQuietStart(event.target.value)} placeholder="22:00" />
              </label>
              <label className="form-field">
                <span>Quiet end</span>
                <input value={quietEnd} onChange={(event) => setQuietEnd(event.target.value)} placeholder="07:00" />
              </label>
            </div>
            <div className="settings-actions">
              <button type="button" className="btn" aria-pressed={digest} onClick={() => setDigest((value) => !value)}>
                {digest ? "Digest on" : "Digest off"}
              </button>
              <button type="submit" className="btn btn-primary" disabled={busy}>
                {busy ? "Saving…" : "Add routing rule"}
              </button>
            </div>
          </form>
          {rules.length === 0 ? (
            <p className="settings-note">No routing rules yet.</p>
          ) : (
            <ul className="rule-list">
              {rules.map((rule) => (
                <li key={rule.id} className="rule-row">
                  <div>
                    <strong>{rule.name}</strong>
                    <p>{rule.channel} · {rule.target || "default"} · {rule.event}{rule.digest ? " · digest" : ""}</p>
                  </div>
                  <div className="rule-actions">
                    <button type="button" className="btn" onClick={() => toggle(rule)}>
                      {rule.enabled ? "Disable" : "Enable"}
                    </button>
                    <button type="button" className="btn" onClick={() => test(rule)}>Send test</button>
                  </div>
                </li>
              ))}
            </ul>
          )}
          {message && <p className="form-hint" role="status">{message}</p>}
          {error && <p className="form-error" role="alert">{error}</p>}
        </>
      )}
    </section>
  );
}

function RetentionPanel({ me }: { readonly me: Me }) {
  const allowed = can(me, "manage_settings") && me.authenticated;
  const [status, setStatus] = useState<RetentionStatus | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    fetchRetention().then(setStatus).catch((err) => setError(errorText(err)));
  }, []);

  async function run() {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const result = await runRetention();
      setStatus(result);
      setMessage(
        "Retention applied: " + result.deleted_blobs + " blob(s) and " +
          result.deleted_eval_cases + " eval case(s) removed. Audit ledger preserved.",
      );
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel settings-card settings-span">
      <div className="settings-card-head">
        <span className="settings-icon"><Trash size={20} weight="duotone" /></span>
        <div>
          <h2>Evidence governance</h2>
          <p>Retention windows for blobs and eval evidence. Audit rows are never deleted.</p>
        </div>
      </div>
      <dl className="detail-list">
        <div><dt>Audit window</dt><dd>{status ? status.audit_days + " days" : "—"}</dd></div>
        <div><dt>Blob window</dt><dd>{status ? status.blob_days + " days" : "—"}</dd></div>
        <div><dt>Eval evidence</dt><dd>{status ? status.eval_days + " days" : "—"}</dd></div>
      </dl>
      <div className="settings-actions">
        <button type="button" className="btn" onClick={run} disabled={!allowed || busy}>
          {busy ? "Applying…" : "Apply retention now"}
        </button>
      </div>
      {!allowed && <p className="settings-note">Only an admin can run retention.</p>}
      {message && <p className="form-hint" role="status">{message}</p>}
      {error && <p className="form-error" role="alert">{error}</p>}
    </section>
  );
}

export function EnterpriseSettings({ me }: { readonly me: Me }) {
  return (
    <>
      <PolicyPanel me={me} />
      <RoutingPanel me={me} />
      <RetentionPanel me={me} />
    </>
  );
}
