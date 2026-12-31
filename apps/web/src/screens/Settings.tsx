import { ArrowSquareOut, Key, Plug, ShieldCheck, SignOut, UserCircle } from "@phosphor-icons/react";
import type { Me } from "../lib/me";
import type { Health } from "../lib/studio";

const SHORTCUTS: ReadonlyArray<{ readonly keys: string; readonly action: string }> = [
  { keys: "1 – 4", action: "Move between board, inbox, team, and metrics" },
  { keys: "⌘ / Ctrl + K", action: "Jump to a ticket or page" },
  { keys: "⌘ / Ctrl + Enter", action: "Send a decision or answer" },
  { keys: "?", action: "Open the shortcut sheet" },
  { keys: "Esc", action: "Close a dialog or drawer" },
];

export function Settings({
  me,
  health,
  apiState,
  socketState,
  onSignIn,
  onSignOut,
  onOpenRepositories,
}: {
  readonly me: Me;
  readonly health: Health | null;
  readonly apiState: "checking" | "online" | "offline";
  readonly socketState: "connecting" | "live" | "offline";
  readonly onSignIn: () => void;
  readonly onSignOut: () => void;
  readonly onOpenRepositories: () => void;
}) {
  return (
    <section className="screen settings-screen">
      <header className="screen-head">
        <div>
          <p className="eyebrow">Studio</p>
          <h1>Settings</h1>
          <p className="screen-lede">Your identity, this studio’s health, and the shortcuts that keep it fast.</p>
        </div>
      </header>

      <div className="settings-grid">
        <section className="panel settings-card">
          <div className="settings-card-head">
            <span className="settings-icon"><UserCircle size={20} weight="duotone" /></span>
            <div>
              <h2>Session</h2>
              <p>{me.authenticated ? "You can take human decisions." : "You are reading the studio without acting."}</p>
            </div>
          </div>
          <div className="identity-row">
            <span className="avatar avatar-lg">{me.display_name.slice(0, 1).toUpperCase()}</span>
            <div>
              <strong>{me.display_name}</strong>
              <p>{me.authenticated ? me.actor + (me.email ? " · " + me.email : "") : "Guest reader"}</p>
            </div>
            <span className={"status-pill " + (me.authenticated ? "done" : "idle")}>
              {me.authenticated ? "Human operator" : "Read-only"}
            </span>
          </div>
          <dl className="detail-list">
            <div><dt>Auth method</dt><dd>{me.auth_method}</dd></div>
            <div><dt>Roles</dt><dd>{me.roles.join(", ") || "viewer"}</dd></div>
            <div><dt>Capabilities</dt><dd>{me.capabilities.join(", ")}</dd></div>
            <div><dt>Operator name</dt><dd>{me.operator_name}</dd></div>
          </dl>
          <div className="settings-actions">
            {me.authenticated ? (
              <button type="button" className="btn" onClick={onSignOut}><SignOut size={15} /> Sign out</button>
            ) : (
              <button type="button" className="btn btn-primary" onClick={onSignIn}><Key size={15} /> Sign in to act</button>
            )}
            <button type="button" className="btn" onClick={onOpenRepositories}><ArrowSquareOut size={15} /> Manage repositories</button>
          </div>
          <p className="settings-note"><ShieldCheck size={14} /> Only a human credential can approve, answer, halt, or create work. AI agents cannot make those decisions.</p>
        </section>

        <section className="panel settings-card">
          <div className="settings-card-head">
            <span className="settings-icon"><Plug size={20} weight="duotone" /></span>
            <div>
              <h2>Connections</h2>
              <p>Live signals from the studio.</p>
            </div>
          </div>
          <dl className="detail-list">
            <div>
              <dt>API</dt>
              <dd><span className={"status-dot " + apiState} />{apiState === "online" ? "Online" : apiState === "checking" ? "Checking…" : "Offline"}</dd>
            </div>
            <div>
              <dt>Live updates</dt>
              <dd><span className={"status-dot " + (socketState === "live" ? "online" : socketState === "connecting" ? "checking" : "offline")} />{socketState === "live" ? "Connected" : socketState === "connecting" ? "Connecting…" : "Offline"}</dd>
            </div>
            <div><dt>Audit chain</dt><dd>{health ? (health.audit_chain_ok ? "Verified" : "Broken") : "—"}</dd></div>
            <div><dt>Database</dt><dd>{health ? (health.database ? "Connected" : "Unavailable") : "—"}</dd></div>
            <div><dt>Version</dt><dd>{health?.version ?? "—"}</dd></div>
          </dl>
          {health && health.config_violations.length > 0 && (
            <div className="alert-banner" role="alert">
              <strong>Configuration needs attention.</strong> {health.config_violations.join(" · ")}
            </div>
          )}
        </section>

        <section className="panel settings-card settings-span">
          <h2>Keyboard</h2>
          <p className="settings-card-sub">Fast hands, no hidden gates.</p>
          <div className="shortcut-grid">
            {SHORTCUTS.map((shortcut) => (
              <div key={shortcut.keys} className="shortcut-row">
                <kbd>{shortcut.keys}</kbd>
                <span>{shortcut.action}</span>
              </div>
            ))}
          </div>
        </section>
      </div>
    </section>
  );
}
